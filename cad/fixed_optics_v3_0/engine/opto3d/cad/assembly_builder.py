"""SolidWorks Assembly builder and interference checker for Batch 1 verification."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pythoncom
import win32com.client

from opto3d.cad.sw_constants import SW_DOC_PART, mm_to_m
from opto3d.cad.sw_session import SolidWorksError, SolidWorksSession, sw_get, vt_null_dispatch


@dataclass(frozen=True)
class ComponentPlacement:
    """Rigid placement (rotation about X in deg + translation in mm) for an assembly component."""

    part_path: Path
    tx_mm: float = 0.0
    ty_mm: float = 0.0
    tz_mm: float = 0.0
    rx_deg: float = 0.0
    ry_deg: float = 0.0
    rz_deg: float = 0.0
    fix: bool = True


def _euler_xyz_matrix(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=float)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=float)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=float)
    return Rz @ Ry @ Rx


def _get_sw_typelib_module() -> Any:
    """Load SolidWorks early-binding module for methods like IMathUtility.CreateTransform."""
    return win32com.client.gencache.EnsureModule("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 32, 0)


def _unwrap_oleobj(obj: Any) -> Any:
    """Return the underlying raw PyIDispatch needed by win32com gencache wrappers."""
    return getattr(obj, "_oleobj_", obj)


def _apply_component_transform(sw_app: Any, comp: Any, placement: ComponentPlacement) -> None:
    """Set exact rigid 3D transform on an IComponent2 via IMathUtility.CreateTransform."""
    R = _euler_xyz_matrix(placement.rx_deg, placement.ry_deg, placement.rz_deg)
    # SolidWorks IMathTransform 16-element array:
    # [R00, R10, R20, R01, R11, R21, R02, R12, R22, Tx, Ty, Tz, Scale, 0, 0, 0]
    data = (
        float(R[0, 0]), float(R[1, 0]), float(R[2, 0]),
        float(R[0, 1]), float(R[1, 1]), float(R[2, 1]),
        float(R[0, 2]), float(R[1, 2]), float(R[2, 2]),
        mm_to_m(placement.tx_mm),
        mm_to_m(placement.ty_mm),
        mm_to_m(placement.tz_mm),
        1.0,
        0.0,
        0.0,
        0.0,
    )
    sw_mod = _get_sw_typelib_module()
    math_util = sw_mod.IMathUtility(_unwrap_oleobj(sw_get(sw_app, "GetMathUtility")))
    v_r8 = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, data)
    xform = math_util.CreateTransform(v_r8)
    if xform is None:
        raise SolidWorksError(f"IMathUtility.CreateTransform returned None for {placement.part_path.name}")
    comp_typed = sw_mod.IComponent2(_unwrap_oleobj(comp))
    comp_typed.Transform2 = xform


def build_and_verify_assembly(
    session: SolidWorksSession,
    placements: list[ComponentPlacement],
    asm_output_path: str | Path,
    step_output_path: str | Path | None = None,
    screenshot_bmp_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a real SolidWorks .SLDASM, place components, run interference check, save & screenshot."""
    asm_doc = session.new_assembly()
    opened_parts: list[Any] = []
    added_comps: list[Any] = []

    try:
        # SolidWorks AddComponent5 requires referenced part docs to be loaded in memory
        unique_paths = list(dict.fromkeys(p.part_path.resolve() for p in placements))
        for p in unique_paths:
            opened_parts.append(session.open_part(p, silent=True))

        # Re-activate assembly doc
        asm_title = str(sw_get(asm_doc, "GetTitle"))
        session.activate_document(asm_title)

        for idx, pl in enumerate(placements):
            comp = asm_doc.AddComponent5(
                str(pl.part_path.resolve()),
                0,  # swAddComponentConfigOptions_CurrentSelectedConfig
                "",
                False,
                "",
                0.0,
                0.0,
                0.0,
            )
            if comp is None:
                raise SolidWorksError(f"AddComponent5 failed for {pl.part_path}")

            # Float first component before moving (SolidWorks auto-fixes the first inserted component)
            if idx == 0:
                asm_doc.ClearSelection2(True)
                comp.Select4(False, vt_null_dispatch(), False)
                asm_doc.UnfixComponent()

            _apply_component_transform(session.app, comp, pl)

            if pl.fix:
                asm_doc.ClearSelection2(True)
                comp.Select4(False, vt_null_dispatch(), False)
                asm_doc.FixComponent()

            added_comps.append(comp)

        asm_doc.ClearSelection2(True)
        asm_doc.ForceRebuild3(False)

        # Official SolidWorks interference detection via IAssemblyDoc.InterferenceDetectionManager
        idm = sw_get(asm_doc, "InterferenceDetectionManager")
        interference_count = -1
        interferences_detail: list[dict[str, Any]] = []
        if idm is not None:
            try:
                idm.TreatCoincidenceAsInterference = False
                idm.TreatSubAssembliesAsComponents = True
                idm.IncludeMultibodyPartInterferences = False
                idm.MakeInterferingPartsTransparent = False
                idm.CreateFastenersFolder = False
                idm.IgnoreHiddenBodies = True
                idm.ShowIgnoredInterferences = False
                raw_interferences = sw_get(idm, "GetInterferences")
                if raw_interferences is None:
                    interference_count = 0
                else:
                    interference_count = len(raw_interferences)
                    for item in raw_interferences:
                        vol_mm3 = float(sw_get(item, "Volume")) * 1e9
                        comps = sw_get(item, "Components") or ()
                        comp_names = [str(sw_get(c, "Name2")) for c in comps]
                        interferences_detail.append({"components": comp_names, "volume_mm3": round(vol_mm3, 3)})
                idm.Done()
            except Exception as exc:
                interferences_detail.append({"warning": f"InterferenceDetectionManager note: {exc}"})

        saved_asm = session.save_document(asm_doc, asm_output_path)
        saved_step = session.save_document(asm_doc, step_output_path) if step_output_path else None
        saved_bmp = (
            session.save_viewport_screenshot(asm_doc, screenshot_bmp_path, width=1440, height=1080)
            if screenshot_bmp_path
            else None
        )

        return {
            "assembly_path": str(saved_asm),
            "step_path": str(saved_step) if saved_step else None,
            "screenshot_bmp": str(saved_bmp) if saved_bmp else None,
            "component_count": len(added_comps),
            "interference_count": interference_count,
            "interferences": interferences_detail,
        }
    finally:
        session.close_document(asm_doc)
        for pdoc in opened_parts:
            session.close_document(pdoc)

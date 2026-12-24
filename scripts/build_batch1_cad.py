"""Build, export (SLDPRT + STEP + STL), reopen-verify, screenshot, and assemble all Batch 1 parts."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable

from PIL import Image
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.cad.assembly_builder import ComponentPlacement, build_and_verify_assembly
from opto3d.cad.batch1_parts import (
    build_calib_board_base,
    build_calib_board_jaw,
    build_cam_2040_base,
    build_cam_mv_cs016_cradle,
    build_laser_2040_yoke,
    build_laser_split_collar,
    build_ref_2040_beam,
    build_ref_camera_body,
    build_temp_rig_2040_foot,
)
from opto3d.cad.part_builder import ParametricPartBuilder
from opto3d.cad.sw_session import SolidWorksSession


def _bmp_to_png(bmp_path: Path) -> Path:
    png_path = bmp_path.with_suffix(".png")
    with Image.open(bmp_path) as im:
        im.save(png_path, format="PNG")
    return png_path


def _build_export_verify_part(
    sw: SolidWorksSession,
    part_name: str,
    build_fn: Callable[[ParametricPartBuilder], dict[str, Any]],
    out_dir: Path,
    screenshots_dir: Path,
    export_stl: bool = True,
) -> dict[str, Any]:
    prt_path = out_dir / f"{part_name}.SLDPRT"
    step_path = out_dir / f"{part_name}.STEP"
    stl_path = out_dir / f"{part_name}.STL"
    bmp_path = screenshots_dir / f"{part_name}.bmp"

    doc = sw.new_part()
    try:
        builder = ParametricPartBuilder(sw, doc)
        meta = build_fn(builder)
        sw.save_document(doc, prt_path)
        sw.save_document(doc, step_path)
        if export_stl:
            sw.save_document(doc, stl_path)
    finally:
        sw.close_document(doc)

    # Reopen from disk to perform independent verification AND capture official SolidWorks viewport screenshot
    reopened = sw.open_part(prt_path, silent=True)
    try:
        ver = ParametricPartBuilder.verify_part_document(reopened)
        sw.save_viewport_screenshot(reopened, bmp_path, width=1280, height=960)
    finally:
        sw.close_document(reopened)

    png_path = _bmp_to_png(bmp_path)

    # PLA mass estimate (density ~ 1.24 g/cm^3 at 100% infill; ~ 40% infill effective ~ 0.65 g/cm^3)
    pla_mass_solid_g = (ver.volume_mm3 / 1000.0) * 1.24
    pla_mass_print_est_g = (ver.volume_mm3 / 1000.0) * 0.65

    result = {
        "part_name": part_name,
        "status": "PROTOTYPE_VERIFIED",
        "sldprt": str(prt_path),
        "step": str(step_path),
        "stl": str(stl_path) if export_stl else None,
        "screenshot_png": str(png_path),
        "solid_body_count": ver.solid_body_count,
        "feature_error_count": ver.feature_error_count,
        "feature_errors": list(ver.feature_errors),
        "expected_size_xyz_mm": [round(x, 3) for x in meta.get("expected_size_xyz_mm", (0, 0, 0))],
        "measured_size_xyz_mm": [round(x, 3) for x in ver.size_xyz_mm],
        "volume_mm3": round(ver.volume_mm3, 2),
        "surface_area_mm2": round(ver.surface_area_mm2, 2),
        "pla_mass_solid_g": round(pla_mass_solid_g, 1),
        "pla_mass_print_est_g": round(pla_mass_print_est_g, 1),
        "meta": meta,
    }
    print(
        f"  [OK] {part_name:<34} | Bodies={ver.solid_body_count} | Errs={ver.feature_error_count} "
        f"| Size=({ver.size_xyz_mm[0]:.1f}x{ver.size_xyz_mm[1]:.1f}x{ver.size_xyz_mm[2]:.1f})mm "
        f"| Vol={ver.volume_mm3:.1f}mm3 (~{pla_mass_print_est_g:.0f}g PLA)"
    )
    assert ver.solid_body_count == 1, f"{part_name}: expected 1 solid body, got {ver.solid_body_count}"
    assert ver.feature_error_count == 0, f"{part_name}: rebuild errors={ver.feature_errors}"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & verify all Batch 1 CAD parts and assemblies.")
    parser.add_argument(
        "--assemblies-only",
        action="store_true",
        help="Skip rebuilding parts if SLDPRT files already exist; verify existing parts and build assemblies.",
    )
    args = parser.parse_args()

    params_path = ROOT / "config" / "mech_params_batch1.yaml"
    params = yaml.safe_load(params_path.read_text(encoding="utf-8"))

    out_dir = (ROOT / "cad" / "batch1_proto").resolve()
    ref_dir = (ROOT / "cad" / "batch1_proto" / "ref").resolve()
    shots_dir = (ROOT / "cad" / "batch1_proto" / "screenshots").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ref_dir.mkdir(parents=True, exist_ok=True)
    shots_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {"parts": [], "reference_parts": [], "assembly": None}

    with SolidWorksSession() as sw:
        info = sw.get_info()
        original_active = info.active_doc_title
        print(f"Connected to SolidWorks {info.revision_number} (PID={info.process_id})")
        print(f"Preserving user document untouched: {original_active}\n")

        print("=== Building & Verifying Batch 1 Prototype Parts ===")
        part_jobs: list[tuple[str, Callable[[ParametricPartBuilder], dict[str, Any]]]] = [
            ("B1_01_Cam_2040_Base_Proto", lambda b: build_cam_2040_base(b, params)),
            ("B1_02_Cam_MV_CS016_Cradle_Proto", lambda b: build_cam_mv_cs016_cradle(b, params)),
            ("B1_03_Laser_Split_Collar_Proto", lambda b: build_laser_split_collar(b, params)),
            ("B1_04_Laser_2040_Yoke_Proto", lambda b: build_laser_2040_yoke(b, params)),
            ("B1_05_Temp_Rig_2040_Foot_Proto", lambda b: build_temp_rig_2040_foot(b, params)),
            ("B1_06_Calib_Board_Base_Proto", lambda b: build_calib_board_base(b, params)),
            ("B1_07_Calib_Board_Jaw_Proto", lambda b: build_calib_board_jaw(b, params)),
        ]
        part_records: dict[str, dict[str, Any]] = {}
        for name, fn in part_jobs:
            prt_existing = out_dir / f"{name}.SLDPRT"
            if args.assemblies_only and prt_existing.exists():
                reopened = sw.open_part(prt_existing, silent=True)
                try:
                    ver = ParametricPartBuilder.verify_part_document(reopened)
                finally:
                    sw.close_document(reopened)
                pla_est = (ver.volume_mm3 / 1000.0) * 0.65
                rec = {
                    "part_name": name,
                    "status": "PROTOTYPE_VERIFIED",
                    "sldprt": str(prt_existing),
                    "step": str(out_dir / f"{name}.STEP"),
                    "stl": str(out_dir / f"{name}.STL"),
                    "screenshot_png": str(shots_dir / f"{name}.png"),
                    "solid_body_count": ver.solid_body_count,
                    "feature_error_count": ver.feature_error_count,
                    "measured_size_xyz_mm": [round(x, 3) for x in ver.size_xyz_mm],
                    "volume_mm3": round(ver.volume_mm3, 2),
                    "pla_mass_print_est_g": round(pla_est, 1),
                    "meta": {},
                }
                print(f"  [VERIFIED] {name:<34} | Bodies={ver.solid_body_count} | Errs={ver.feature_error_count} | Vol={ver.volume_mm3:.1f}mm3")
            else:
                rec = _build_export_verify_part(sw, name, fn, out_dir, shots_dir, export_stl=True)
            summary["parts"].append(rec)
            part_records[name] = rec

        print("\n=== Reference Envelope Parts ===")
        beam_len = float(params["temp_rig"]["beam_length_mm"])
        ref_beam_prt = ref_dir / "B1_Ref_2040_Beam_300mm.SLDPRT"
        ref_cam_prt = ref_dir / "B1_Ref_Camera_MV_CS016_Envelope.SLDPRT"
        if args.assemblies_only and ref_beam_prt.exists() and ref_cam_prt.exists():
            ref_beam = {"part_name": "B1_Ref_2040_Beam_300mm", "sldprt": str(ref_beam_prt)}
            ref_cam = {"part_name": "B1_Ref_Camera_MV_CS016_Envelope", "sldprt": str(ref_cam_prt)}
        else:
            ref_beam = _build_export_verify_part(
                sw, "B1_Ref_2040_Beam_300mm", lambda b: build_ref_2040_beam(b, beam_len), ref_dir, shots_dir, export_stl=False
            )
            ref_cam = _build_export_verify_part(
                sw, "B1_Ref_Camera_MV_CS016_Envelope", lambda b: build_ref_camera_body(b, params), ref_dir, shots_dir, export_stl=False
            )
        summary["reference_parts"].extend([ref_beam, ref_cam])

        # Exact kinematic pivots from parameter table (works in both full and --assemblies-only modes)
        cam_pitch_deg = float(params["camera_mount"]["initial_pitch_deg"])
        cam_base_pz = float(params["camera_mount"]["pivot_height_z_mm"])
        cam_cradle_pz = 26.0
        rad_c = math.radians(cam_pitch_deg)
        cam_cradle_ty = cam_cradle_pz * math.sin(rad_c)
        cam_cradle_tz = cam_base_pz - cam_cradle_pz * math.cos(rad_c)

        cam_body_local_z = float(params["camera_mount"]["cradle_bottom_mm"]) + 0.2
        cam_body_ty = cam_cradle_ty - cam_body_local_z * math.sin(rad_c)
        cam_body_tz = cam_cradle_tz + cam_body_local_z * math.cos(rad_c)

        laser_dx = -float(params["temp_rig"]["camera_laser_nominal_dx_mm"])
        laser_pitch_deg = float(params["laser_mount"]["initial_pitch_deg"])
        laser_yoke_pz = float(params["laser_mount"]["yoke_pivot_height_z_mm"])
        bore_d = float(params["laser_650nm"]["diameter_mm"]) + float(params["fdm_tolerances"]["clamp_bore_clearance_mm"])
        outer_r = max(float(params["laser_mount"]["collar_outer_diameter_mm"]), bore_d + 8.0) / 2.0
        laser_collar_pz = -(outer_r + 4.0)
        rad_l = math.radians(laser_pitch_deg)
        laser_collar_ty = laser_collar_pz * math.sin(rad_l)
        laser_collar_tz = laser_yoke_pz - laser_collar_pz * math.cos(rad_l)

        # Right-side symmetric laser yoke + collar at X = +70 mm (demonstrating identical left/right reuse!)
        placements = [
            ComponentPlacement(Path(ref_beam["sldprt"]), 0.0, 0.0, 0.0),
            ComponentPlacement(Path(part_records["B1_01_Cam_2040_Base_Proto"]["sldprt"]), 0.0, 0.0, 0.0),
            ComponentPlacement(
                Path(part_records["B1_02_Cam_MV_CS016_Cradle_Proto"]["sldprt"]),
                0.0, cam_cradle_ty, cam_cradle_tz, rx_deg=cam_pitch_deg,
            ),
            ComponentPlacement(
                Path(ref_cam["sldprt"]),
                0.0, cam_body_ty, cam_body_tz, rx_deg=cam_pitch_deg,
            ),
            ComponentPlacement(Path(part_records["B1_04_Laser_2040_Yoke_Proto"]["sldprt"]), laser_dx, 0.0, 0.0),
            ComponentPlacement(
                Path(part_records["B1_03_Laser_Split_Collar_Proto"]["sldprt"]),
                laser_dx, laser_collar_ty, laser_collar_tz, rx_deg=laser_pitch_deg,
            ),
            ComponentPlacement(Path(part_records["B1_04_Laser_2040_Yoke_Proto"]["sldprt"]), -laser_dx, 0.0, 0.0),
            ComponentPlacement(
                Path(part_records["B1_03_Laser_Split_Collar_Proto"]["sldprt"]),
                -laser_dx, laser_collar_ty, laser_collar_tz, rx_deg=laser_pitch_deg,
            ),
        ]

        print("\n=== Building & Checking Batch 1 SolidWorks Assembly (Camera @ 50 deg + Dual Lasers @ 45 deg) ===")
        asm_res = build_and_verify_assembly(
            sw,
            placements=placements,
            asm_output_path=out_dir / "B1_Camera_Laser_Beam_Assembly_Proto.SLDASM",
            step_output_path=out_dir / "B1_Camera_Laser_Beam_Assembly_Proto.STEP",
            screenshot_bmp_path=shots_dir / "B1_Camera_Laser_Beam_Assembly_Proto.bmp",
        )
        if asm_res.get("screenshot_bmp"):
            asm_res["screenshot_png"] = str(_bmp_to_png(Path(asm_res["screenshot_bmp"])))
        summary["assembly"] = asm_res
        print(
            f"  [OK] Assembly built | Components={asm_res['component_count']} "
            f"| Interferences={asm_res['interference_count']} | Detail={asm_res['interferences']}"
        )

        # Also assemble Calibration Board Stand (Part 4A + Part 4B @ 25 deg tilt) to verify clearance
        cb_base_pz = 36.0
        cb_jaw_pz = 22.0
        cb_tilt_deg = 25.0
        rad_cb = math.radians(cb_tilt_deg)
        cb_asm = build_and_verify_assembly(
            sw,
            placements=[
                ComponentPlacement(Path(part_records["B1_06_Calib_Board_Base_Proto"]["sldprt"]), 0.0, 0.0, 0.0),
                ComponentPlacement(
                    Path(part_records["B1_07_Calib_Board_Jaw_Proto"]["sldprt"]),
                    0.0,
                    cb_jaw_pz * math.sin(rad_cb),
                    cb_base_pz - cb_jaw_pz * math.cos(rad_cb),
                    rx_deg=cb_tilt_deg,
                ),
            ],
            asm_output_path=out_dir / "B1_Calib_Stand_Assembly_Proto.SLDASM",
            step_output_path=out_dir / "B1_Calib_Stand_Assembly_Proto.STEP",
            screenshot_bmp_path=shots_dir / "B1_Calib_Stand_Assembly_Proto.bmp",
        )
        if cb_asm.get("screenshot_bmp"):
            cb_asm["screenshot_png"] = str(_bmp_to_png(Path(cb_asm["screenshot_bmp"])))
        summary["calib_stand_assembly"] = cb_asm
        print(
            f"  [OK] Calib Stand Assembly | Components={cb_asm['component_count']} "
            f"| Interferences={cb_asm['interference_count']} | Detail={cb_asm['interferences']}"
        )

        if original_active:
            sw.activate_document(original_active)

    report_path = out_dir / "batch1_verification_summary.json"
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved full Batch 1 verification report -> {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

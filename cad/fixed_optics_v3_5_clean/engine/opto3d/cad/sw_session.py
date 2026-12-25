"""Safe SolidWorks COM session manager (never modifies or closes existing user documents)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pythoncom
import win32com.client

from opto3d.cad.sw_constants import (
    SW_DEFAULT_TEMPLATE_ASSEMBLY,
    SW_DEFAULT_TEMPLATE_DRAWING,
    SW_DEFAULT_TEMPLATE_PART,
    SW_DOC_ASSEMBLY,
    SW_DOC_PART,
    SW_EXPORT_STL_UNITS,
    SW_LENGTH_UNIT_MM,
    SW_OPEN_DOC_SILENT,
    SW_SAVE_AS_CURRENT_VERSION,
    SW_SAVE_AS_SILENT,
    SW_STL_BINARY_FORMAT,
    SW_STL_QUALITY,
    SW_STL_QUALITY_FINE,
    SW_STL_SHOW_INFO_ON_SAVE,
)


class SolidWorksError(RuntimeError):
    """Raised when a SolidWorks COM API operation fails."""


def sw_get(obj: Any, attr_name: str) -> Any:
    """Safely read a SolidWorks COM zero-arg method or property under late binding.

    Note: pywin32 CDispatch wrappers define __call__, so callable(cdispatch_obj) is True
    even when the attribute access already returned a COM object. Never invoke CDispatch!
    """
    attr = getattr(obj, attr_name)
    if isinstance(attr, win32com.client.CDispatch):
        return attr
    return attr() if callable(attr) else attr


def vt_byref_long(initial: int = 0) -> Any:
    """Create a VT_BYREF | VT_I4 VARIANT for SolidWorks out parameters."""
    return win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, int(initial))


def vt_null_dispatch() -> Any:
    """Create a null IDispatch VARIANT for optional SolidWorks object parameters."""
    return win32com.client.VARIANT(pythoncom.VT_DISPATCH, None)


def vt_empty() -> Any:
    """Create a VT_EMPTY VARIANT for optional SolidWorks array parameters."""
    return win32com.client.VARIANT(pythoncom.VT_EMPTY, None)


@dataclass(frozen=True)
class SolidWorksInfo:
    """Runtime metadata retrieved from the connected SolidWorks instance."""

    revision_number: str
    executable_path: str
    process_id: int
    default_part_template: str
    default_assembly_template: str
    default_drawing_template: str
    active_doc_title: str | None


class SolidWorksSession:
    """Manages COM connection to a running SolidWorks application safely."""

    def __init__(self, prog_id: str = "SldWorks.Application") -> None:
        self._prog_id = prog_id
        self._sw: Any = None
        self._co_initialized = False

    @property
    def app(self) -> Any:
        if self._sw is None:
            raise SolidWorksError("SolidWorksSession is not connected. Call connect() first.")
        return self._sw

    def connect(self, visible: bool = True) -> SolidWorksInfo:
        """Connect to the currently running SolidWorks instance via COM Dispatch."""
        pythoncom.CoInitialize()
        self._co_initialized = True
        try:
            self._sw = win32com.client.Dispatch(self._prog_id)
        except Exception as exc:
            raise SolidWorksError(f"Failed to connect to SolidWorks via '{self._prog_id}': {exc}") from exc

        try:
            self._sw.Visible = bool(visible)
        except Exception:
            pass

        return self.get_info()

    def get_info(self) -> SolidWorksInfo:
        """Read SolidWorks version, PID, templates, and currently active document title (read-only)."""
        sw = self.app
        active = sw.ActiveDoc
        active_title = str(sw_get(active, "GetTitle")) if active is not None else None
        return SolidWorksInfo(
            revision_number=str(sw_get(sw, "RevisionNumber")),
            executable_path=str(sw_get(sw, "GetExecutablePath")),
            process_id=int(sw_get(sw, "GetProcessID")),
            default_part_template=str(sw.GetUserPreferenceStringValue(SW_DEFAULT_TEMPLATE_PART)),
            default_assembly_template=str(sw.GetUserPreferenceStringValue(SW_DEFAULT_TEMPLATE_ASSEMBLY)),
            default_drawing_template=str(sw.GetUserPreferenceStringValue(SW_DEFAULT_TEMPLATE_DRAWING)),
            active_doc_title=active_title,
        )

    def resolve_part_template(self, override_template: str | Path | None = None) -> Path:
        """Return a valid .prtdot template path."""
        candidates: list[Path] = []
        if override_template:
            candidates.append(Path(override_template))
        default_tpl = str(self.app.GetUserPreferenceStringValue(SW_DEFAULT_TEMPLATE_PART))
        if default_tpl:
            candidates.append(Path(default_tpl))

        for cand in candidates:
            if cand.exists():
                return cand
        raise SolidWorksError(f"No valid SolidWorks part template (.prtdot) found. Checked: {candidates}")

    def resolve_assembly_template(self, override_template: str | Path | None = None) -> Path:
        """Return a valid .asmdot template path."""
        candidates: list[Path] = []
        if override_template:
            candidates.append(Path(override_template))
        default_tpl = str(self.app.GetUserPreferenceStringValue(SW_DEFAULT_TEMPLATE_ASSEMBLY))
        if default_tpl:
            candidates.append(Path(default_tpl))
        for cand in candidates:
            if cand.exists():
                return cand
        raise SolidWorksError(f"No valid SolidWorks assembly template (.asmdot) found. Checked: {candidates}")

    def new_part(self, template_path: str | Path | None = None) -> Any:
        """Create a brand-new empty Part document without modifying any existing open document."""
        tpl = self.resolve_part_template(template_path)
        doc = self.app.NewDocument(str(tpl), 0, 0.0, 0.0)
        if doc is None:
            raise SolidWorksError(f"NewDocument failed using template: {tpl}")
        return doc

    def new_assembly(self, template_path: str | Path | None = None) -> Any:
        """Create a brand-new empty Assembly document without modifying any existing open document."""
        tpl = self.resolve_assembly_template(template_path)
        doc = self.app.NewDocument(str(tpl), 0, 0.0, 0.0)
        if doc is None:
            raise SolidWorksError(f"NewDocument failed using assembly template: {tpl}")
        return doc

    def open_part(self, file_path: str | Path, silent: bool = True) -> Any:
        """Open an existing .SLDPRT document via OpenDoc6."""
        return self.open_document(file_path, doc_type=SW_DOC_PART, silent=silent)

    def open_assembly(self, file_path: str | Path, silent: bool = True) -> Any:
        """Open an existing .SLDASM document via OpenDoc6."""
        return self.open_document(file_path, doc_type=SW_DOC_ASSEMBLY, silent=silent)

    def open_document(self, file_path: str | Path, doc_type: int = SW_DOC_PART, silent: bool = True) -> Any:
        """Open an existing SolidWorks document via OpenDoc6."""
        path = Path(file_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"SolidWorks file not found: {path}")

        options = SW_OPEN_DOC_SILENT if silent else 0
        errors = vt_byref_long(0)
        warnings = vt_byref_long(0)
        doc = self.app.OpenDoc6(str(path), int(doc_type), options, "", errors, warnings)
        if doc is None:
            raise SolidWorksError(
                f"OpenDoc6 failed for {path} (errors={errors.value}, warnings={warnings.value})"
            )
        return doc

    def save_viewport_screenshot(
        self,
        doc: Any,
        output_bmp_path: str | Path,
        width: int = 1280,
        height: int = 960,
        view_name: str = "*Isometric",
        view_id: int = 7,
    ) -> Path:
        """Render the actual SolidWorks 3D viewport directly via official IModelDoc2.SaveBMP API."""
        path = Path(output_bmp_path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            doc.ClearSelection2(True)
            # Hide reference planes (swDisplayPlanes = 5) for clean engineering screenshots
            doc.SetUserPreferenceToggle(5, False)
            doc.ShowNamedView2(view_name, int(view_id))
            doc.ViewZoomtofit2()
        except Exception:
            pass
        ok = doc.SaveBMP(str(path), int(width), int(height))
        if not ok or not path.exists():
            raise SolidWorksError(f"SaveBMP failed for '{path}'.")
        return path

    def configure_stl_export_mm(self, binary: bool = True) -> None:
        """Configure SolidWorks STL export preferences for 3D printing (millimeters, silent, fine mesh)."""
        sw = self.app
        sw.SetUserPreferenceIntegerValue(SW_EXPORT_STL_UNITS, SW_LENGTH_UNIT_MM)
        sw.SetUserPreferenceIntegerValue(SW_STL_QUALITY, SW_STL_QUALITY_FINE)
        if getattr(self, "precision_stl", False):
            # swconst.tlb 2024: Custom=3, swSTLDeviation (m)=2, swSTLAngleTolerance (rad)=3.
            sw.SetUserPreferenceIntegerValue(SW_STL_QUALITY, 3)
            sw.SetUserPreferenceDoubleValue(2, 0.000004)
            sw.SetUserPreferenceDoubleValue(3, 0.0436332313)
            if sw.GetUserPreferenceIntegerValue(SW_STL_QUALITY) != 3:
                raise SolidWorksError("Cannot select custom STL tolerances")
        sw.SetUserPreferenceToggle(SW_STL_BINARY_FORMAT, bool(binary))
        sw.SetUserPreferenceToggle(SW_STL_SHOW_INFO_ON_SAVE, False)

    def save_document(self, doc: Any, output_path: str | Path) -> Path:
        """Save a SolidWorks document to .SLDPRT or export to .STL / .STEP via Extension.SaveAs3."""
        path = Path(output_path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() == ".stl":
            self.configure_stl_export_mm(binary=True)

        errors = vt_byref_long(0)
        warnings = vt_byref_long(0)
        ext = doc.Extension
        ok = ext.SaveAs3(
            str(path),
            SW_SAVE_AS_CURRENT_VERSION,
            SW_SAVE_AS_SILENT,
            vt_null_dispatch(),
            vt_null_dispatch(),
            errors,
            warnings,
        )
        if not ok or not path.exists():
            # Fallback to SaveAs if SaveAs3 returns False on certain export extensions
            err_code = doc.SaveAs(str(path))
            if not path.exists():
                raise SolidWorksError(
                    f"Failed to save/export '{path}' (SaveAs3 errors={errors.value}, warnings={warnings.value}, SaveAs={err_code})"
                )
        return path

    def close_document(self, doc: Any) -> None:
        """Close ONLY the specified document by its exact title (never touches user documents)."""
        if doc is None:
            return
        title = str(sw_get(doc, "GetTitle"))
        if title:
            self.app.CloseDoc(title)

    def activate_document(self, title: str) -> None:
        """Optionally restore focus to a previously open document without modifying it."""
        if not title:
            return
        errors = vt_byref_long(0)
        self.app.ActivateDoc3(title, False, 0, errors)

    def disconnect(self) -> None:
        """Release COM reference (never exits the user's running SolidWorks application)."""
        self._sw = None
        if self._co_initialized:
            pythoncom.CoUninitialize()
            self._co_initialized = False

    def __enter__(self) -> "SolidWorksSession":
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.disconnect()

"""Tests for SolidWorks COM API unit conversion, connection, and parametric modeling verification."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

pytest.importorskip("pythoncom", reason="Run CAD tests with the separate SolidWorks Python environment")

from opto3d.cad.competition_parts import TestMountSpec, build_competition_test_mount
from opto3d.cad.sw_constants import deg_to_rad, m3_to_mm3, m_to_mm, mm_to_m


def test_unit_conversions_exact() -> None:
    assert math.isclose(mm_to_m(100.0), 0.1, rel_tol=1e-12)
    assert math.isclose(m_to_mm(0.036), 36.0, rel_tol=1e-12)
    assert math.isclose(m3_to_mm3(1e-6), 1000.0, rel_tol=1e-12)
    assert math.isclose(deg_to_rad(45.0), math.pi / 4.0, rel_tol=1e-12)


def test_competition_mount_analytical_spec() -> None:
    spec = TestMountSpec()
    assert spec.expected_size_xyz_mm == (100.0, 80.0, 36.0)
    assert 128800.0 < spec.analytical_volume_mm3 < 128810.0


def _try_import_win32com() -> bool:
    try:
        import pythoncom  # noqa: F401
        import win32com.client  # noqa: F401

        return True
    except ImportError:
        return False


@pytest.mark.skipif(not _try_import_win32com(), reason="pywin32 not installed in this Python interpreter")
def test_solidworks_live_reopen_and_parametric_roundtrip(tmp_path: Path) -> None:
    """Real SolidWorks COM API end-to-end test: build, save SLDPRT+STL, reopen, verify geometry."""
    from opto3d.cad.part_builder import ParametricPartBuilder
    from opto3d.cad.sw_session import SolidWorksError, SolidWorksSession

    spec = TestMountSpec()
    prt_path = tmp_path / "pytest_mount.SLDPRT"
    stl_path = tmp_path / "pytest_mount.STL"

    try:
        with SolidWorksSession() as sw:
            info = sw.get_info()
            assert info.revision_number
            assert Path(info.default_part_template).exists()
            original_active = info.active_doc_title

            doc = sw.new_part()
            try:
                builder = ParametricPartBuilder(sw, doc)
                build_competition_test_mount(builder, spec)
                sw.save_document(doc, prt_path)
                sw.save_document(doc, stl_path)
            finally:
                sw.close_document(doc)

            assert prt_path.exists() and prt_path.stat().st_size > 10_000
            assert stl_path.exists() and stl_path.stat().st_size > 1_000

            reopened = sw.open_part(prt_path, silent=True)
            try:
                ver = ParametricPartBuilder.verify_part_document(reopened)
            finally:
                sw.close_document(reopened)

            if original_active:
                sw.activate_document(original_active)
    except SolidWorksError as exc:
        pytest.skip(f"SolidWorks COM instance unavailable: {exc}")

    assert ver.solid_body_count == 1
    for actual, expected in zip(ver.size_xyz_mm, spec.expected_size_xyz_mm):
        assert abs(actual - expected) < 0.01
    vol_err_pct = abs(ver.volume_mm3 - spec.analytical_volume_mm3) / spec.analytical_volume_mm3 * 100.0
    assert vol_err_pct < 0.01
    assert abs(ver.center_of_mass_mm[0]) < 0.01
    assert abs(ver.center_of_mass_mm[1]) < 0.01

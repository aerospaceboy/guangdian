"""The viewer is lossless, local, and cannot turn a missing patch into a hole."""

import base64
from dataclasses import replace
import json
from pathlib import Path
import re
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.volume.heightmap import HeightMap
from opto3d.reconstruction.relief import depressions
from opto3d.station import sections
from opto3d.utils.atomic import write_json


def fixture(theta=0.0, pitch=0.2):
    x = np.arange(-34, 34, pitch)
    y = np.arange(-23, 23, pitch)
    xx, yy = np.meshgrid(x, y)
    u = xx * np.cos(theta) + yy * np.sin(theta)
    v = -xx * np.sin(theta) + yy * np.cos(theta)
    domain = np.hypot(xx, yy) < 29
    z = np.where((np.abs(u) < 18) & (np.abs(v) < 14), 25.0, 0.0)
    z[(np.abs(u + 8) < 4) & (np.abs(v - 3) < 4)] = 19.5
    z[np.hypot(u - 8, v + 4) < 4] = 0.0
    z[~domain] = np.nan
    return HeightMap(z, x, y, pitch, 120, domain)


def report(g):
    return dict(
        synthetic=True,
        source="B_pockets",
        pitch_mm=g.pitch,
        step_deg=0.5,
        algorithm="E6",
        warnings=[],
        slices_mm3=g.volume_mm3,
        mesh_mm3=g.volume_mm3,
        height_mm3=g.volume_mm3,
        missing_fraction=g.missing_fraction,
    )


@pytest.mark.parametrize("angle", [0.0, 0.15, 0.47, 0.84])
@pytest.mark.parametrize("pitch", [0.17, 0.24, 0.33])
def test_locator_independent_of_orientation_does_not_edit_surface(angle, pitch):
    g = fixture(angle, pitch)
    old = g.values.copy()
    holes = depressions(g)
    assert len(holes) == 2
    a, b = sorted(holes, key=lambda q: q["depth_mm"])
    assert a["kind"] == "recess" and a["depth_mm"] == 5.5
    assert b["kind"] == "platen" and b["floor_mm"] == 0
    assert a["area_mm2"] == pytest.approx(64, rel=0.105)
    assert b["area_mm2"] == pytest.approx(16 * np.pi, rel=0.08)
    np.testing.assert_array_equal(g.values, old)


@pytest.mark.parametrize("case", ["rim", "void", "slope", "open", "two_levels", "floor"])
def test_locator_abstains_on_damaged_or_nonplanar_features(case):
    g = fixture()
    z = g.values
    x, y = np.meshgrid(g.x, g.y)
    if case == "rim":
        z[np.hypot(x + 8, y - 7.9) < 0.42] = np.nan
    elif case == "void":
        z[z == 19.5] = np.nan
    elif case == "slope":
        z[z == 19.5] += x[z == 19.5] * 0.6
    elif case == "open":
        z[(abs(y - 3) < 0.6) & (x < -8)] = 0
    elif case == "two_levels":
        z[(z == 19.5) & (x < -8)] = 0
    elif case == "floor":
        z[np.hypot(x + 8, y - 3) < 0.32] = np.nan
    assert [q["kind"] for q in depressions(g)] == ["platen"]


def decode(payload, n):
    b = np.frombuffer(base64.b64decode(payload["codes"]), dtype="u1")
    codes = ((b[:, None] >> np.arange(0, 8, 2)) & 3).ravel()[:n]
    raw = np.frombuffer(base64.b64decode(payload["z"]), dtype="<f8")
    z = np.full(n, np.nan)
    z[codes == 2] = 0
    z[codes == 3] = raw
    return codes > 0, z


@pytest.mark.parametrize("pitch", [0.13, 0.17, 0.2, 0.3])
def test_section_export_roundtrips_all_cells_and_never_embeds_paths(tmp_path, pitch):
    g = fixture(0.12, pitch)
    g.values[3:7, 70:82] = np.nan
    g.values[g.values > 0] += np.pi
    alt = replace(g, values=g.values.copy())
    alt.values[alt.values > 0] -= 0.46274656733
    r = report(g)
    r.update(
        echo_sensitivity=dict(available=True, height_cm3=alt.volume_mm3 / 1000, delta_cm3=-1),
        acquisition=dict(serial="SECRET_SERIAL", folder="PRIVATE_PATH"),
        warnings=["</script><script>console.error(1)</script>"],
    )
    html = sections.viewer(r, g, alt)
    assert "SECRET_SERIAL" not in html and "PRIVATE_PATH" not in html
    assert r["warnings"][0] not in html and "default-src 'none'" in html
    assert "https://" not in html and "http://" not in html
    data = json.loads(
        re.search(r'<script id="payload" type="application/json">(.*?)</script>', html)[1]
    )
    assert data["warnings"] == r["warnings"]
    for name, original in (("primary", g), ("other", alt)):
        domain, z = decode(data[name], original.values.size)
        np.testing.assert_array_equal(domain, g.domain.ravel())
        np.testing.assert_array_equal(z, original.values.ravel())
    write_json(tmp_path / "report.json", r)
    np.savez(
        tmp_path / "height.npz",
        height_mm=g.values,
        domain=g.domain,
        x_mm=g.x,
        y_mm=g.y,
        echo_comparison_mm=alt.values,
    )
    assert sections.from_folder(tmp_path) == html


def test_reject_mismatched_grid_or_comparison():
    g = fixture()
    r = report(g)
    with pytest.raises(ValueError, match="坐标"):
        sections.viewer(r, replace(g, x=g.x[::-1]))
    with pytest.raises(ValueError, match="体积"):
        sections.viewer(dict(r, height_mm3=0.0), g)
    with pytest.raises(ValueError, match="对照"):
        sections.viewer(r, g, g)
    with pytest.raises(ValueError, match="对照"):
        sections.viewer(dict(r, echo_sensitivity={"available": True}), g)


def test_near_plate_speckle_and_unresolved_slot_are_not_filled():
    g = fixture()
    x, y = np.meshgrid(g.x, g.y)
    g.values[(np.hypot(x - 8, y + 4) < 0.35)] = 0.08
    g.values[np.hypot(x + 8, y - 3) < 0.35] = np.nan
    before = g.values.copy()
    unresolved = []
    features = depressions(g, unresolved=unresolved)
    assert len(features) == len(unresolved) == 1
    assert features[0]["kind"] == "platen" and 0.95 < features[0]["zero_fraction"] < 1
    assert "depth_mm" not in unresolved[0]
    assert unresolved[0]["missing_cells"] > 0
    np.testing.assert_array_equal(g.values, before)
    g.values[np.hypot(x - 8, y + 4) < 0.35] = 0.8
    assert not depressions(g)

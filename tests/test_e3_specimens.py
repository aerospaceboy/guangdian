"""Check CAD-sized objects without COM and without treating overhang as solid volume."""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from opto3d.station.specimens import GAUGE, TWIN, VOLUMES, hidden_regions, upper_surface, visible
from opto3d.scanning.analysis import simulate
from verify_generalization import elevations, OBJECTS


def test_cad_dimensions_and_projected_hidden_material():
    assert VOLUMES[GAUGE] == pytest.approx(598793.6436216)
    assert VOLUMES[TWIN] == pytest.approx(395202.9310436)
    assert hidden_regions()["hidden_mm3"] == pytest.approx(1573.465026, abs=1e-5)
    x = np.array([0.0, 20.0, -20.0, 0.0, 31.0, 41.0])
    y = np.array([0.0, 0.0, 0.0, 22.0, 0.0, 0.0])
    assert np.array_equal(upper_surface(GAUGE, x, y), [115, 115, 115, 115, 120, 0])
    assert np.array_equal(
        upper_surface(TWIN, np.array([-18.0, 0.0, 18.0, 27.0, 39.0, 46.0]), 0.0),
        [100, 57, 95, 95, 45, 0],
    )


def test_wall_masks_respect_eye_and_beam_paths():
    x = np.array([0.0, 0.0, 0.0, 0.0])
    y = np.array([0.0, -6.0, 55.0, -55.0])
    z = upper_surface(GAUGE, x, y)
    assert visible(GAUGE, x, y, z, (x, y, 280.0)).all()
    # A common eye 280 mm above the centre sees both bore bottoms but
    # the two plate points at r=55 pass behind the 120 mm high wall.
    assert np.array_equal(visible(GAUGE, x, y, z, (0.0, 0.0, 280.0)), [True, True, False, False])
    assert np.array_equal(visible(GAUGE, x, y, z, (0.0, -175.0, 280.0)), [True, False, False, True])
    pt = np.array([0.0])
    h = upper_surface(TWIN, pt, pt)
    assert visible(TWIN, pt, pt, h, (0.0, 0.0, 300.0))[0]
    assert not visible(TWIN, pt, pt, h, (155.0, 0.0, 320.0))[0]


@pytest.mark.parametrize("shape", [GAUGE, TWIN])
def test_optical_visibility_has_real_unknowns(shape):
    r = simulate(shape, step=0.5)
    if shape == GAUGE:
        assert max(r.report["errors_pct"]) < 0.5
        assert not r.report["warnings"]
        grid = r.grid

        def patch(x, y):
            h = grid.values[np.ix_(abs(grid.y - y) < 1.25, abs(grid.x - x) < 1.25)]
            return np.nanmedian(h)

        for x, y in ((0, 0), (20, 0), (-20, 0), (0, 22)):
            assert patch(32, 0) - patch(x, y) == pytest.approx(5.0, abs=0.05)
    else:
        assert any("倒扣" in s for s in r.report["warnings"])
        assert r.report["missing_fraction"] > 0 and not r.report["correction"]["applied"]
        assert np.any(np.isnan(r.grid.values[r.grid.domain]))


@pytest.mark.parametrize("model", list(OBJECTS))
def test_secondary_forward_model_analytic_mass(model):
    # Integrate the definition itself in an unrelated fine lattice, not
    # through the measurement pipeline. Catch sign and unit mistakes.
    r = np.arange(-65 + 0.025, 65, 0.05)
    volume = 0.0
    for start in range(0, len(r), 100):
        volume += (
            float(elevations(model, r[:, None], r[None, start : start + 100], 17.75).sum())
            * 0.05**2
        )
    assert volume == pytest.approx(OBJECTS[model][0], rel=0.0005)

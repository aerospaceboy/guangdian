"""Fit quality must include observations that did not influence the estimate."""

from dataclasses import replace
import json
from pathlib import Path
import sys

import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from opto3d.calibration.laser_plane_calib import (
    LaserPoseObservation,
    calibrate_laser_plane_from_observations as fit,
    save_laser_plane_calibration as save,
    load_laser_plane_calibration as load,
    validate_laser_plane,
    _photometric_weights,
)
from opto3d.station.correction import (
    collect_reference,
    signature,
    apply_scale,
    fit_scale,
    Reference,
)
from run_volume import main


def views(count=7):
    x = np.linspace(-30, 30, 100)
    result = []
    for i in range(count):
        z = 230 + 20 * i
        p = np.c_[x, np.full(len(x), 40.0), np.full(len(x), z)]
        result.append(LaserPoseObservation(f"P{i}", 0.04, len(x), p, np.array([0.0, 0.0, 1.0]), -z))
    return result


def test_dense_nearly_identical_pose_groups_count_once(tmp_path):
    data = views()
    source = data[1]
    source.in_board_points_3d_mm[:, 1] += 0.012
    r = fit("a", data)
    another = fit("a", [*data, *[replace(source, pose_name=f"repeat{i}") for i in range(16)]])
    assert r.pose_count == another.pose_count == 7 and len(another.held_out_rmse_mm) == 7
    assert np.allclose(r.abcd, another.abcd, atol=2e-5, rtol=0)
    assert max(another.held_out_rmse_mm.values()) == pytest.approx(0.012, abs=0.0001)
    path = save(another, tmp_path / "test.yaml")
    assert load(path).held_out_rmse_mm == another.held_out_rmse_mm
    original = path.read_bytes()
    bad = replace(another, held_out_rmse_mm={**another.held_out_rmse_mm, "P0": 0.22})
    with pytest.raises(ValueError, match="Held-out"):
        save(bad, path)
    assert path.read_bytes() == original


def test_high_leverage_pose_despite_low_in_sample_error():
    data = views(5)
    for row, z in zip(data, [260, 262, 264, 266, 360]):
        row.in_board_points_3d_mm[:, 2] = z
        row.board_d_mm = -z
    # An inaccurate high board could otherwise rotate the fitted plane while
    # contributing almost no residual. The first four constrain the withheld prediction.
    data[-1].in_board_points_3d_mm[:, 1] += 0.62
    with pytest.raises(ValueError, match="Held-out"):
        fit("a", data)


@pytest.mark.parametrize("invalid", [0.0, -1.0, np.nan, 1.2])
def test_bad_weight_rejected(invalid):
    data = views()
    data[0].weights = np.full(100, invalid)
    with pytest.raises(ValueError, match="weights"):
        fit("a", data)


def test_contrast_weight_does_not_exclude_residuals():
    dark = np.full((50, 90, 3), 30, np.uint8)
    dark[:, 46:] = 192
    on = dark.copy()
    on[10, 11, 2] = 255
    w = _photometric_weights(dark, on, np.array([[12, 31], [43, 23], [11, 10]], float), 3.0)
    assert w[0] > w[1] > 0 and w[0] > w[2] > 0
    data = views()
    for obs in data:
        obs.weights = np.ones(100)
        obs.weights[:20] = 0.02
        obs.in_board_points_3d_mm[:20, 1] += 5
    with pytest.raises(ValueError, match="ratio"):
        fit("a", data)


def test_old_yaml_remains_usable_and_quality_is_checked(tmp_path):
    path = save(fit("a", views()), tmp_path / "x.yaml")
    raw = yaml.safe_load(path.read_text("utf8"))
    raw.pop("held_out_rmse_mm")
    path.write_text(yaml.safe_dump(raw), "utf8")
    validate_laser_plane(load(path))
    with pytest.raises(ValueError):
        validate_laser_plane(replace(load(path), max_inlier_mm=np.inf))
    with pytest.raises(ValueError):
        validate_laser_plane(load(path), target_plane_rmse_mm=0.2)


def test_cli_keeps_synthetic_axis_out_of_config(tmp_path):
    f = tmp_path / "fixture.npz"
    np.savez(f, origin_json=json.dumps({"serial": "SIM-E2", "synthetic": True}))
    assert main(["--fit-axis", str(f)]) == 2


def test_correction_models_cannot_cross_versions():
    q = dict(
        height_mm3=230000.0,
        volume_cm3=230.0,
        step_deg=0.5,
        algorithm="E3",
        pitch_mm=0.2,
        radius_mm=90,
        support_mm=0.26,
        base_tolerance_mm=0.05,
        angular_support=True,
        synthetic=False,
        replayed=False,
        warnings=[],
        assessment="measured",
        acquisition=dict(
            synthetic=False,
            mode="measure",
            serial="FIXTURE",
            status="complete",
            calibration_id="ABC",
            step_deg=0.5,
            exposure_us=2000,
            gain_db=0.0,
            run_id="new",
        ),
    )
    ref, scope = collect_reference("X", "train", 229.0, q)
    refs = [
        Reference(str(i), "train" if i < 4 else "check", v, v * 1.015, str(i))
        for i, v in enumerate((51, 100, 405, 700, 130, 604))
    ]
    previous = fit_scale(refs, dict(scope, algorithm="E2"))
    current = fit_scale(refs, scope)
    apply_scale(q, previous)
    assert not q["correction"]["applied"]
    apply_scale(q, current)
    assert q["correction"]["applied"]
    q["replayed"] = True
    apply_scale(q, current)
    assert not q["correction"]["applied"]
    q["acquisition"]["acquisition_algorithm"] = "E3"
    apply_scale(q, current)
    assert q["correction"]["applied"]

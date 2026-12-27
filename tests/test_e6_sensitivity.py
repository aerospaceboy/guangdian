"""Use a repeated contaminant to test the comparison, never to fit its threshold."""

from pathlib import Path
import sys

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.reconstruction.fusion import Profile, fuse
from opto3d.scanning.analysis import evaluate
from opto3d.scanning.devices import Stopped
from opto3d.scanning.sensitivity import compare_echoes, echo_note
from opto3d.volume import measure


def observations(mode, sign=1, channel=0):
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    x, y = np.meshgrid(np.arange(180) * 0.12 - 10.74, np.arange(90) * 0.24 - 10.68)
    frames = []
    for a in range(360):
        z = np.where(np.hypot(x, y) < 9, 30.0, 0.0)
        z[np.hypot(x - 5, y - 3) < 1.6] = 0.0
        z[np.hypot(x + 4, y + 3) < 2.0] = 25.0
        j = a % 90
        xyz = np.c_[x[j], y[j], z[j]]
        rot = axis.basis() @ Rotation.from_euler("z", a, degrees=True).as_matrix().T
        for i, k in enumerate(("laser_a", "laser_b")):
            p = xyz
            if i == channel and (mode == "both" or (mode == "first" and a < 180)):
                mask = (abs(x[j] - 1) < 2.3) & (abs(y[j] + 1) < 2.3) & (xyz[:, 2] == 30)
                p = np.vstack((xyz, xyz[mask] + [0.056, 0, sign * 6]))
            frames.append(Profile(a, k, p @ rot))
    return frames, axis


@pytest.mark.parametrize("sign,channel", [(1, 0), (-1, 1)])
def test_only_disputed_observations_change_and_original_is_still_primary(tmp_path, sign, channel):
    frames, axis = observations("both", sign, channel)
    margin = np.hypot(0.16, 90 * np.sin(np.deg2rad(0.5)))
    ref = measure(
        fuse(frames, axis, radius=10 + margin), bounds=(-10, 10, -10, 10), radius=10, step_deg=1.0
    )
    kwargs = dict(
        source="unit", step=1.0, radius=10, synthetic=True, position_count=360, save_cloud=False
    )
    data = evaluate(frames, axis, folder=tmp_path / "result", **kwargs)
    r = data.report
    assert r["height_mm3"] == ref.height_mm3 and r["mesh_mm3"] == ref.mesh_mm3
    assert r["warnings"] and r["warnings"][0].endswith("请复测")
    t = r["echo_sensitivity"]
    assert t["comparison_only"] and t["primary_unchanged"] and t["excluded_candidates"] > 100
    assert t["delta_cm3"] * sign < 0 and t["changed_cells"] > 40
    assert t["newly_missing_cells"] == t["newly_observed_cells"] == 0
    control = evaluate(*observations("none"), **kwargs)
    assert "echo_sensitivity" not in control.report and control.comparison is None
    # Near the real recess the other channel is not flat. Leave such
    # candidates in both branches rather than claiming perfect recovery.
    injected = sum(len(f.points_mm) - 180 for f in frames)
    assert 0 < t["excluded_candidates"] < injected
    primary_change = abs(r["height_mm3"] - control.report["height_mm3"])
    secondary_change = abs(1000 * t["height_cm3"] - control.report["height_mm3"])
    assert 0 < secondary_change < 0.1 * primary_change
    g = data.comparison
    nearby = (abs(g.x[None, :] - 1) < 2.6) & (abs(g.y[:, None] + 1) < 2.6)
    np.testing.assert_allclose(
        g.values[~nearby], control.grid.values[~nearby], rtol=0, atol=1.0e-10
    )
    with np.load(data.folder / "height.npz", allow_pickle=False) as f:
        np.testing.assert_array_equal(f["echo_comparison_mm"], g.values)
        np.testing.assert_array_equal(f["height_mm"], data.grid.values)
    assert (data.folder / "截面复核.html").stat().st_size > 2000
    # The measured through return and a nearby blind recess survive the trial.
    for x, y, height in [(5, 3, 0), (-4, -3, 25)]:
        assert g.values[np.argmin(abs(g.y - y)), np.argmin(abs(g.x - x))] == pytest.approx(height)


def test_open_and_cancel_only_one_branch(tmp_path):
    opts = dict(source="unit", step=1, radius=10, synthetic=True, save_cloud=False)
    source = observations("first")
    normal = evaluate(*source, **opts)
    assert "echo_sensitivity" not in normal.report
    flag = []

    def progress(stage, *a):
        if stage == "sensitivity":
            flag.append(stage)

    def check():
        if flag:
            raise Stopped()

    with pytest.raises(Stopped):
        evaluate(
            *observations("both"),
            folder=tmp_path / "stop",
            progress=progress,
            check=check,
            **opts
        )
    assert not (tmp_path / "stop/report.json").exists() and len(flag) == 1


def test_lack_of_positive_surface_is_explicit():
    empty = np.zeros((12, 3))
    report, grid = compare_echoes(
        [empty, empty],
        {"secondary_echo": {"A": {"preserved": 12}}},
        None,
        None,
        dict(bounds=(-1, 1, -1, 1)),
        lambda: None,
    )
    assert grid is None and not report["available"] and "未测得正体积" in echo_note(report)

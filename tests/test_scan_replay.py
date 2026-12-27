"""Manifest integrity, uncertainty and real CLI output contract."""

import csv
import json
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from opto3d.scanning.analysis import replay, simulate
from opto3d.scanning.capture import storage_bytes
from opto3d.scanning.manifest import Scan, iter_profiles
from opto3d.scanning.workbench import Workbench
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.volume.heightmap import SurfaceIndex, heightmap
from opto3d.volume.pipeline import measure
from opto3d.volume.slice_integral import slice_integral
from opto3d.volume.mesh_volume import mesh_volume
from opto3d.utils.image_io import load_image


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields.split(","))
        w.writerows(rows)
    return path


def photos():
    return [
        [i / 2, c, f"{i}_{c}.bmp", f"{i}_off.bmp"]
        for i in range(720)
        for c in ("laser_a", "laser_b")
    ]


@pytest.mark.parametrize(
    "issue",
    [
        "partial",
        "missing",
        "gap",
        "duplicate",
        "out",
        "incomplete",
        "same",
        "mixed",
        "unknown",
        "status",
        "step",
        "frame",
        "invalid_axis",
        "dos",
    ],
)
def test_bad_scans_fail_closed(issue, tmp_path):
    rows = photos()
    title = "angle_deg,laser_id,on,off"
    name = "scan.csv"
    if issue == "partial":
        name = "incomplete.csv"
    if issue == "missing":
        rows.pop()
    if issue == "gap":
        del rows[12:14]
    if issue == "duplicate":
        rows.append(rows[0])
    if issue == "out":
        rows[0][0] = 360
    if issue == "same":
        rows[0][2] = rows[0][3]
    if issue == "mixed":
        title += ",csv"
    if issue == "unknown":
        rows[0][1] = "foo"
    if issue == "invalid_axis":
        rows[0][0] = "nan"
    if issue == "dos":
        rows[0][0] = "-inf"
    if issue in ("status", "step"):
        meta = dict(status="failed" if issue == "status" else "complete", step_deg=1)
        (tmp_path / "session.json").write_text(json.dumps(meta))
    if issue == "frame":
        title += ",on_frame,off_frame,exposure_us,gain_db"
        for i, row in enumerate(rows):
            n = i // 2 * 3
            row.extend([n + 1 + i % 2, n, 2000, 0.0])
        rows[0][-3] = rows[0][-4]
    path = write_csv(tmp_path / name, title, rows)
    with pytest.raises((ValueError, FileNotFoundError)):
        Scan.read(path)


def test_metric_replay_does_not_need_camera_or_planes(tmp_path):
    data = tmp_path / "中文路径"
    data.mkdir()
    axis = AxisCalibration([0, 0, -1], [0, 0, 310], [0, 0, -1], -310)
    axis.save(data / "calib_axis.yaml")
    r = np.arange(-44.9, 45, 0.2)
    z = 310.0 - np.where(np.abs(r) < 30, 45, 0)
    write_csv(data / "left.csv", "x_mm,y_mm,z_mm", zip(r, r * 0, z))
    write_csv(data / "right.csv", "x_mm,y_mm,z_mm", zip(r * 0, r, z))
    rows = [
        [k / 2, "laser_" + tag, name + ".csv"]
        for k in range(720)
        for tag, name in (("a", "left"), ("b", "right"))
    ]
    path = write_csv(data / "scan.csv", "angle_deg,laser_id,csv", reversed(rows))
    scan = Scan.read(path)
    assert not scan.images and scan.step == 0.5
    assert next(iter_profiles(scan)).laser_id == "laser_a"
    out = replay(path, data, radius=43, folder=tmp_path / "结果", workers=2)
    assert out.report["assessment"] == "measured"
    assert out.report["volume_cm3"] == pytest.approx(np.pi * 30**2 * 45 / 1000, rel=0.01)
    assert np.array_equal(load_image(out.folder / "height.png"), out.preview)
    assert (out.folder / "cloud.ply").read_bytes().startswith(b"ply\nformat binary_little_endian")
    assert json.loads((out.folder / "report.json").read_text("utf8")) == out.report
    assert (out.folder / "height.npz").stat().st_size > 0
    with pytest.raises(FileExistsError):
        replay(path, data, radius=43, folder=out.folder)


def test_simulation_and_sparse_warning(tmp_path):
    r = simulate("A_cylinder", step=1, folder=tmp_path / "preview", save_cloud=False)
    assert r.report["assessment"] == "simulation" and r.report["synthetic"]
    assert any("预览" in m for m in r.report["warnings"])
    fixed = simulate("A_cylinder", step=1, adapt=False)
    assert fixed.report["missing_fraction"] > 0.20
    assert r.report["missing_fraction"] < 0.001
    assert max(r.report["errors_pct"]) < 0.3
    assert not (r.folder / "cloud.ply").exists()


def test_adaptive_support_respects_void_and_unknown():
    xy = np.arange(-65, 65, 0.25)
    points = np.c_[xy, xy * 0, np.full(len(xy), 8.0)]
    surf = SurfaceIndex(points, 120, 0.05, 0.5)
    z = surf.sample(np.array([[64, 0.27], [64, 0.48], [25, 0.29]]), 0.26)
    assert z[0] == 8 and np.isnan(z[1:]).all()
    coarse = SurfaceIndex(points, 120, 0.05, 1.0)
    # Greater angular spacing may cover a tangential offset but never a pure
    # radial displacement beyond the end of a stripe.
    z = coarse.sample(np.array([[64, 0.54], [65.25, 0]]), 0.26)
    assert z[0] == 8 and np.isnan(z[1])
    grid = heightmap(surf, bounds=(-65, 65, -1, 1), pitch=0.25)
    void = grid.values > 0
    masked = heightmap(surf, bounds=(-65, 65, -1, 1), pitch=0.25, void_mask=void)
    assert masked.volume_mm3 == 0 and masked.missing_fraction > 0


def test_integrals_match_individual_queries():
    y, x = np.mgrid[-6:6:0.2, -6:6:0.2]
    cloud = np.c_[x.ravel(), y.ravel(), (np.hypot(x, y) < 4).ravel() * 10]
    opts = dict(radius=5, bounds=(-5, 5, -5, 5))
    report = measure(cloud, **opts)
    assert report.height_mm3 == heightmap(cloud, **opts).volume_mm3
    assert np.isclose(report.slices_mm3, slice_integral(cloud, **opts))
    assert np.isclose(report.mesh_mm3, mesh_volume(cloud, pitch=0.2 * 0.9, **opts))


def test_upgrade_mode_requires_calibration(tmp_path):
    from opto3d.scanning.capture import record

    assert storage_bytes(0.5, fmt="csv") < storage_bytes(0.5) / 10
    with pytest.raises(ValueError, match="完整标定"):
        record(None, None, tmp_path / "bad", fmt="csv")
    path = tmp_path / "保存位置"
    path.mkdir()
    work = Workbench(tmp_path / "工作站")
    original = work.store.current
    work.set_output(path)
    new = Workbench(tmp_path / "工作站")
    assert new.output == path and new.store.current == original

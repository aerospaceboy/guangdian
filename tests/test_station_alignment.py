"""Offline alignment tests, no motion and no physical calibration writes."""

from pathlib import Path
import sys
from dataclasses import replace
import json

import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from verify_image_scan import run
from opto3d.calibration.laser_plane_calib import load_laser_plane_calibration, validate_laser_plane
from opto3d.calibration.axis_calib import calibrate_axis
from opto3d.scanning.calibrations import CalibrationStore, Rig
from opto3d.scanning.alignment import fit_cylinder
from opto3d.scanning.manifest import LASERS
from opto3d.simulation import geometry
from opto3d.reconstruction.fusion import Profile, rewind


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    folder = tmp_path_factory.mktemp("artificial_photos")
    report = run(folder, sign=-1, prepare_only=True)
    return folder, report


def test_calibration_from_pixels_and_reversed_motor(dataset):
    folder, report = dataset
    store = CalibrationStore(folder / "synthetic-only")
    rig = Rig.load(store.current)
    assert store.status()[0]
    assert rig.axis.rotation_sign == -1
    assert report["detected_positions"] >= 32
    assert max(report["plane_rmse_mm"].values()) <= 0.10
    assert report["axis_center_error_mm"] < 0.07
    assert report["radial_rmse_mm"] < 0.15


def test_snapshot_and_atomic_set(dataset, tmp_path):
    root, _ = dataset
    original = CalibrationStore(root / "synthetic-only").current
    rig = Rig.load(original)
    store = CalibrationStore(tmp_path / "标定", original)
    first = store.publish_planes(rig.planes, serial="test")
    assert not store.status()[0]
    with pytest.raises(ValueError, match="序列号"):
        store.check_serial("other")
    with pytest.raises(ValueError):
        store.publish_axis(replace(rig.axis, fit_rmse_mm=0.4))
    assert store.current == first
    good = store.publish_axis(rig.axis)
    assert store.status()[0]
    failed = dict(rig.planes, laser_b=replace(rig.planes["laser_b"], rmse_mm=0.5))
    with pytest.raises(ValueError):
        store.publish_planes(failed)
    assert store.current == good
    local = tmp_path / "session" / "calibration"
    copy = store.snapshot(local)
    assert np.allclose(copy.axis.c, rig.axis.c)
    store.publish_planes(rig.planes)
    assert not store.status()[0]
    assert Rig.load(local).axis.rotation_sign == -1


def test_invalid_plane_coefficients_and_scale(dataset, tmp_path):
    folder, _ = dataset
    p = CalibrationStore(folder / "synthetic-only").current / "calib_laser_b.yaml"
    orig = load_laser_plane_calibration(p)
    d = yaml.safe_load(p.read_text("utf8"))
    d["plane_equation_mm"] = {k: 2 * v for k, v in d["plane_equation_mm"].items()}
    path = tmp_path / "plane.yaml"
    path.write_text(yaml.safe_dump(d), encoding="utf8")
    assert np.allclose(load_laser_plane_calibration(path).abcd, orig.abcd)
    d["plane_equation_mm"]["c"] = np.nan
    path.write_text(yaml.safe_dump(d), encoding="utf8")
    with pytest.raises(ValueError):
        load_laser_plane_calibration(path)
    for bad in (
        replace(orig, rmse_mm=np.nan),
        replace(orig, rmse_mm=-0.1),
        replace(orig, total_points=0),
    ):
        with pytest.raises(ValueError):
            validate_laser_plane(bad)


def test_repeated_angles_do_not_count():
    a = np.tile(np.arange(0, 360, 90), 2)
    with pytest.raises(ValueError, match="distinct"):
        calibrate_axis(a, np.ones((8, 3)), np.eye(3))


def axis_sets(sign, offset=11):
    cfg, _, R, pupil, axis = geometry()

    def pair(angle, empty=False):
        out = []
        for k, channel in zip("AB", LASERS):
            r = np.arange(-65, 65, 0.18)
            v = np.array(cfg[k][:2])
            xy = r[:, None] * (v / np.linalg.norm(v))
            t = np.deg2rad(sign * angle)
            top = np.linalg.norm(xy - offset * np.array([np.cos(t), np.sin(t)]), axis=1) < 29
            z = np.zeros_like(r) if empty else top * 40.0
            cloud = (np.c_[xy, z] - pupil) @ R.T
            out.append(Profile(angle, channel, cloud))
        return out

    return [p for a in range(0, 360, 10) for p in pair(a)], pair(0, True), axis


@pytest.mark.parametrize("sign", [1, -1])
def test_calibrate_3d_chords(sign):
    profiles, empty, truth = axis_sets(sign)
    fit = fit_cylinder(profiles, empty)
    axis = fit.axis
    assert axis.rotation_sign == sign and np.linalg.norm(axis.c - truth.c) < 0.05
    assert np.linalg.norm(axis.n - truth.n) < 0.001
    flat = [rewind([q], a, axis) for q, a in zip(fit.centers, fit.angles)]
    assert np.max(np.linalg.norm(np.vstack(flat) - flat[0], axis=1)) < 0.25


def test_bad_target_rejections():
    profiles, empty, _ = axis_sets(1, offset=0)
    with pytest.raises(ValueError, match="eccentric"):
        fit_cylinder(profiles, empty)
    with pytest.raises(ValueError):
        fit_cylinder(profiles, empty[:1])
    with pytest.raises(ValueError):
        fit_cylinder(profiles[:4], empty)

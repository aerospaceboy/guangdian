"""Known-angle projections vs pixel-based motion inspection. No device enumeration."""

import json
from pathlib import Path
import sys
import csv

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.rotation import AngleCamera, difference, check_rotation, summary, TAGS
from opto3d.station.training import MarkerCamera, VirtualBoard
from opto3d.scanning.devices import Controller, Cancel, Stopped


def prepare(**kwargs):
    board = VirtualBoard(**kwargs)
    camera = MarkerCamera(board, seed=821, noise=3.0, offset=-15.386)
    ctl = Controller(board, Cancel())
    ctl.verify_link()
    ctl.identify()
    ctl.probe_drive()
    return board, camera, ctl


def test_rotation_360_projection_and_crossing():
    board, camera, ctl = prepare()
    detector = AngleCamera(camera.camera)
    a = detector.detect(camera.frame().image_bgr)
    assert a.counts == 5
    for x in [
        0.0,
        0.25,
        0.5,
        1.0,
        -1.0,
        15.0,
        45.0,
        90.0,
        120.0,
        150.0,
        179.5,
        180.0,
        181.0,
        270.0,
        330.0,
        359.5,
        360.0,
        720.0,
    ]:
        board.rotation = x
        p = detector.detect(camera.frame().image_bgr)
        assert abs((difference(a, p) - x + 180) % 360 - 180) < 0.06
        assert p.error_px < 0.35
    assert all(m not in board.log for m in ("A", "B", "POSE", "STEP"))


@pytest.mark.parametrize("step,sign", [(0.25, 1), (0.5, -1), (1.0, 1), (15, 1), (5, -1)])
def test_return_and_repeatability(step, sign, tmp_path):
    board, camera, ctl = prepare(sign=sign, backlash=0)
    info = check_rotation(
        camera, ctl, camera.camera, tmp_path / "正反", step=step, cycles=2, simulation=True
    )
    assert info["status"] == "complete" and info["synthetic"]
    assert info["command_rotation_sign"] == sign and not info["warnings"]
    assert info["peak_closure_deg"] < 0.045
    assert info["repeatability_range_deg"] < 0.055
    assert board.position == 0
    assert all(s not in ("A", "B", "POSE", "STEP") for s in board.log)
    with (tmp_path / "正反/rotation.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == info["stations"] == 4 * (8 if step <= 1 else int(360 / step))
    assert json.loads((tmp_path / "正反/rotation.json").read_text("utf8")) == info


@pytest.mark.parametrize("fault", ["reverse", "slip"])
def test_injected_fault_not_silently_accepted(tmp_path, fault):
    board, camera, ctl = prepare(
        backlash=0.65 if fault == "reverse" else 0, scale=0.995 if fault == "slip" else 1.0
    )
    r = check_rotation(
        camera, ctl, camera.camera, tmp_path / fault, step=15, cycles=2, simulation=True
    )
    assert r["warnings"]
    if fault == "reverse":
        assert abs(r["directional_difference_deg"] - 0.65) < 0.06
    else:
        assert abs(r["peak_closure_deg"] - 1.8) < 0.07


def test_missing_target_never_starts(tmp_path):
    board, camera, ctl = prepare()
    camera.tags.clear()
    with pytest.raises(ValueError, match="标记"):
        check_rotation(camera, ctl, camera.camera, tmp_path / "bad", simulation=True)
    assert not any(x.startswith("JOG") for x in board.log)


def test_motion_stuck_and_cancel(tmp_path):
    board, camera, ctl = prepare(scale=0.0)
    with pytest.raises(ValueError, match="已停止"):
        check_rotation(camera, ctl, camera.camera, tmp_path / "jam", simulation=True, step=0.25)
    assert len([x for x in board.log if x.startswith("JOG")]) == 1
    assert not (tmp_path / "jam/rotation.csv").exists()
    board, camera, ctl = prepare()
    with pytest.raises(Stopped):
        check_rotation(
            camera,
            ctl,
            camera.camera,
            tmp_path / "stop",
            simulation=True,
            progress=lambda *args: ctl.cancel.request(),
        )
    assert len([x for x in board.log if x.startswith("JOG")]) == 1
    assert (tmp_path / "stop/incomplete.csv").exists()
    assert (
        json.loads((tmp_path / "stop/rotation.json").read_text("utf8"))["status"] == "interrupted"
    )


def test_tilt_and_noisy_pose_guards():
    from types import SimpleNamespace

    with pytest.raises(ValueError, match="倾角"):
        difference(
            SimpleNamespace(rotation=np.eye(3)), SimpleNamespace(rotation=np.diag([1, -1, -1]))
        )
    _, cam, _ = prepare()
    with pytest.raises(ValueError, match="分辨率"):
        AngleCamera(cam.camera).detect(np.zeros((40, 40, 3), np.uint8))
    with pytest.raises(ValueError):
        summary([], 1, 2, 1)

"""Test early failure before motion and before any altered samples enter the fit."""

import json
from pathlib import Path
from types import SimpleNamespace
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.camera.frame_counter import follows
from opto3d.scanning import capture, manifest
from opto3d.scanning.alignment import load_triplet
from opto3d.reconstruction.fusion import Profile
from opto3d.scanning.devices import Cancel, Controller
from opto3d.station.training import VirtualBoard


class Camera:
    serial = "SIM-E2"
    synthetic = True

    def __init__(self, change=None):
        self.n = 0
        self.change = change

    def frame(self):
        self.n += 1
        f = SimpleNamespace(
            frame_num=self.n,
            exposure_time_us=1500.0,
            gain_db=0.0,
            image_bgr=np.full((9, 16, 3), self.n % 250, np.uint8),
        )
        if self.change:
            self.change(f)
        return f


def controller():
    b = VirtualBoard(diagnostics=True)
    c = Controller(b, Cancel())
    c.identify()
    assert c.check_revision() == "E6"
    return c, b


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6, 7])
def test_no_motion_for_bad_triplets(n, tmp_path):
    c, b = controller()

    def break_frame(f):
        if f.frame_num == n:
            if n == 1:
                f.gain_db = np.nan
            else:
                f.frame_num += 1

    with pytest.raises(RuntimeError):
        capture.record(Camera(break_frame), c, tmp_path / "frames", step=1, fmt="bmp")
    assert b.log.count("STEP") == (n - 1) // 3 and b.log[-1] == "!"
    assert b.log.count("A") == (n - 1) // 3 + ((n - 1) % 3 >= 1)
    assert b.log.count("B") == (n - 1) // 3 + ((n - 1) % 3 == 2)
    assert not (tmp_path / "frames/scan.csv").exists()


@pytest.mark.parametrize("maximum", [65535, 4294967295])
@pytest.mark.parametrize("first", [0, 1])
def test_counter_wraps_and_invalid_numbers(maximum, first):
    assert follows(maximum, first) and follows(maximum - 1, maximum)
    assert not follows(maximum, 2) and not follows(maximum, maximum)
    for n in (-1, 4294967296, True, 1.25, None):
        assert not follows(None, n)


def test_stationary_calibration_rejects_changed_photo_before_solving(tmp_path):
    c, _ = controller()
    folder = tmp_path / "姿态"
    trip = capture.photograph(Camera(), c, folder)
    np.testing.assert_array_equal(load_triplet(folder)[0], trip.dark)
    (folder / "a.bmp").write_bytes((folder / "b.bmp").read_bytes())
    with pytest.raises(ValueError, match="校验"):
        load_triplet(folder)
    info = json.loads((folder / "triplet.json").read_text("utf8"))
    del info["images_sha256"]
    (folder / "triplet.json").write_text(json.dumps(info), "utf8")
    with pytest.raises(ValueError, match="校验"):
        load_triplet(folder)


@pytest.mark.parametrize("fmt", ["bmp", "png", "csv"])
def test_frame_hashes_verified_at_actual_read_even_after_manifest_validation(
    tmp_path, monkeypatch, fmt
):
    c, b = controller()
    folder = tmp_path / fmt

    class Store:
        def check_serial(self, serial):
            pass

        def snapshot(self, folder, **kw):
            return SimpleNamespace(axis=None)

    def fake(angle, left, right, *args, **kw):
        return tuple(
            Profile(angle, k, np.array([[angle, im[0, 0, 0], 5.0]], float), signal_counts=(1, 0))
            for k, im in zip(("laser_a", "laser_b"), (left, right))
        )

    monkeypatch.setattr(capture, "fingerprint", lambda *_: "test")
    monkeypatch.setattr(capture, "reconstruct", fake)
    monkeypatch.setattr(manifest, "reconstruct", fake)
    rec = capture.record(Camera(), c, folder, step=1, fmt=fmt, calibration=Store())
    assert b.log.count("STEP") == 360
    scan = manifest.Scan.read(rec.path)
    pair = scan.pairs[1]
    expected = manifest.read_pair(pair, object())
    np.testing.assert_array_equal(expected[0].points_mm, rec.profiles[2].points_mm)
    for target in [pair.left.path, pair.right.path, pair.left.background]:
        if target is None:
            continue
        saved = target.read_bytes()
        target.write_bytes(scan.pairs[4].left.path.read_bytes())
        with pytest.raises(ValueError, match="校验"):
            manifest.read_pair(pair, object())
        target.write_bytes(saved)
    rec.path.write_bytes(rec.path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="清单与原记录"):
        manifest.Scan.read(rec.path)

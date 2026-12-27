"""Uncompressed NPZ round-trips, integrity checks and interrupted recordings."""

from pathlib import Path
from types import SimpleNamespace
from io import BytesIO
import json
import sys
import zipfile

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.scanning import bundle, capture
from opto3d.scanning.manifest import Scan, iter_profiles, read_pair
from opto3d.reconstruction.fusion import Profile
from opto3d.scanning.devices import Controller, Cancel, Stopped
from opto3d.station.training import VirtualBoard


class Camera:
    serial = "SIM-E2"
    synthetic = True
    count = 0

    def frame(self):
        self.count += 1
        return SimpleNamespace(
            image_bgr=np.zeros((8, 8, 3), np.uint8),
            frame_num=self.count,
            gain_db=0.0,
            exposure_time_us=2000.0,
        )


class Store:
    def check_serial(self, serial):
        assert serial == "SIM-E2"

    def snapshot(self, folder, need_axis):
        return SimpleNamespace(axis=None)


@pytest.fixture()
def virtual(monkeypatch):
    board = VirtualBoard()
    token = Cancel()
    token.event.wait = lambda *_: False
    ctl = Controller(board, token)
    ctl.verify_link(1)
    ctl.identify()
    rng = np.random.default_rng(17)

    def stereo(angle, *_):
        return tuple(
            Profile(angle, k, rng.normal(size=(43 + (int(angle) % 9), 3)), signal_counts=(50, 1))
            for k in ("laser_a", "laser_b")
        )

    monkeypatch.setattr(capture, "reconstruct", stereo)
    monkeypatch.setattr(capture, "fingerprint", lambda *_: "same")
    return ctl, board


@pytest.mark.parametrize("step", [0.25, 0.5, 1.0])
def test_archive_and_csv_index_are_lossless(virtual, tmp_path, step):
    ctl, board = virtual
    folder = tmp_path / "整圈单文件"
    rec = capture.record(Camera(), ctl, folder, step=step, fmt="npz", calibration=Store())
    scan = Scan.read(rec.path)
    assert board.position == 1440 and scan.meta["format"] == "npz"
    assert len(scan.pairs) == int(360 / step)
    assert rec.info["completed"] == len(scan.pairs)
    assert not (folder / "incomplete.npz").exists()
    assert [p.name for p in folder.glob("*.npz")] == ["profiles.npz"]
    assert len(list(folder.glob("*.csv"))) == 1
    data = list(iter_profiles(scan))
    assert len(data) == len(rec.profiles)
    assert all(
        a.angle_deg == b.angle_deg
        and a.laser_id == b.laser_id
        and np.array_equal(a.points_mm, b.points_mm)
        for a, b in zip(data, rec.profiles)
    )
    for orig, arr in zip(data[:2], read_pair(scan.pairs[0], None)):
        assert orig.points_mm.tobytes() == arr.points_mm.tobytes()
    with np.load(folder / "profiles.npz", allow_pickle=False) as p:
        assert len(p.files) == len(data)
        assert np.array_equal(p["p0000_a"], data[0].points_mm)


@pytest.mark.parametrize(
    "issue", ["crc", "index", "swapped", "incomplete", "no_meta", "extra", "duplicate"]
)
def test_changed_file_rejected(virtual, tmp_path, issue):
    ctl, _ = virtual
    folder = tmp_path / "bad"
    rec = capture.record(Camera(), ctl, folder, step=1.0, fmt="npz", calibration=Store())
    p = folder / "profiles.npz"
    index = rec.path
    session = folder / "session.json"
    info = json.loads(session.read_text("utf8"))
    if issue == "crc":
        raw = bytearray(p.read_bytes())
        raw[230] ^= 1
        p.write_bytes(raw)
    if issue == "index":
        index.write_bytes(index.read_bytes() + b"\n")
    if issue == "no_meta":
        session.unlink()
    if issue == "incomplete":
        info["completed"] -= 1
        session.write_text(json.dumps(info), "utf8")
    if issue in ("swapped", "duplicate"):
        t = index.read_text("utf-8-sig")
        if issue == "swapped":
            t = (
                t.replace("p0000_a", "OTHER")
                .replace("p0000_b", "p0000_a")
                .replace("OTHER", "p0000_b")
            )
        else:
            t = t.replace("p0000_a", "p0001_a")
        index.write_text(t, encoding="utf-8-sig")
        info["manifest_sha256"] = bundle.sha256_file(index)
        session.write_text(json.dumps(info), "utf8")
    if issue == "extra":
        with zipfile.ZipFile(p, "a") as archive:
            archive.writestr("extra", b"error")
        info["profiles_sha256"] = bundle.sha256_file(p)
        session.write_text(json.dumps(info), "utf8")
    with pytest.raises(ValueError):
        Scan.read(index)


@pytest.mark.parametrize("failure", ["stop", "disk"])
def test_incomplete_profile_archive_never_published(virtual, tmp_path, failure, monkeypatch):
    ctl, board = virtual
    folder = tmp_path / "partial"
    original = bundle.add_pair

    def save(writer, i, pair):
        if i == 11:
            if failure == "stop":
                ctl.cancel.request()
            else:
                raise OSError("full")
        return original(writer, i, pair)

    monkeypatch.setattr(bundle, "add_pair", save)
    with pytest.raises((Stopped, OSError)):
        capture.record(Camera(), ctl, folder, step=0.5, fmt="npz", calibration=Store())
    assert board.position == 22 and board.log[-1] == "!"
    assert (folder / "incomplete.csv").exists() and (folder / "incomplete.npz").exists()
    assert not (folder / "scan.csv").exists() and not (folder / "profiles.npz").exists()


@pytest.mark.parametrize(
    "data",
    [
        np.empty((0, 3)),
        np.zeros((1, 2)),
        np.full((4, 3), np.nan),
        np.ones((4, 3), dtype="f4"),
        np.zeros((17000, 3)),
    ],
)
def test_bad_arrays_do_not_get_reconstructed(data, tmp_path):
    f = BytesIO()
    np.save(f, data, allow_pickle=False)
    path = tmp_path / "bad.npz"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("p0000_a.npy", f.getvalue())
    with zipfile.ZipFile(path) as z, pytest.raises(ValueError):
        bundle.load_points(z, "p0000_a")

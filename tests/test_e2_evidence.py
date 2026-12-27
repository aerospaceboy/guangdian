"""Validate degraded images, provenance and interrupted result publication."""

from pathlib import Path
import csv
import json
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from verify_station_loop import VirtualCamera
from opto3d.scanning.devices import Triplet, Stopped
from opto3d.scanning.inspection import inspect_signals, summarize_signals, signal_notes
from opto3d.scanning.manifest import Scan
from opto3d.scanning import analysis


@pytest.mark.parametrize("case", ["nominal", "overexposure", "blackout", "noise"])
def test_raw_frame_inspection(tmp_path, case):
    cam = VirtualCamera(0.5, "A_cylinder", 1, stress={"overexposure": "glare"}.get(case, case))
    cam.count = 300
    frames = [cam.frame().image_bgr for _ in range(3)]
    if case == "blackout":
        frames[2] = frames[0].copy()
    shot = Triplet(*frames, (301, 302, 303), 2000.0, 0.0)
    r = inspect_signals(shot, ROOT / "config", tmp_path)
    assert (tmp_path / "overlay.png").is_file()
    assert json.loads((tmp_path / "signal.json").read_text("utf8"))["channels"] == r.stats
    if case == "blackout":
        assert r.stats["laser_b"]["points"] == 0 and "右光条" in r.notes[0]
    elif case == "overexposure":
        assert r.stats["laser_a"]["saturated_fraction"] > 0.80 and "左光条饱和" in r.notes[0]
        assert r.stats["laser_b"]["saturated_fraction"] == 0.0
    else:
        assert not r.notes


def test_glare_on_one_side_and_sparse_partner():
    rows = [("laser_a", i / 2, (850, 100 if i < 36 else 0)) for i in range(720)]
    rows.extend(("laser_b", i / 2, (20 if i == 85 else 900, 0)) for i in range(720))
    q = summarize_signals(rows)
    assert q["laser_a"]["saturated_fraction"] < 0.01
    assert q["laser_a"]["clipped_frames"] == 36
    assert q["laser_b"]["weakest_angle_deg"] == 42.5
    notes = signal_notes(q)
    assert "左光条饱和" in notes[0] and "右光条" in notes[1] and "42.5" in notes[1]
    assert not signal_notes({})
    with pytest.raises(ValueError):
        summarize_signals([("laser_a", 3, (90, 91))])


def ensure_set(tmp_path):
    target = tmp_path / "scan.csv"
    info = dict(
        status="complete",
        serial="SIMULATOR",
        run_id="demo",
        step_deg=1,
        synthetic=True,
        positions=360,
        completed=360,
        format="csv",
        exposure_us=2000,
        gain_db=0,
    )
    lines = [
        [i, "laser_" + k, f"{i}_{k}.csv", 3 * i + j, 3 * i, 2000, 0]
        for i in range(360)
        for j, k in enumerate(("a", "b"), 1)
    ]

    def update():
        with target.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow("angle_deg laser_id csv on_frame off_frame exposure_us gain_db".split())
            writer.writerows(lines)
        (target.parent / "session.json").write_text(json.dumps(info), "utf8")

    return target, info, lines, update


def test_new_session_metadata_is_verified_before_replay(tmp_path):
    path, meta, lines, write = ensure_set(tmp_path)
    for line in lines:
        (tmp_path / line[2]).write_bytes(b"placeholder")
    write()
    assert len(Scan.read(path).pairs) == 360
    for key, value in (
        ("synthetic", "False"),
        ("completed", 350),
        ("format", "bmp"),
        ("exposure_us", 1500),
        ("gain_db", 9),
        ("positions", 180),
    ):
        old = meta[key]
        meta[key] = value
        write()
        with pytest.raises(ValueError):
            Scan.read(path)
        meta[key] = old
    meta["axis_sha256"] = "0" * 64
    write()
    (tmp_path / "calib_axis.yaml").write_bytes(b"modified")
    with pytest.raises(ValueError, match="轴标定"):
        analysis.replay(path, tmp_path)
    lines[-1][2] = lines[-2][2]
    write()
    with pytest.raises(ValueError, match="重复"):
        Scan.read(path)


def test_cancel_during_pdf_does_not_publish_report(tmp_path, monkeypatch):
    cancelled = []

    def fake_pdf(data, folder, *, destination):
        file = destination / "测量报告.pdf"
        file.write_bytes(b"partial")
        cancelled.append(True)
        return file

    def check():
        if cancelled:
            raise Stopped("模拟报告阶段中止")

    monkeypatch.setattr(analysis, "measurement_report", fake_pdf)
    out = tmp_path / "中断"
    with pytest.raises(Stopped):
        analysis.simulate("A_cylinder", step=1, folder=out, check=check)
    assert (out / "height.npz").exists()
    assert not (out / "report.json").exists()
    assert not (out / "测量报告.pdf").exists()
    assert not (out / "测量摘要.txt").exists()
    assert not list(out.glob(".pending_*"))


@pytest.mark.parametrize(
    "mix", ["live_from_demo", "demo_from_live", "fake_serial", "wrong_planes", "old_demo"]
)
def test_axis_sources_remain_separate(tmp_path, mix):
    from opto3d.scanning.alignment import AxisFit
    from opto3d.scanning.devices import Cancel
    from opto3d.scanning.workbench import Workbench
    from opto3d.scanning.calibrations import PROFILE_FILES

    w = Workbench(tmp_path / "station", virtual=mix == "demo_from_live")
    fake = tmp_path / "local"
    fake.mkdir()
    for f in PROFILE_FILES:
        (fake / f).write_bytes(b"active")
    w.store.original = fake
    demo = mix in ("live_from_demo", "old_demo")
    origin = dict(
        serial="SIM-E2" if demo or mix == "fake_serial" else "REAL-FIXTURE",
        synthetic=demo,
        optics="different",
    )
    out = tmp_path / "axis.npz"
    if mix == "old_demo":
        (tmp_path / "session.json").write_text(json.dumps(origin), "utf8")
        origin = None
    AxisFit(None, np.zeros(2), np.zeros((2, 3)), np.zeros((3, 3)), 0, 0).save_observations(
        out, origin=origin
    )
    with pytest.raises(ValueError, match="不能混用|不匹配"):
        w.execute("npz", dict(path=str(out)), Cancel(), lambda *_: None, lambda *_: None)
    assert not (w.store.folder / "active.json").exists()

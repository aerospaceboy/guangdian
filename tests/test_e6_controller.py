"""Keep a failed final confirmation from becoming a completed E6 scan."""

from pathlib import Path
from types import SimpleNamespace
import json
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware/bluepill"
sys.path[:0] = [str(ROOT / "src"), str(FW)]

from opto3d.scanning import capture
from opto3d.scanning.manifest import Scan
from opto3d.scanning.devices import Controller, Cancel
from opto3d.scanning.diagnostics import JobRecord, scan_record
from opto3d.scanning.workbench import Workbench
from opto3d.station.training import VirtualBoard
from opto3d.reconstruction.fusion import Profile
from verify_image import verify, CURRENT, ARCHIVE_E5, DESCRIPTOR, parse_hex

BOOT = "E6 BR 00000 00000 00000 0000 000 0000 0"
COMPLETE = "E6 SO 12098 11078 14400 0720 017 0048 0"


def test_e6_flash_identity_and_archive():
    assert verify(ARCHIVE_E5)["revision"] == "E5"
    info = verify(CURRENT)
    assert info["revision"] == "E6" and info["usb_serial_index"] == 0
    assert info["image_bytes"] < 65536
    binary, _ = parse_hex(CURRENT.read_bytes())
    prev, _ = parse_hex(ARCHIVE_E5.read_bytes())
    assert binary[binary.index(DESCRIPTOR) :][:18] == prev[prev.index(DESCRIPTOR) :][:18]
    assert all(x not in binary for x in (b"MOCK_TRIP", b"IO_STATE", b"PULSES"))
    assert b"DIAG?\0" in binary and b"E5 READY\0" in binary


@pytest.mark.parametrize(
    "line",
    [
        "",
        None,
        "ORDER",
        BOOT + " ",
        BOOT.replace("BR", "SR"),
        BOOT.replace("BR", "B?"),
        COMPLETE[:-1],
        COMPLETE[:-1] + "2",
        COMPLETE.replace(" 11078", " 13010"),
        COMPLETE.replace(" 14400", " 14390"),
        COMPLETE.replace("0720", "0721"),
        COMPLETE.replace("017", "180"),
        COMPLETE.replace("0048", "0000"),
        COMPLETE.replace("12098", "１２９９９"),
        COMPLETE.replace("SO", "PO"),
        COMPLETE.replace("SO", "+O"),
        COMPLETE.replace("SO", "-O"),
        "E6 +O 12098 11078 00000 0000 000 0050 0",
        "E6 PO 12098 11078 00000 0000 000 0000 0",
    ],
)
def test_malformed_record_rejected(line):
    with pytest.raises(ValueError):
        JobRecord.parse(line)


def test_confirmation_is_step_specific_and_never_an_encoder():
    q = scan_record(dict(controller_record=COMPLETE), 720)
    assert q.pulses == 14400 and q.steps == 720
    assert "11.078" in q.describe()
    for line, count in (
        (COMPLETE, 360),
        (COMPLETE[:-1] + "1", 720),
        (COMPLETE.replace("SO", "SM"), 720),
        (BOOT, 720),
    ):
        with pytest.raises(ValueError):
            scan_record(dict(controller_record=line), count)


def test_legacy_e5_and_bare_e2_are_still_usable():
    class Legacy(VirtualBoard):
        def write(self, data):
            n = super().write(data)
            if data == b"LSTAT?\n":
                self.reply = bytearray(b"E5 READY\n")
            return n

    b = Legacy()
    ctl = Controller(b, Cancel())
    ctl.identify()
    assert ctl.check_revision() == "E5"
    assert b.log[-2:] == ["LSTAT?", "DIAG?"]
    ctl.jog(-1)
    assert b.position == -4 and b.log[-1] == "JOG -4"
    board = VirtualBoard(millivolts=0)
    bare = Controller(board, Cancel())
    bare.verify_link(1)
    assert bare.diagnostics() is None and board.position == 0


def test_desktop_diagnostics_never_requests_actuation_or_supply(tmp_path):
    w = Workbench(tmp_path, offline=True)
    b = w.bench.virtual
    noop = lambda *a: None
    for op in ("diagnostics", "jog", "diagnostics"):
        b.log.clear()
        result = w.execute(op, {"jog_deg": -1}, Cancel(), noop, noop)
        if op == "diagnostics":
            assert len(b.log) == 3 and b.log[0] == "BOARD?" and b.log[-1] == "DIAG?"
            assert b.log[1].startswith("ECHO ") and result.values["synthetic"]
    assert b.position == -4 and "反向点动" in result.text and "40 脉冲" in result.text


@pytest.mark.parametrize("bad", [None, "order", "short", "angle", "fault", "latch"])
def test_session_requires_matching_final_record(tmp_path, monkeypatch, bad):
    class Board(VirtualBoard):
        def write(self, data):
            size = super().write(data)
            if self.position == 1440 and data == b"DIAG?\n" and bad:
                r = self.record
                answer = {
                    "order": "ORDER",
                    "short": r[:-2],
                    "angle": COMPLETE,
                    "fault": r.replace(" SO ", " ST "),
                    "latch": r[:-1] + "1",
                }[bad]
                self.reply = bytearray((answer + "\n").encode())
            return size

    class Camera:
        serial = "SIM-E2"
        synthetic = True
        n = 0

        def frame(self):
            self.n += 1
            return SimpleNamespace(
                frame_num=self.n,
                image_bgr=np.zeros((8, 8, 3), np.uint8),
                exposure_time_us=2000.0,
                gain_db=0.0,
            )

    class Store:
        def check_serial(self, *_):
            pass

        def snapshot(self, folder, **kw):
            return SimpleNamespace(axis=None)

    def points(a, *_):
        return tuple(
            Profile(a, k, np.ones((8, 3)), signal_counts=(8, 0)) for k in ("laser_a", "laser_b")
        )

    monkeypatch.setattr(capture, "reconstruct", points)
    monkeypatch.setattr(capture, "fingerprint", lambda *_: "fixture")
    b = Board(diagnostics=True)
    c = Controller(b, Cancel())
    c.identify()
    assert c.check_revision() == "E6"
    folder = tmp_path / "run"

    def run():
        return capture.record(Camera(), c, folder, step=1.0, fmt="npz", calibration=Store())

    if bad:
        with pytest.raises(IOError):
            run()
        assert b.log[-2:] == ["DIAG?", "!"] and b.log.count("!") == 1
        assert not (folder / "scan.csv").exists() and (folder / "incomplete.csv").exists()
        assert json.loads((folder / "session.json").read_text("utf8"))["status"] == "failed"
    else:
        f = run()
        assert b.log[-1] == "DIAG?" and c.last_job.steps == 360
        s = Scan.read(f.path)
        assert s.meta["controller_record"] == c.last_job.raw
        s.meta["controller_record"] = COMPLETE
        (folder / "session.json").write_text(json.dumps(s.meta), encoding="utf8")
        with pytest.raises(ValueError, match="记录与指令"):
            Scan.read(f.path)
    assert b.log.count("STEP") == 360 and b.position == 1440

"""All capture tests use fake devices, including a host build of the actual firmware FSM."""

import ctypes
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.scanning import capture
from opto3d.scanning.devices import Cancel, Controller, Stopped
from opto3d.scanning.manifest import Scan
from opto3d.utils.image_io import load_image


class FakeCamera:
    serial = "virtual"
    synthetic = True

    def __init__(self):
        self.count = 0

    def frame(self):
        self.count += 1
        return SimpleNamespace(
            frame_num=self.count,
            exposure_time_us=2000.0,
            gain_db=0.0,
            image_bgr=np.full((11, 14, 3), self.count % 256, np.uint8),
        )


class FakePort:
    def __init__(self, version="E1", fail=None):
        self.version = version
        self.fail = fail or {}
        self.log = []
        self.rx = bytearray()
        self.left = 0

    def response(self, cmd):
        if cmd == "ID?":
            return "OP3D-D"
        if cmd == "STAT?":
            return "E1 11999" if self.version == "E1" else "ORDER"
        if cmd.startswith("START "):
            self.left = 1440 // int(cmd[-1])
        if cmd == "STEP":
            self.left -= 1
            return "DONE" if not self.left else "OK"
        return "OK"

    def write(self, data):
        cmd = data.decode().strip()
        self.log.append(cmd)
        reply = self.response(cmd)
        if cmd == "!":
            self.rx.clear()
            return len(data)
        if cmd in self.fail:
            reply = self.fail[cmd]
        if reply is not None:
            self.rx.extend((reply + "\r\n").encode())
        return len(data)

    def read(self, n):
        v = self.rx[:n]
        del self.rx[:n]
        return bytes(v)


def control(monkeypatch, port):
    cancel = Cancel()
    monkeypatch.setattr(cancel.event, "wait", lambda *_: cancel.event.is_set())
    ctl = Controller(port, cancel)
    ctl.identify()
    return ctl


@pytest.mark.parametrize("version", ["D", "E1"])
def test_stationary_and_precheck(tmp_path, monkeypatch, version):
    port = FakePort(version)
    dev = control(monkeypatch, port)
    assert port.log == ["ID?", "STAT?"]
    assert dev.version == version
    triplet = capture.photograph(FakeCamera(), dev, tmp_path / "静止")
    assert triplet.frame_numbers == (1, 2, 3)
    assert "STEP" not in port.log
    assert port.log[2:] == (
        ["START 4", "A", "OFF", "B", "OFF", "!"]
        if version == "D"
        else ["POSE", "A", "OFF", "B", "OFF"]
    )
    assert np.array_equal(triplet.left, load_image(tmp_path / "静止/a.bmp"))


@pytest.mark.parametrize(
    "reason",
    ["dark", "left", "off", "stop", "lost", "order", "early", "disk", "final", "timeout", "short"],
)
def test_abort_preserves_incomplete(tmp_path, monkeypatch, reason):
    class Camera(FakeCamera):
        def frame(self):
            f = super().frame()
            if self.count == 1 and reason == "dark":
                raise TimeoutError("dark")
            if self.count == 2 and reason == "left":
                raise TimeoutError("left")
            if self.count == 2 and reason == "stop":
                ctl.cancel.request()
            return f

    class Port(FakePort):
        def write(self, msg):
            if msg == b"A\n" and reason == "lost":
                raise OSError
            if msg == b"A\n" and reason == "short":
                return 1
            return super().write(msg)

    fail = {
        "off": {"OFF": "VOLT"},
        "order": {"B": "ORDER"},
        "early": {"STEP": "DONE"},
        "timeout": {"A": None},
        "final": {"STEP": "OK"},
    }
    port = Port(fail=fail.get(reason))
    ctl = control(monkeypatch, port)
    path = tmp_path / "失败"
    if reason == "disk":

        def bad(*args):
            raise OSError("disk")

        monkeypatch.setattr(capture, "_save", bad)
    with pytest.raises((Stopped, RuntimeError, OSError, ValueError)):
        capture.record(Camera(), ctl, path, step=1)
    assert not (path / "scan.csv").exists()
    assert (path / "incomplete.csv").exists()
    assert json.loads((path / "session.json").read_text("utf8"))["status"] in {"failed", "stopped"}
    assert port.log[-1] == "!" and port.log.count("!") == 1
    assert port.log.count("STEP") == {"early": 1, "final": 360}.get(reason, 0)


def test_disabled_device_never_sends_start(monkeypatch, tmp_path):
    port = FakePort(fail={"ID?": "WRONG"})
    with pytest.raises(IOError):
        control(monkeypatch, port)
    assert port.log == ["ID?"]
    port = FakePort()
    ctl = control(monkeypatch, port)
    monkeypatch.setattr(shutil, "disk_usage", lambda *_: SimpleNamespace(free=0))
    with pytest.raises(OSError, match="GB"):
        capture.record(FakeCamera(), ctl, tmp_path / "empty", step=1)
    assert port.log == ["ID?", "STAT?"]


@pytest.fixture
def fsm(tmp_path):
    if not shutil.which("gcc"):
        pytest.skip("Optional firmware integration test requires host GCC")
    (tmp_path / "sequence.h").write_bytes((ROOT / "firmware/bluepill/sequence.h").read_bytes())
    (tmp_path / "adapter.c").write_text(
        """
#include "sequence.h"
static Cycle s;
static int pulses;
int total(void) {return pulses;}
const char *respond(const char *cmd){
 static char status[9];
 Action a=advance(&s,cmd,12000);
 switch(a){
 case STATUS:status_text(status,12000);return status;
 case IDENT:return "OP3D-D";
 case STEP:case LAST:pulses+=s.pulses;return a==LAST?"DONE":"OK";
 case REJECT:return "ORDER";
 default:return "OK";
 }
}
""",
        encoding="ascii",
    )
    subprocess.run(
        ["gcc", "-std=c11", "-shared", "-Wall", "-Werror", "-o", "ctest.dll", "adapter.c"],
        cwd=tmp_path,
        check=True,
    )
    lib = ctypes.CDLL(str(tmp_path / "ctest.dll"))
    lib.respond.restype = ctypes.c_char_p
    lib.respond.argtypes = [ctypes.c_char_p]
    return lib


def test_live_state_machine_without_devices(tmp_path, monkeypatch, fsm):
    class Port(FakePort):
        def response(self, cmd):
            return fsm.respond(cmd.encode("ascii")).decode()

    port = Port()
    ctl = control(monkeypatch, port)
    cam = FakeCamera()
    ctl.stationary(cam)
    assert fsm.total() == 0
    out = capture.record(cam, ctl, tmp_path / "中文", step=1, fmt="bmp")
    assert fsm.total() == 14400 and port.log.count("STEP") == 360
    scan = Scan.read(out.path)
    assert scan.meta["synthetic"] and scan.step == 1 and len(scan.pairs) == 360
    assert (
        scan.pairs[-1].angle == 359
        and scan.pairs[0].left.background == scan.pairs[0].right.background
    )
    assert len(list(out.path.parent.glob("*.bmp"))) == 1080
    assert not (out.path.parent / "incomplete.csv").exists()
    for _ in range(2):
        ctl.stationary(cam)
        assert fsm.total() == 14400


@pytest.mark.parametrize("reply", ["READY", "NO_REPLY", "DISABLED", "BUSY", "FAULT", "UNKNOWN"])
def test_probe_is_read_only(monkeypatch, reply):
    port = FakePort(fail={"MOTOR?": reply})
    dev = control(monkeypatch, port)
    if reply == "READY":
        assert "到位" in dev.probe_drive()
    else:
        with pytest.raises(IOError):
            dev.probe_drive()
    assert port.log == ["ID?", "STAT?", "MOTOR?"]


def test_trigger_setup_and_frame_guard():
    from opto3d.camera import HikCamera, MvsSdkError

    c = HikCamera.__new__(HikCamera)
    events = []
    calls = lambda *args: events.append(args) or 0
    c._is_open = True
    c._is_grabbing = False
    c._triggered = False
    c._cam = SimpleNamespace(
        MV_CC_SetEnumValueByString=calls,
        MV_CC_SetCommandValue=calls,
        MV_CC_StartGrabbing=calls,
        MV_CC_ClearImageBuffer=calls,
        MV_CC_StopGrabbing=calls,
    )
    c.get_gain = lambda: SimpleNamespace(current=0)
    c.get_exposure_time = lambda: SimpleNamespace(current=2000.0)
    numbers = iter([65535, 1, 2, 2, 4])
    c.grab_frame = lambda n: SimpleNamespace(frame_num=next(numbers))
    with pytest.raises(MvsSdkError):
        c.trigger_frame()
    c.start_software_trigger()
    assert ("TriggerSource", "Software") in events
    assert [c.trigger_frame().frame_num for _ in range(3)] == [65535, 1, 2]
    with pytest.raises(MvsSdkError, match="帧序异常"):
        c.trigger_frame()
    with pytest.raises(MvsSdkError, match="帧序异常"):
        c.trigger_frame()
    c.stop_grabbing()
    assert not c._triggered

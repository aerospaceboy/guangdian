"""Test USB and motion with both the real embedded C dispatcher and a software-only port."""

from pathlib import Path
import shutil, subprocess, sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from opto3d.scanning.devices import Cancel, Controller, Stopped, JOG_STEPS
from opto3d.scanning.workbench import Workbench
from opto3d.station.training import VirtualBoard
from verify_station_loop import Stdio


def build(tmp_path, filename):
    if not shutil.which("gcc"):
        pytest.skip("Native firmware tests require GCC")
    for file in ("mock_io.h", "controller.h", "sequence.h", filename + ".c"):
        shutil.copyfile(ROOT / "firmware/bluepill" / file, tmp_path / file)
    subprocess.run(
        [
            "gcc",
            "-std=c11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            filename + ".c",
            "-o",
            filename + ".exe",
        ],
        cwd=tmp_path,
        check=True,
    )
    return tmp_path / (filename + ".exe")


def test_runtime_fault_injection(tmp_path):
    binary = build(tmp_path, "test_runtime")
    text = subprocess.check_output([str(binary)], cwd=tmp_path, text=True, timeout=25)
    assert "100800 steps OK" in text and "timeout" in text


def test_python_to_actual_dispatch(tmp_path):
    binary = build(tmp_path, "test_protocol")
    with subprocess.Popen(
        [str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=tmp_path
    ) as p:
        try:
            transport = Stdio(p)
            dev = Controller(transport, Cancel())
            assert dev.verify_link()["echoes"] == 5

            def read_io():
                transport.write(b"IO_STATE\n")
                return list(map(int, p.stdout.readline().split()))

            assert read_io() == [0, 0, 0, 0]
            assert dev.identify() == "E1"
            assert "到位" in dev.probe_drive()
            for s in JOG_STEPS:
                dev.jog(s)
                assert transport.total() == int(40 * s)
                dev.jog(-s)
                assert transport.total() == 0
            assert read_io() == [0, 0, 10, 0]
            with dev.turn(0.5):
                for i in range(720):
                    for cmd in ("A", "OFF", "B", "OFF"):
                        dev._ask(cmd)
                    dev.advance(last=i == 719)
            assert transport.total() == 14400
            assert read_io() == [0, 1440, 730, 0]
            dev._ask("POSE")
            dev._ask("A")
            assert read_io()[0] == 1
            dev._abort()
            assert read_io() == [0, 1441, 730, 0]
        finally:
            p.stdin.close()
            p.wait(timeout=5)


@pytest.mark.parametrize("voltage", [0, 5500, 10799, 13001, 18000])
def test_bare_link_never_needs_power_measurement(voltage):
    v = VirtualBoard(millivolts=voltage)
    ctl = Controller(v, Cancel())
    assert ctl.verify_link()["firmware"] == "E2"
    assert v.log[0] == "BOARD?" and all(q.startswith("ECHO ") for q in v.log[1:])
    assert not any(m in v.log for m in ("A", "B", "STEP", "POSE", "MOTOR?", "ID?", "STAT?"))
    with pytest.raises(OSError):
        ctl.identify()
    with pytest.raises(RuntimeError):
        ctl.jog(0.25)
    assert v.position == 0


@pytest.mark.parametrize(
    "step", [0, 0.251, 3, 16, 360, -360, float("nan"), float("inf"), False, True]
)
def test_single_bounded_jog_without_retries(step):
    dev = VirtualBoard()
    ctrl = Controller(dev, Cancel())
    ctrl.identify()
    with pytest.raises(RuntimeError):
        ctrl.jog(1)
    ctrl.verify_link()
    with pytest.raises(ValueError):
        ctrl.jog(step)
    assert not any(s.startswith("JOG") for s in dev.log)


def test_mismatched_echo_and_old_board_never_move():
    class Faulty(VirtualBoard):
        def write(self, b):
            n = super().write(b)
            if b.startswith(b"ECHO "):
                self.reply = bytearray(b"WRONG\n")
            return n

    dev = Faulty()
    ctl = Controller(dev, Cancel())
    with pytest.raises(IOError):
        ctl.verify_link()
    assert not ctl.link_checked and not dev.position


def test_jog_failure_sends_one_abort_only():
    class Lost(VirtualBoard):
        def write(self, b):
            n = super().write(b)
            if b.startswith(b"JOG "):
                raise OSError("lost response")
            return n

    v = Lost()
    ctl = Controller(v, Cancel())
    ctl.verify_link()
    ctl.identify()
    with pytest.raises(IOError):
        ctl.jog(-15)
    assert v.log[-2:] == ["JOG -60", "!"] and v.position == -60
    with pytest.raises(Stopped):
        ctl.jog(15)
    assert v.position == -60


def test_blocked_by_operator_and_offline_guards(tmp_path, monkeypatch):
    def fail(*_):
        raise AssertionError("No physical device access")

    monkeypatch.setattr("opto3d.station.bench.controller_link", fail)
    noop = lambda *_: None
    w = Workbench(tmp_path)
    with pytest.raises(RuntimeError, match="急停"):
        w.execute("jog", {"jog_deg": 1, "protected": False}, Cancel(), noop, noop)
    virtual = Workbench(tmp_path, virtual=True)
    with pytest.raises(ValueError, match="虚拟整机"):
        virtual._connection("COM9", Cancel())
    offline = Workbench(tmp_path, offline=True)
    assert offline.execute("board", {}, Cancel(), noop, noop).values["synthetic"]
    assert offline.execute("jog", {"jog_deg": 0.5}, Cancel(), noop, noop).values["pulses"] == 20
    with pytest.raises(RuntimeError):
        offline.execute("measure", {"protected": True}, Cancel(), noop, noop)

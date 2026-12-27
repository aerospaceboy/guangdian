"""F-board fault feedback through the actual dispatcher. No serial port."""

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware/bluepill"
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(FW)]

from opto3d.scanning.devices import Cancel, Controller
from opto3d.station.training import VirtualBoard
from verify_image import ARCHIVE_E5, DESCRIPTOR, parse_hex, verify
from verify_station_loop import Stdio


def test_e5_image_and_old_usb_compatibility():
    r = verify(ARCHIVE_E5)
    assert r["revision"] == "E5" and r["usb_serial_index"] == 0
    image, _ = parse_hex(ARCHIVE_E5.read_bytes())
    old, _ = parse_hex((FW / "Opto3D_E2_USB_NoSerial.hex").read_bytes())
    assert len(image) < 65536
    assert image[image.index(DESCRIPTOR) :][:18] == old[old.index(DESCRIPTOR) :][:18]
    assert b"MOCK_TRIP" not in image
    assert b"LASER\0" in image and b"LSTAT?\0" in image


def test_idle_e2_compatibility_and_no_extra_motor_command():
    board = VirtualBoard()
    dev = Controller(board, Cancel())
    dev.identify()
    assert dev.check_revision() == "E2"
    assert board.log[-1] == "LSTAT?" and not board.position
    assert not {"POSE", "START 1", "MOTOR?", "A", "B"}.intersection(board.log)


@pytest.mark.parametrize("malformed", [b"BUSY\n", b"E5 READ\n", b"LASER\n"])
def test_health_check_failure_invalidates_link(malformed):
    class Unreliable(VirtualBoard):
        def write(self, data):
            count = super().write(data)
            if data == b"LSTAT?\n":
                self.reply = bytearray(malformed)
            return count

    board = Unreliable()
    ctl = Controller(board, Cancel())
    ctl.identify()
    with pytest.raises(IOError):
        ctl.check_revision()
    assert not ctl.link_checked and ctl.version is None and ctl.mv is None
    with pytest.raises(RuntimeError):
        ctl.jog(0.5)
    assert board.log.count("LSTAT?") == 1 and not board.position


def test_mock_flag_on_live_scan_is_sticky_after_reopening(tmp_path):
    if not shutil.which("gcc"):
        pytest.skip("Requires the host C compiler")
    for name in ("test_protocol.c", "sequence.h", "controller.h", "mock_io.h"):
        shutil.copyfile(FW / name, tmp_path / name)
    exe = tmp_path / "board.exe"
    subprocess.run(
        [
            "gcc",
            "-std=c11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "test_protocol.c",
            "-o",
            exe.name,
        ],
        cwd=tmp_path,
        check=True,
    )
    with subprocess.Popen(
        [str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=tmp_path
    ) as p:
        try:
            port = Stdio(p)
            ctl = Controller(port, Cancel())
            ctl.identify()
            assert ctl.check_revision() == "E6"
            with pytest.raises(IOError, match="激光供电故障已锁定"):
                with ctl.turn(0.5):
                    ctl._ask("A")
                    ctl._ask("MOCK_TRIP", "INJECTED")
                    ctl._ask("OFF")
            assert port.total() == 0 and port.log.count("!") == 1
            assert "STEP" not in port.log and not ctl.link_checked
            other = Controller(port, Cancel())
            assert other.verify_link(1)["protocol"] == "E2"
            with pytest.raises(IOError, match="激光供电故障"):
                other.identify()
            assert other._ask("IO_STATE", None) == "0 1 0 1"
        finally:
            p.stdin.close()
            p.wait(timeout=5)

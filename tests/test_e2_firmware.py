"""Exercise the actual binary package and intentional Intel HEX faults."""

from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "firmware/bluepill"))
from verify_image import DEFAULT, BASE, DESCRIPTOR, verify, verify_bytes, parse_hex


def edit(lines, index, a, b):
    data = bytearray.fromhex(lines[index][1:])
    data[4:-1] = data[4:-1].replace(a, b, 1)
    data[-1] = -sum(data[:-1]) & 255
    lines[index] = ":" + data.hex()


def test_f103c8_image():
    r = verify()
    assert r["image_bytes"] + r["free_flash_bytes"] == 65536
    assert r["usb_vid_pid"] == "0483:5740" and r["stack"] == "0x20005000"
    b, entry = parse_hex(DEFAULT.read_bytes())
    assert len(b) == r["image_bytes"] and BASE < entry < BASE + len(b)
    assert not r["hardware_io"]


def test_e2_blank_uid_firmware_only_omits_usb_serial():
    alternative = DEFAULT.with_name("Opto3D_E2_USB_NoSerial.hex")
    original, entry = parse_hex(DEFAULT.read_bytes())
    compatible, compatible_entry = parse_hex(alternative.read_bytes())
    start = original.index(DESCRIPTOR)
    assert original[start + 14 : start + 18] == b"\x01\x02\x03\x01"
    serial = start + 16
    assert compatible == original[:serial] + b"\x00" + original[serial + 1 :]
    assert compatible_entry == entry
    assert verify(alternative)["usb_vid_pid"] == "0483:5740"


@pytest.mark.parametrize(
    "issue",
    [
        "checksum",
        "post",
        "address",
        "overlap",
        "entry",
        "missing",
        "eof",
        "stack",
        "isr",
        "usb",
        "command",
        "type",
        "trailing",
        "old",
        "format",
    ],
)
def test_faults(issue):
    rows = DEFAULT.read_text("ascii").splitlines()
    if issue == "old":
        with pytest.raises(ValueError):
            verify(DEFAULT.with_name("Opto3D_E1.hex"))
        return
    if issue == "checksum":
        rows[1] = rows[1][:-2] + ("88" if rows[1][-2:] != "88" else "89")
    elif issue == "post":
        rows.append(rows[0])
    elif issue == "address":
        edit(rows, 0, b"\x08\x00", b"\x08\x01")
    elif issue == "overlap":
        rows.insert(4, rows[2])
    elif issue == "entry":
        rows.pop(-2)
    elif issue == "missing":
        rows.pop(18)
    elif issue == "eof":
        rows.pop()
    elif issue == "stack":
        edit(rows, 1, b"\x00\x50", b"\x00\x20")
    elif issue == "isr":
        row = bytes.fromhex(rows[1][1:])
        edit(rows, 1, row[8:12], row[8:12].replace(row[8:9], b"\x00", 1))
    elif issue in ("usb", "command"):
        old = b"\x83\x04" if issue == "usb" else b"BOA"
        i = next(i for i, v in enumerate(rows) if old in bytes.fromhex(v[1:])[4:-1])
        edit(rows, i, old, b"\x00" * len(old))
    elif issue == "type":
        rows.insert(-1, ":000006FA")
    elif issue == "trailing":
        rows[2] += "0"
    else:
        rows[0] = "invalid file"
    with pytest.raises(ValueError):
        verify_bytes(("\n".join(rows) + "\n").encode("ascii"))

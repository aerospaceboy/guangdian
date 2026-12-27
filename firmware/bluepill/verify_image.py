"""Check E2/E5 archives and the E6 USB compatibility image without opening a probe."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

BASE = 0x08000000
LIMIT = BASE + 64 * 1024
DEFAULT = Path(__file__).with_name("Opto3D_E2.hex")
ARCHIVE_E5 = Path(__file__).with_name("Opto3D_E5_USB_NoSerial.hex")
CURRENT = Path(__file__).with_name("Opto3D_E6_USB_NoSerial.hex")
DESCRIPTOR = bytes.fromhex("1201 0002 0202 0040 8304 4057")
COMMANDS = (
    b"OP3D-E2",
    b"BOARD?",
    b"ECHO ",
    b"STAT?",
    b"MOTOR?",
    b"JOG ",
    b"POSE",
    b"START 1",
    b"START 2",
    b"START 4",
    b"STEP",
    b"OFF",
)


def parse_hex(source: bytes):
    """Require the unambiguous linear address format emitted by our ARM objcopy."""
    memory = {}
    high = start = None
    ended = False
    lines = source.decode("ascii").splitlines()
    for n, line in enumerate(lines, 1):
        if ended or not re.fullmatch(r":[a-fA-F0-9]{10,520}", line) or len(line) % 2 == 0:
            raise ValueError(f"Malformed input or records after EOF, line {n}")
        row = bytes.fromhex(line[1:])
        if len(row) != row[0] + 5 or sum(row) & 255:
            raise ValueError(f"Invalid count or checksum, line {n}")
        offset = int.from_bytes(row[1:3], "big")
        kind = row[3]
        block = row[4:-1]
        if kind == 0:
            if high is None or not block or offset + len(block) > 65536:
                raise ValueError(f"Invalid address, line {n}")
            for i, b in enumerate(block, high + offset):
                if not BASE <= i < LIMIT or i in memory:
                    raise ValueError(f"Address out of Flash or overlap, line {n}")
                memory[i] = b
        elif kind == 4 and offset == 0 and len(block) == 2:
            high = int.from_bytes(block, "big") << 16
        elif kind == 5 and offset == 0 and len(block) == 4 and start is None:
            start = int.from_bytes(block, "big")
        elif kind == 1 and offset == 0 and not block:
            ended = True
        else:
            raise ValueError(f"Unexpected HEX record, line {n}")
    if (
        not ended
        or start is None
        or not memory
        or min(memory) != BASE
        or max(memory) + 1 != BASE + len(memory)
    ):
        raise ValueError("Incomplete or non-contiguous image")
    return bytes(memory[p] for p in range(BASE, BASE + len(memory))), start


def verify_bytes(source):
    binary, entry = parse_hex(source)
    if len(binary) < 59 * 4:
        raise ValueError("Vector table incomplete")
    vector = struct.unpack_from("<59I", binary)
    if vector[0] != 0x20005000 or entry != vector[1]:
        raise ValueError("Incorrect initial stack pointer or reset address")
    for idx, addr in enumerate(vector[1:], 1):
        if not addr and idx in {7, 8, 9, 10, 13}:
            continue
        if not (addr & 1 and BASE + 59 * 4 <= (addr & ~1) < BASE + len(binary)):
            raise ValueError(f"Invalid vector {idx}")
    if len({vector[k] for k in (1, 2, 3, 15, 36)}) != 5:
        raise ValueError("Expected distinct reset, fault, time and USB handlers")
    if binary.count(DESCRIPTOR) != 1 or any(s + b"\0" not in binary for s in COMMANDS):
        raise ValueError("Missing USB identity or E2-compatible commands")
    serial = binary[binary.index(DESCRIPTOR) + 16]
    ids = [v for v in ("E2", "E5", "E6") if f"Opto3D {v} Scan\0".encode() in binary]
    if len(ids) != 1:
        raise ValueError("Expected a single supported product string")
    revision = ids[0]
    if revision in ("E5", "E6") and (
        serial or any(code + b"\0" not in binary for code in (b"LSTAT?", b"E5 READY", b"LASER"))
    ):
        raise ValueError("Invalid serial descriptor or fault protocol")
    if revision == "E6" and (
        b"DIAG?\0" not in binary or b"E6 BR 00000 00000 00000 0000 000 0000 0\0" not in binary
    ):
        raise ValueError("Missing E6 diagnostics protocol")
    return dict(
        revision=revision,
        usb_serial_index=serial,
        flash_address=f"0x{BASE:08X}",
        image_bytes=len(binary),
        free_flash_bytes=LIMIT - BASE - len(binary),
        stack=f"0x{vector[0]:08X}",
        entry=f"0x{entry:08X}",
        usb_handler=f"0x{vector[36]:08X}",
        usb_vid_pid="0483:5740",
        hex_sha256=hashlib.sha256(source).hexdigest(),
        binary_sha256=hashlib.sha256(binary).hexdigest(),
        hardware_io=False,
    )


def verify(path=DEFAULT):
    return verify_bytes(Path(path).read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("image", nargs="?", type=Path, default=CURRENT)
    print(json.dumps(verify(cli.parse_args().image), indent=2))

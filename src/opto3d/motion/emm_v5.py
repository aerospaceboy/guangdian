"""Emm V5.0 Rev1.3, UART Receive acknowledgements, fixed 0x6B check byte.

Positive turntable angles are right-handed about the calibrated axis.
Configure the driver for 16 microsteps and external switch homing before use.
"""

from dataclasses import dataclass
from contextlib import suppress
import math
import struct
import time


@dataclass(frozen=True)
class Transmission:
    steps: int = 200
    microsteps: int = 16
    ratio: float = 72 / 16

    def __post_init__(self):
        if min(self.steps, self.microsteps, self.ratio) <= 0 or not math.isfinite(
            self.ratio
        ):
            raise ValueError("Invalid transmission")

    def pulses(self, degrees):
        value = degrees * self.steps * self.microsteps * self.ratio / 360
        if (
            not math.isfinite(value)
            or abs(value) > 0xFFFFFFFF
            or not math.isclose(value, round(value), rel_tol=0, abs_tol=1e-7)
        ):
            raise ValueError("Angle is outside the representable pulse grid")
        return round(value)


class EmmV5:
    """One outstanding command per port. No motor action on construction."""

    def __init__(
        self,
        port,
        *,
        address=1,
        transmission=Transmission(),
        poll_s=0.01,
        positive_ccw=True,
    ):
        if not 1 <= address <= 255 or not 0 < poll_s < 1:
            raise ValueError("Invalid serial address or polling interval")
        self.port = port
        self.address = address
        self.transmission = transmission
        self.poll_s = poll_s
        self.positive_ccw = positive_ccw

    @classmethod
    def connect(cls, device, baudrate=115200, **kwargs):
        import serial

        return cls(
            serial.Serial(device, baudrate, timeout=0.05, write_timeout=0.2), **kwargs
        )

    def close(self):
        self.port.close()

    def _send(self, opcode, payload=b""):
        frame = bytes([self.address, opcode]) + payload + b"\x6b"
        if self.port.write(frame) != len(frame):
            raise IOError("Incomplete motor frame")

    def _exchange(self, opcode, payload, deadline):
        if time.monotonic() >= deadline:
            raise TimeoutError("Emm transaction expired")
        self._send(opcode, payload)
        reply = bytearray()
        while len(reply) < 4:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"Emm {opcode:#x} reply timed out")
            self.port.timeout = min(0.05, left)
            reply.extend(self.port.read(4 - len(reply)))
        if reply[:2] != bytes((self.address, opcode)) or reply[-1] != 0x6B:
            raise IOError(f"Unexpected Emm reply {reply.hex()}")
        return reply[2]

    def stop(self):
        self._send(0xFE, b"\x98\x00")

    def _execute(self, opcode, payload, timeout):
        if not 0 < timeout < math.inf:
            raise ValueError("Invalid motion timeout")
        deadline = time.monotonic() + timeout
        home = opcode == 0x9A
        self.port.reset_input_buffer()
        try:
            ack = self._exchange(opcode, payload, deadline)
            if ack != 2:
                raise IOError(f"Motor command rejected: {ack:#x}")
            ready = 0
            while True:
                time.sleep(min(self.poll_s, max(0, deadline - time.monotonic())))
                state = self._exchange(0x3B if home else 0x3A, b"", deadline)
                if home:
                    if state & 8 or state & 3 != 3:
                        raise IOError(
                            f"Homing failed or encoder unavailable: {state:#x}"
                        )
                    arrived = not (state & 4)
                else:
                    if state & 12 or not state & 1:
                        raise IOError(f"Motor stalled or disabled: {state:#x}")
                    arrived = bool(state & 2)
                ready = ready + 1 if arrived else 0
                if ready >= 2:
                    return
        except BaseException:
            if home:
                with suppress(IOError):
                    self._send(0x9C, b"\x48")
            with suppress(IOError):
                self.stop()
            raise

    def move(self, degrees, *, rpm=60, accel=120, absolute=False, timeout=5.0):
        if not 1 <= rpm <= 5000 or not 0 <= accel <= 255:
            raise ValueError("Invalid speed or acceleration")
        n = self.transmission.pulses(degrees)
        if n == 0 and not absolute:
            return
        direction = int((n >= 0) == self.positive_ccw)
        data = struct.pack(">BHBI??", direction, rpm, accel, abs(n), absolute, False)
        self._execute(0xFD, data, timeout)

    def home(self, mode=3, *, timeout=30.0):
        if mode not in (0, 1, 3):
            raise ValueError("Select single-turn 0/1 or external switch 3")
        self._execute(0x9A, bytes([mode, 0]), timeout)


class MockTurntable:
    def __init__(self, transmission=Transmission()):
        self.transmission = transmission
        self.angle_deg = 0.0
        self.history = []

    def home(self, mode=3, *, timeout=30.0):
        self.angle_deg = 0.0
        self.history.append(("home", mode))

    def move(self, degrees, *, rpm=60, accel=120, absolute=False, timeout=5.0):
        n = self.transmission.pulses(degrees)
        self.angle_deg = degrees if absolute else self.angle_deg + degrees
        self.history.append(("move", n))

    def stop(self):
        self.history.append(("stop",))

    def close(self):
        self.stop()

"""Hardware-free E2 bench adapter, deliberately separate from serial and the SDK."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
import cv2
import numpy as np

from opto3d.scanning.devices import Controller
from opto3d.simulation import geometry
from .rotation import TAGS, corners, tag_bitmap


class VirtualBoard:
    """A command-compatible transport with observable direction, slip and voltage."""

    def __init__(self, *, millivolts=12150, sign=1, backlash=0.035, scale=1.0, diagnostics=False):
        self.mv = millivolts
        self.direction = sign
        self.backlash = backlash
        self.scale = scale
        self.rotation = 0.0
        self.last_dir = 0
        self.position = 0
        self.log = []
        self.reply = bytearray()
        self.ready = True
        self.diagnostics = diagnostics
        self.record = "E6 BR 00000 00000 00000 0000 000 0000 0"
        self.reset()

    def reset(self):
        self.phase = "idle"
        self.remaining = 0
        self.step = 0

    def _job(self, mode, result, pulses, steps, light, motion):
        # Deterministic examples for the desktop only. The firmware tests
        # independently measure these counters with the C dispatcher.
        self.record = (
            f"E6 {mode}{result} {self.mv:05d} {self.mv:05d} {pulses:05d} "
            f"{steps:04d} {light:03d} {motion:04d} 0"
        )

    def write(self, b):
        s = b.decode("ascii").strip()
        self.log.append(s)
        if s == "!":
            if self.phase != "idle":
                done = 1440 // self.step - self.remaining if self.step else 0
                self._job(
                    "S" if self.step else "P",
                    "A",
                    done * self.step * 10,
                    done,
                    8,
                    35 if done else 0,
                )
            self.reset()
            self.reply.clear()
            return len(b)
        if self.phase != "idle":
            stage = {
                ("wait_a", "A"): "lit_a",
                ("lit_a", "OFF"): "wait_b",
                ("wait_b", "B"): "lit_b",
                ("lit_b", "OFF"): "move" if self.remaining else "idle",
            }
            if not 10800 <= self.mv <= 13000:
                msg = "VOLT"
            elif (self.phase, s) in stage:
                self.phase = stage[self.phase, s]
                msg = "OK"
                if self.phase == "idle":
                    self._job("P", "O", 0, 0, 8, 0)
            elif self.phase == "move" and s == "STEP" and self.remaining:
                self.remaining -= 1
                self.position += self.step
                self.rotation += self.step * 0.25 * self.direction * self.scale
                self.phase = "wait_a" if self.remaining else "idle"
                msg = "OK" if self.remaining else "DONE"
                if not self.remaining:
                    self._job("S", "O", 14400, 1440 // self.step, 8, 45)
            else:
                msg = "ORDER"
            if msg in ("ORDER", "VOLT"):
                self.reset()
        elif s == "BOARD?":
            msg = "OP3D-E2"
        elif s.startswith("ECHO "):
            msg = s[5:]
        elif self.diagnostics and s == "LSTAT?":
            msg = "E5 READY"
        elif self.diagnostics and s == "DIAG?":
            msg = self.record
        elif s == "STAT?":
            msg = f"E1 {self.mv:05d}"
        elif not 10800 <= self.mv <= 13000:
            msg = "VOLT"
        elif s == "ID?":
            msg = "OP3D-D"
        elif s == "MOTOR?":
            msg = "READY" if self.ready else "DISABLED"
        elif s == "POSE":
            self.phase = "wait_a"
            self.step = 0
            msg = "OK"
        elif s in ("START 1", "START 2", "START 4"):
            if self.ready:
                self.step = int(s[-1])
                self.remaining = 1440 // self.step
                self.phase = "wait_a"
                msg = "OK"
            else:
                msg = "MOTOR"
        elif s.startswith("JOG ") and self.ready:
            step = int(s[4:])
            if abs(step) not in (1, 2, 4, 20, 60):
                msg = "ORDER"
            else:
                self.position += step
                direction = 1 if step > 0 else -1
                gap = (
                    self.backlash * direction
                    if self.last_dir and self.last_dir != direction
                    else 0.0
                )
                self.rotation += (step * 0.25 * self.scale - gap) * self.direction
                self.last_dir = direction
                self._job(
                    "+" if step > 0 else "-",
                    "O",
                    abs(step) * 10,
                    1,
                    0,
                    35 + int(abs(step) * 10 / 3.2),
                )
                msg = "OK"
        else:
            msg = "ORDER"
        self.reply.extend((msg + "\n").encode("ascii"))
        return len(b)

    def read(self, n):
        data = self.reply[:n]
        del self.reply[:n]
        return bytes(data)


@contextmanager
def virtual_link(board, cancel):
    yield Controller(board, cancel)


class MarkerCamera:
    """Project each tag into a virtual 1440 × 1080 camera. No ground-truth angle
    is passed to the workstation's detector or the motion statistics."""

    serial = "SIMULATED-OPTICS"
    synthetic = True

    def __init__(self, board, *, seed=20261226, noise=1.0, offset=0.0):
        self.board = board
        _, self.camera, self.rot, self.pupil, _ = geometry()
        self.frame_id = 0
        self.random = np.random.default_rng(seed)
        self.noise = noise
        self.offset = offset
        self.tags = {i: tag_bitmap(i, 240) for i in TAGS}

    def frame(self):
        self.frame_id += 1
        angle = np.deg2rad(self.board.rotation + self.offset)
        c, s = np.cos(angle), np.sin(angle)
        transform = np.array([[c, s, 0], [s, -c, 0], [0, 0, -1.0]])
        k = self.camera
        image = np.full((k.image_height, k.image_width), 235, np.uint8)
        for tag, pattern in self.tags.items():
            xyz = (corners(tag) @ transform.T - self.pupil) @ self.rot.T
            uv = cv2.projectPoints(xyz, np.zeros(3), np.zeros(3), k.camera_matrix, k.dist_coeffs)[
                0
            ].reshape(-1, 2)
            x, y, w, h = cv2.boundingRect(uv.astype(np.float32))
            x -= 6
            y -= 6
            w += 12
            h += 12
            if x < 0 or y < 0 or x + w >= image.shape[1] or y + h >= image.shape[0]:
                raise ValueError("Simulated marker exceeds field")
            dest = ((uv - [x, y] + 0.5) * 3 - 0.5).astype(np.float32)
            mat = cv2.getPerspectiveTransform(
                np.float32([[0, 0], [240, 0], [240, 240], [0, 240]]) - 0.5, dest
            )
            high = cv2.warpPerspective(pattern, mat, (3 * w, 3 * h), borderValue=240)
            low = cv2.resize(high, (w, h), interpolation=cv2.INTER_AREA)
            low = cv2.GaussianBlur(low, (5, 5), 0.74)
            if self.noise:
                low = np.clip(low + self.random.normal(0, self.noise, low.shape), 0, 255).astype(
                    np.uint8
                )
            image[y : y + h, x : x + w] = low
        return SimpleNamespace(
            image_bgr=cv2.cvtColor(image, cv2.COLOR_GRAY2BGR),
            frame_num=self.frame_id,
            exposure_time_us=2000.0,
            gain_db=0.0,
        )


class TrainingCamera:
    """Only for an explicit isolated rehearsal. Renders in the dark phase so a
    slow CPU cannot make us leave a simulated laser on during drawing.
    """

    synthetic = True
    serial = "SIM-E2"

    def __init__(self, board):
        from .scene import Simulator

        self.scene = Simulator()
        self.board = board
        self.count = 0
        self.exposure = 2000.0
        self.plan("pose", 0, "B_pockets")

    def open(self, exposure):
        self.exposure = exposure

    def adjust_exposure(self, exposure):
        if not 50 <= exposure <= 30000:
            raise ValueError("模拟曝光超出范围")
        self.exposure = exposure

    def close(self):
        self.board.reset()

    def plan(self, mode, index, case):
        self.base = self.board.rotation
        self.mode = mode
        self.case = case
        self.index = index
        if mode == "pose":
            self.z = (index % 10) * 12
            self.still = self.scene.board(self.z)
        else:
            self.still = self._blank()
        self.cache = None

    def _blank(self):
        im = self.scene.blank.copy()
        t = np.linspace(0, np.pi * 2, 160)
        xy = 95 * np.stack((np.cos(t), np.sin(t)), axis=1)
        outer = self.scene.project(np.c_[xy, np.zeros(len(xy))])
        cv2.fillConvexPoly(im, np.rint(outer).astype("int32"), (33, 33, 33))
        if self.mode == "axis":
            top = 30 * np.stack((np.cos(t), np.sin(t)), axis=1) + [11, 0]
            pts = self.scene.project(np.c_[top, np.full(len(top), 35.0)])
            cv2.fillConvexPoly(im, np.rint(pts).astype("int32"), (52, 52, 52))
        return im

    def _generate(self):
        angle = self.board.rotation - self.base
        if self.mode == "pose":
            return self.scene.triplet(0, "plane", self.z, board=True)
        if self.mode == "axis":
            return self.scene.triplet(angle, "target")
        if self.mode == "empty":
            return self.scene.triplet(0, "plane", 0.0)
        return self.scene.triplet(angle, self.case)

    def frame(self):
        if self.board.phase == "wait_a":
            self.cache = self._generate()
            image = self.cache[0]
        elif self.board.phase in ("lit_a", "lit_b"):
            if self.cache is None:
                raise RuntimeError("缺少模拟暗场")
            image = self.cache[1 if self.board.phase == "lit_a" else 2]
        else:
            image = self.still
        self.count += 1
        if self.exposure != 2000:
            image = cv2.convertScaleAbs(image, alpha=self.exposure / 2000.0)
        return SimpleNamespace(
            frame_num=self.count, image_bgr=image, exposure_time_us=self.exposure, gain_db=0.0
        )


@contextmanager
def training_connection(board, cancel):
    if not isinstance(board, VirtualBoard):
        raise RuntimeError("虚拟设备未就绪")
    ctl = Controller(board, cancel)
    ctl.identify()
    ctl.check_revision()
    try:
        yield ctl
    finally:
        board.reset()

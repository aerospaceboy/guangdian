"""Deterministic, isolated camera and CDC substitutes for the desktop demo."""

import numpy as np


class Demo:
    def __init__(self):
        self.log = []
        self.responses = bytearray()
        self.phase = "idle"
        self.steps = 0
        self.frames = 0

    def open(self):
        pass

    def close(self):
        pass

    def frame(self):
        self.frames += 1
        img = np.zeros((96, 128, 3), np.uint8)
        img[:] = [49, 44, 24]
        img[24:73, 32:96] = [105, 108, 97]
        if self.phase in ("a", "b"):
            x = (44 if self.phase == "a" else 77) + int(6 * np.cos(self.steps * 0.06))
            img[15:82, x : x + 2, :] = [48, 69, 255]
        return img

    def write(self, data):
        cmd = data.decode().strip()
        self.log.append(cmd)
        ans = "OK"
        if cmd == "!":
            self.phase = "idle"
            self.responses.clear()
            return len(data)
        if cmd == "ID?" and self.phase == "idle":
            ans = "OP3D-D"
        elif cmd in ("START 1", "START 2", "START 4") and self.phase == "idle":
            self.count = 1440 // int(cmd[-1])
            self.steps = 0
            self.phase = "ready"
        elif cmd == "A" and self.phase == "ready":
            self.phase = "a"
        elif cmd == "OFF" and self.phase == "a":
            self.phase = "wait"
        elif cmd == "B" and self.phase == "wait":
            self.phase = "b"
        elif cmd == "OFF" and self.phase == "b":
            self.phase = "move"
        elif cmd == "STEP" and self.phase == "move":
            self.steps += 1
            if self.steps == self.count:
                ans = "DONE"
                self.phase = "idle"
            else:
                self.phase = "ready"
        else:
            raise AssertionError((self.phase, cmd))
        self.responses.extend((ans + "\n").encode())
        return len(data)

    def read(self, n):
        ret = bytes(self.responses[:n])
        del self.responses[:n]
        return ret

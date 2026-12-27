"""Only virtual devices, including the hidden-window interaction check."""

import csv
import time
from threading import Event
from types import SimpleNamespace
from pathlib import Path
import numpy as np
import pytest
from capture import acquire, Stopped, Camera
from demo import Demo


def test_complete(tmp_path):
    d = Demo()
    out = acquire(d, d, Event(), 4, tmp_path / "中文目录")
    rows = list(csv.DictReader(out.open(encoding="utf-8-sig")))
    assert len(rows) == 720 and d.steps == 360 and d.frames == 1080
    assert d.log == ["ID?", "START 4"] + ["A", "OFF", "B", "OFF", "STEP"] * 360
    for k, row in enumerate(rows):
        assert float(row["angle_deg"]) == k // 2
        assert row["laser_id"] == ("laser_a", "laser_b")[k % 2]
        for key in ("on", "off"):
            assert (out.parent / row[key]).is_file()
    assert len(list(out.parent.glob("*.png"))) == 1080
    assert not (out.parent / "incomplete.csv").exists()


@pytest.mark.parametrize(
    "issue",
    [
        "stop",
        "timeout",
        "drive",
        "disk",
        "bad_id",
        "low",
        "before",
        "bad_finish",
        "disconnected",
        "silence",
    ],
)
def test_abort(tmp_path, issue, monkeypatch):
    event = Event()

    class Broken(Demo):
        def frame(self):
            if self.phase == "a":
                if issue == "timeout":
                    raise TimeoutError()
                if issue == "stop":
                    event.set()
            return super().frame()

        def write(self, data):
            n = super().write(data)
            for key, command, value in (
                ("drive", b"STEP\n", b"MOTOR\n"),
                ("bad_id", b"ID?\n", b"OTHER\n"),
                ("low", b"START 4\n", b"VOLT\n"),
                ("bad_finish", b"STEP\n", b"DONE\n"),
            ):
                if issue == key and data == command:
                    self.responses = bytearray(value)
            if data == b"A\n" and issue == "silence":
                self.responses.clear()
            if data == b"A\n" and issue == "disconnected":
                raise OSError("port lost")
            return n

    if issue == "disk":

        def fail(*args):
            raise OSError("disk full")

        monkeypatch.setattr("capture.write_image", fail)
    if issue == "before":
        event.set()
    d = Broken()
    dest = tmp_path / "run"
    with pytest.raises((Stopped, TimeoutError, RuntimeError, OSError)):
        acquire(d, d, event, 4, dest)
    assert not (dest / "scan.csv").exists()
    if issue == "bad_id":
        assert d.log == ["ID?"]
    elif issue == "before":
        assert not d.log
    else:
        assert d.log[-1] == "!" and d.phase == "idle"
        assert d.steps == int(issue in ("drive", "bad_finish"))


def test_fresh_frame():
    c = Camera()
    stub = SimpleNamespace(MV_CC_SetCommandValue=lambda k: 0)
    frame = SimpleNamespace(image_bgr=np.zeros((1080, 1440, 3), np.uint8), frame_num=1)
    c.device = SimpleNamespace(_cam=stub, grab_frame=lambda ms: frame)
    assert c.frame() is frame.image_bgr
    with pytest.raises(RuntimeError, match="重复"):
        c.frame()


def test_ui(monkeypatch):
    import tkinter as tk
    import scan

    def error(*args):
        raise AssertionError("Unexpected device access")

    for attr in ("match_ports", "open_port", "Camera"):
        monkeypatch.setattr(scan, attr, error)
    dev = Demo()
    monkeypatch.setattr(scan, "Demo", lambda: dev)
    root = tk.Tk()
    root.withdraw()
    w = scan.Window(root, True)

    def wait(predicate):
        deadline = time.monotonic() + 27
        while not predicate():
            assert time.monotonic() < deadline, (w.state, w.msg.cget("text"))
            root.update()
            time.sleep(0.007)

    try:
        w.start_button.invoke()
        assert w.state == "closed" and not dev.log
        w.open_button.invoke()
        wait(lambda: w.state == "ready")
        assert dev.frames and not dev.log
        w.start_button.invoke()
        wait(lambda: dev.steps >= 2)
        w.stop_button.invoke()
        wait(lambda: w.state == "ready")
        assert dev.log[-1] == "!" and dev.steps < 360
        w.start_button.invoke()
        wait(lambda: w.state == "ready")
        assert dev.steps == 360 and "完成" in w.msg.cget("text")
    finally:
        w.quit.set()
        w.stop.set()
        w.thread.join(timeout=4)
        root.destroy()
        assert not w.thread.is_alive()

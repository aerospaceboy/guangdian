"""Window tests with all device entry points disabled or replaced."""

import os
from pathlib import Path
import sys
from time import monotonic, sleep
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5", reason="Optional operator window. Install requirements-desktop.txt.")
from PyQt5.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from opto3d.desktop.window import Window
from opto3d.scanning.analysis import Result


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["test"])


def wait(app, fn, timeout=12):
    until = monotonic() + timeout
    while not fn():
        if monotonic() >= until:
            raise AssertionError("Window did not settle")
        app.processEvents()
        sleep(0.006)
    app.processEvents()


def close(w, app):
    w.close()
    wait(app, lambda: not w.worker.isRunning())
    assert w.worker.wait(2000)


def test_demo_and_errors_cannot_contact_devices(tmp_path, app, monkeypatch):
    def bad(*args):
        raise AssertionError("hardware access forbidden in this test")

    monkeypatch.setattr("opto3d.scanning.workbench.ScanCamera", bad)
    monkeypatch.setattr("opto3d.scanning.workbench.open_controller", bad)
    monkeypatch.setattr("opto3d.desktop.runner.available_ports", bad)
    w = Window(tmp_path, offline=True)
    try:
        w.show()
        app.processEvents()
        assert w.tabs.currentIndex() == 2 and not w.connection.isVisible()
        assert not w.tabs.isTabEnabled(0) and not w.tabs.isTabEnabled(1)
        w.run_demo.click()
        assert w.task == "simulate" and w.stop.isEnabled()
        wait(app, lambda: w.task is None, 35)
        assert isinstance(w.last, Result) and w.last.report["synthetic"]
        assert "模拟" in w.kind.text() and w.files.isEnabled()
        assert w.canvas.raw is not None and w.display_result
        first = w.last.folder
        w.submit("replay", path=str(tmp_path / "incomplete.csv"))
        wait(app, lambda: w.task is None)
        assert w.last is None and not w.files.isEnabled()
        assert w.metrics[0].text() == "—" and "未完成" in w.msg.text()
        assert (first / "report.json").is_file()
        w.run_demo.click()
        w.stop.click()
        wait(app, lambda: w.task is None, 20)
        assert "停止" in w.msg.text() and not w.last
    finally:
        close(w, app)


def test_manual_camera_and_no_auto_start(tmp_path, app, monkeypatch):
    log = []

    class Camera:
        exposure = 2000
        serial = "FAKE-1"

        def open(self, n):
            log.append("open")

        def close(self):
            log.append("close")

        def frame(self):
            return SimpleNamespace(image_bgr=np.zeros((120, 160, 3), np.uint8))

    def wrong(*args):
        log.append("unexpected port")
        raise AssertionError

    monkeypatch.setattr("opto3d.scanning.workbench.ScanCamera", Camera)
    monkeypatch.setattr("opto3d.desktop.runner.available_ports", lambda: ["FAKE1", "FAKE2"])
    monkeypatch.setattr("opto3d.scanning.workbench.open_controller", wrong)
    w = Window(tmp_path)
    try:
        w.show()
        app.processEvents()
        assert log == [] and not w.start.isEnabled()
        assert w.mode.currentData() == "raw" and w.step.currentData() == 0.5
        assert not w.format.model().item(2).isEnabled()
        w.camera.click()
        wait(app, lambda: w.task is None and w.port.count() == 3)
        assert log == ["open"] and w.port.currentData() is None
        w.port.setCurrentIndex(1)
        assert not w.start.isEnabled()
        w.protected.setChecked(True)
        assert w.start.isEnabled()
        w.mode.setCurrentIndex(0)
        assert not w.start.isEnabled()
        w.camera.click()
        wait(app, lambda: w.task is None)
        assert log == ["open", "close"] and not w.protected.isChecked()
        assert not w.status["camera"]
    finally:
        close(w, app)


def test_still_image_inspection_uses_no_motion_and_no_calibration(tmp_path, app, monkeypatch):
    from contextlib import contextmanager
    from opto3d.scanning.devices import Triplet
    from opto3d.scanning.inspection import Inspection
    from verify_image_scan import Simulator

    signals = Simulator().triplet(0)
    calls = []

    class Camera:
        serial = "VIRTUAL"
        exposure = 2000

        def frame(self):
            return SimpleNamespace(image_bgr=signals[0])

        def open(self, exposure):
            pass

        def close(self):
            pass

    @contextmanager
    def standby(name, cancel):
        assert name == "TEST"

        def shot(cam):
            calls.append("shot")
            return Triplet(*signals, (1, 2, 3), 2000.0, 0.0)

        yield SimpleNamespace(stationary=shot, cancel=cancel)

    monkeypatch.setattr("opto3d.scanning.workbench.ScanCamera", Camera)
    monkeypatch.setattr("opto3d.scanning.workbench.open_controller", standby)
    monkeypatch.setattr("opto3d.desktop.runner.available_ports", lambda: ["TEST"])
    w = Window(tmp_path)
    try:
        w.show()
        w.camera.click()
        wait(app, lambda: w.task is None and bool(w.port.currentData()))
        assert not w.test_shot.isEnabled()
        w.protected.setChecked(True)
        w.test_shot.click()
        wait(app, lambda: w.task is None)
        assert calls == ["shot"] and isinstance(w.last, Inspection)
        assert all(a["points"] > 100 for a in w.last.stats.values())
        assert not w.last.notes and w.display_result
        assert (w.last.folder / "overlay.png").is_file()
        assert not (w.last.folder / "report.json").exists()
        w.toggle.click()
        assert not w.display_result
        w.toggle.click()
        assert w.display_result
    finally:
        close(w, app)

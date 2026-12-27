"""Full offscreen workflow, including signal analysis, motion lab and contest UI."""

import os, sys, time
from pathlib import Path

import pytest
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.desktop.window import Window
from opto3d.station.cloud import render_cloud


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["test"])


@pytest.fixture(autouse=True)
def no_hardware(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("Device I/O is prohibited in this test")

    for name in (
        "opto3d.scanning.workbench.ScanCamera",
        "opto3d.scanning.workbench.open_controller",
        "opto3d.desktop.runner.available_ports",
        "opto3d.station.bench.controller_link",
        "opto3d.camera.hik_camera.load_mvs_sdk",
    ):
        monkeypatch.setattr(name, fail)


def wait(app, condition, deadline=45):
    end = time.monotonic() + deadline
    while not condition():
        assert time.monotonic() < end
        app.processEvents()
        time.sleep(0.007)
    app.processEvents()


def click(w, app, b, deadline=45):
    assert b.isEnabled() and b.isVisible(), b.text()
    b.click()
    wait(app, lambda: w.task is None, deadline)


def finish(w, app):
    w.close()
    wait(app, lambda: not w.worker.isRunning())
    assert w.worker.wait(5000)


def test_virtual_devices_and_rejected_pose(tmp_path, app):
    w = Window(tmp_path, virtual=True)
    try:
        w.show()
        app.processEvents()
        assert "虚拟" in w.ready.text() and w.port.currentData() == "虚拟 E2"
        assert not w.start.isEnabled()
        click(w, app, w.camera)
        assert w.status["camera"] == "SIM-E2"
        w.exposure.setValue(3000)
        app.processEvents()
        assert not w.start.isEnabled()
        click(w, app, w.apply_exposure)
        assert w.status["exposure"] == 3000
        w.exposure.setValue(2000)
        click(w, app, w.apply_exposure)
        click(w, app, w.test_shot)
        assert w.last and (w.last.folder / "signal.json").is_file()
        w.tabs.setCurrentIndex(1)
        click(w, app, w.fresh)
        click(w, app, w.take)
        assert w.status["pose_count"] == 1 and not w.solve.isEnabled()
        w.tabs.setCurrentIndex(3)
        click(w, app, w.extra.board)
        assert "5/5" in w.msg.text()
        click(w, app, w.extra.minus)
        assert w.worker.station.bench.virtual.position == -4
        click(w, app, w.extra.target)
        assert w.last.values["markers"] == 5
        click(w, app, w.camera)
        assert w.worker.station.camera is None
        assert not (tmp_path / "标定版本").exists()
        assert not (tmp_path / "标定采集").exists()
        assert (tmp_path / "虚拟整机" / "标定采集").is_dir()
    finally:
        finish(w, app)


def test_sample_clock_retry_three_and_renderer(app, tmp_path):
    w = Window(tmp_path, offline=True)
    try:
        w.show()
        app.processEvents()
        w.tabs.setCurrentIndex(4)
        click(w, app, w.extra.begin)
        assert w.worker.station.contest.running
        assert not w.tabs.isTabEnabled(2)
        click(w, app, w.extra.piece)
        assert w.last.report["synthetic"] and len(w.status["competition"]["items"]) == 1
        click(w, app, w.extra.redo)
        assert (
            w.status["competition"]["attempts"] == 2 and len(w.status["competition"]["items"]) == 1
        )
        click(w, app, w.extra.auto, deadline=90)
        r = w.status["competition"]
        assert r["status"] == "complete" and len(r["items"]) == 3 and r["synthetic"]
        assert (Path(r["folder"]) / "三件汇总.csv").exists()
        assert w.cloud_button.isEnabled()
        w.cloud_button.click()
        wait(app, lambda: w.cloud_view.image is not None)
        assert w.in_cloud and 0 < len(w.cloud_view.points) <= 90000
        yaw = w.cloud_view.yaw
        QTest.keyClick(w.cloud_view, Qt.Key_Right)
        assert w.cloud_view.yaw != yaw
        QTest.keyClick(w.cloud_view, Qt.Key_Home)
        assert w.cloud_view.yaw == yaw
        w.cloud_button.click()
        assert not w.in_cloud
        w.tabs.setCurrentIndex(5)
        assert not w.extra.enable.isVisible()
    finally:
        finish(w, app)


def test_view_never_replaces_measurement_points():
    p = np.random.default_rng(12).uniform([-20, -30, 0], [50, 60, 100], (160000, 3))
    orig = p.copy()
    first = render_cloud(p, 430, 325)
    second = render_cloud(p, 430, 325, azimuth=145)
    assert first.shape == (325, 430, 3) and np.array_equal(orig, p)
    assert np.count_nonzero(first != second) > 4000
    assert np.isfinite(render_cloud(p[:0], 80, 90)).all()
    assert np.isfinite(render_cloud([[0, 0, 1]], 80, 90, zoom=7)).all()
    with pytest.raises(ValueError):
        render_cloud(p, 0, 200)


def test_emit_is_bounded_and_does_not_affect_the_volume():
    from opto3d.scanning.analysis import simulate

    results = []

    def notify(a):
        results.append(len(a))
        a[:] = 0  # The actual measurement must not alias a displayed frame.

    answer = simulate("A_cone", step=0.5, on_cloud=notify).report
    assert len(results) >= 2 and max(results) <= 90000
    assert answer["errors_pct"][0] < 0.3


def test_idle_countdown_expires_once_and_never_starts_hardware(app, tmp_path):
    w = Window(tmp_path, offline=True)
    try:
        w.show()
        app.processEvents()
        w.tabs.setCurrentIndex(4)
        click(w, app, w.extra.begin)
        c = w.worker.station.contest
        # Simulate an idle UI after a long machine suspend.
        c.epoch -= 601
        w.extra.tick()
        wait(app, lambda: w.task is None and not c.running)
        assert c.data["status"] == "timeout" and not c.data["attempts"]
        assert w.worker.station.bench.virtual.log == []
        for _ in range(5):
            w.extra.tick()
        assert w.task is None and w.extra.begin.isEnabled()
        assert (c.folder / "三件汇总.csv").is_file()
    finally:
        finish(w, app)


def test_restart_interrupt_does_not_repeat_a_move(app, tmp_path):
    w = Window(tmp_path, offline=True)
    try:
        w.show()
        app.processEvents()
        w.tabs.setCurrentIndex(4)
        click(w, app, w.extra.begin)
        c = w.worker.station.contest
        c.begin_piece(c.data["settings"])
        original = c.data["id"]
    finally:
        finish(w, app)
    w = Window(tmp_path, offline=True)
    try:
        w.show()
        app.processEvents()
        c = w.worker.station.contest
        assert c.running and c.data["id"] == original and not c.data["pending"]
        assert len(c.data["attempts"]) == 1 and not c.data["items"]
        assert not w.worker.station.bench.virtual.log and w.task is None
        assert w.tabs.currentIndex() == 4
        click(w, app, w.extra.end)
        assert c.data["status"] == "aborted"
    finally:
        finish(w, app)


def test_full_scale_demo_has_export_without_activation(app, tmp_path):
    w = Window(tmp_path, offline=True)
    try:
        w.show()
        app.processEvents()
        w.tabs.setCurrentIndex(5)
        click(w, app, w.extra.demo)
        audit = Path(w.extra.audit_folder)
        assert w.extra.audit.isEnabled()
        assert (audit / "逐件偏差.csv").exists() and (audit / "验证记录.json").exists()
        assert not (tmp_path / "标准件补偿/active.json").exists()
        assert not w.extra.enable.isVisible() and not w.extra.disable.isVisible()
    finally:
        finish(w, app)


def test_cancel_while_virtual_scan_in_progress(app, tmp_path):
    w = Window(tmp_path, virtual=True)
    try:
        w.show()
        app.processEvents()
        click(w, app, w.camera)
        assert w.mode.currentData() == "raw"
        w.start.click()
        board = w.worker.station.bench.virtual
        wait(app, lambda: board.position >= 2 or w.task is None)
        assert w.task == "raw"
        w.stop.click()
        wait(app, lambda: w.task is None)
        dest = list((tmp_path / "虚拟整机" / "扫描").iterdir())[0]
        assert 0 < board.position < 1440 and not (dest / "scan.csv").exists()
        assert (dest / "incomplete.csv").exists() and not (dest / "result/report.json").exists()
        assert board.log[-1] == "!" and board.phase == "idle"
        assert w.worker.station.camera is None
    finally:
        finish(w, app)

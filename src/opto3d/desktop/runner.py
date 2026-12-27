"""Single camera owner. Tasks and the preview never call the SDK concurrently."""

import logging
import time
from queue import Empty, Queue
from PyQt5.QtCore import QThread, pyqtSignal

from opto3d.scanning.devices import Cancel, Stopped, available_ports
from opto3d.scanning.alignment import RejectedPose
from opto3d.scanning.workbench import Workbench


class Runner(QThread):
    image = pyqtSignal(object)
    cloud = pyqtSignal(object)
    progress = pyqtSignal(str, int, int)
    completed = pyqtSignal(str, object, object)
    failed = pyqtSignal(str, str, object)

    def __init__(self, workspace, offline=False, virtual=False):
        super().__init__()
        self.station = Workbench(workspace, offline=offline, virtual=virtual)
        self.station.cloud_callback = self.cloud.emit
        self.tasks = Queue()
        self.last_preview = 0
        self.last_tick = 0
        self.last_stage = None
        self.token = None

    def submit(self, op, options):
        self.token = Cancel()
        self.tasks.put((op, options, self.token))

    def cancel(self):
        if self.token:
            self.token.request()

    def shutdown(self):
        self.requestInterruption()
        self.cancel()
        self.tasks.put(None)

    def preview(self, frame):
        now = time.monotonic()
        if now - self.last_preview >= 0.095:
            self.image.emit(frame)
            self.last_preview = now

    def update(self, name, i, total):
        now = time.monotonic()
        if name != self.last_stage or now - self.last_tick >= 0.09 or i == total:
            self.progress.emit(name, i, total)
            self.last_stage = name
            self.last_tick = now

    def run(self):
        try:
            while not self.isInterruptionRequested():
                try:
                    task = self.tasks.get(timeout=0.095 if self.station.camera else None)
                except Empty:
                    if self.isInterruptionRequested():
                        break
                    try:
                        self.preview(self.station.camera.frame().image_bgr)
                    except Exception as error:
                        logging.exception("Preview failed")
                        self.station.close_camera()
                        self.failed.emit("preview", str(error), self.station.status())
                    continue
                if task is None or self.isInterruptionRequested():
                    break
                op, options, cancel = task
                self.last_preview = self.last_tick = 0
                try:
                    if op == "ports":
                        result = (
                            ["虚拟 E2"]
                            if self.station.virtual
                            else [] if self.station.offline else available_ports()
                        )
                    else:
                        result = self.station.execute(
                            op, options, cancel, self.update, self.preview
                        )
                    self.completed.emit(op, result, self.station.status())
                except Exception as exc:
                    if not isinstance(exc, Stopped):
                        logging.exception("Request failed: %s", op)
                    if op in (
                        "pose",
                        "empty",
                        "open",
                        "axis",
                        "raw",
                        "measure",
                        "inspect",
                        "rotation",
                        "angle_target",
                        "exposure",
                        "round_piece",
                        "round_retry",
                    ) and not isinstance(exc, RejectedPose):
                        # A late frame from a failed trigger must not be used in a new cycle.
                        self.station.close_camera()
                    if isinstance(exc, FileNotFoundError) and exc.filename:
                        msg = f"未找到文件 · {exc.filename}"
                    else:
                        msg = str(exc) or type(exc).__name__
                    if "No Hikrobot camera" in msg:
                        msg = "没有检测到海康相机，请检查 USB 3.0 接线和 MVS 驱动。"
                    elif "MV_CC_OpenDevice failed" in msg:
                        msg = "相机打开失败，请关闭占用相机的 MVS 窗口或其他采集程序。"
                    elif "MvImport" in msg or "MvCameraControl_class" in msg:
                        msg = "无法加载海康 MVS，请安装相机运行库和 Python 开发示例。详见 workstation.log。"
                    self.failed.emit(op, msg, self.station.status())
        finally:
            self.station.close_camera()

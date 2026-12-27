"""Chinese operator window. All blocking acquisition and reconstruction run on Runner."""

from __future__ import annotations

import os
import time
from pathlib import Path
import numpy as np

from PyQt5.QtCore import Qt, QTimer, QRectF
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QScrollArea,
    QToolTip,
)

from opto3d import ALGORITHM_VERSION, compute_label
from opto3d.scanning.analysis import Result
from opto3d.scanning.inspection import Inspection
from opto3d.scanning.capture import storage_bytes
from .runner import Runner
from .widgets import label, block, card, button, line, choice
from .extras import StationControls
from .cloudview import CloudView
from opto3d.station.bench import BenchResult
from opto3d.station.sections import FILENAME as SECTION_FILE

CASES = {
    "B_pockets": "B 类 · 偏心盲孔与方槽",
    "B_through": "B 类 · 偏心通孔（有盘面回波）",
    "A_cylinder": "A 类 · 圆柱",
    "A_cube": "A 类 · 方体",
    "A_cone": "A 类 · 圆锥",
    "C_freeform": "C 类 · 连续自由曲面",
    "X02_HoleSlotGauge": "X02 · 实物同尺寸孔槽",
    "X03_FreeformTest": "X03 · 双峰与倒扣复核",
}
STAGES = {
    "rotation": "光学测角",
    "piece": "处理比赛工件",
    "simulate": "投影与三角化",
    "echo": "清理双路反射",
    "outliers": "过滤孤立点",
    "grid": "高度场积分",
    "slice": "分层积分",
    "mesh": "封闭网格积分",
    "sensitivity": "复核多重回波的体积影响",
    "export": "保存结果",
    "capture": "同步采集",
    "profiles": "读取截面",
    "planes": "识别标定板",
    "axis": "拟合转轴",
}
TASKS = {
    "exposure": "调整曝光并刷新预览",
    "board": "裸板 USB 检查",
    "motor_status": "查询驱动状态",
    "diagnostics": "读取最近一次动作",
    "jog": "单次点动",
    "target_pdf": "生成回转标靶",
    "angle_target": "识别回转标靶",
    "rotation": "检查回转与重复性",
    "round_start": "创建计时记录",
    "round_piece": "测量下一件",
    "round_retry": "重测上一件",
    "round_end": "结束本轮",
    "round_auto": "离线演练三件",
    "scale_template": "生成标准件表",
    "scale_fit": "核对标准件记录",
    "scale_demo": "演练独立验证",
    "scale_on": "启用补偿",
    "scale_off": "停用补偿",
    "inspect": "正在静止采集暗场与双路光条",
    "simulate": "正在运行离线仿真",
    "replay": "正在读取扫描清单",
    "open": "正在打开相机",
    "close": "关闭相机",
    "ports": "正在枚举串口",
    "probe": "确认下位机身份",
    "measure": "准备采集",
    "raw": "准备采图",
    "pose": "拍摄标定板",
    "empty": "拍摄空盘",
    "axis": "检查空盘",
    "planes": "拟合光平面",
    "npz": "读取转轴观测",
    "new_batch": "新建标定组",
}
STYLE = """
QWidget {font: 14px 'Microsoft YaHei UI';color:#1e3440}
QMainWindow,#root,#scroll {background:#eef2f3}
QFrame#sheet,QFrame#header,QTabWidget::pane {background:#ffffff;border:1px solid #d6e0e3;border-radius:10px}
QFrame#header {border:none;border-bottom:1px solid #d6e0e3;border-radius:0}
QLabel {background:transparent;border:none}
QLabel#h1 {font-size:21px;font-weight:600;color:#10333f}
QLabel#h2 {font-size:15px;font-weight:600;color:#163b47}
QLabel#note {font-size:13px;color:#516974}
QLabel#ok {color:#006b60;background:#e3f4ef;border-radius:6px;padding:6px 10px;font-size:13px}
QLabel#attention {color:#844812;background:#fff1d9;border-radius:6px;padding:6px 10px;font-size:13px}
QLabel#tag {font-size:12px;font-weight:600;color:#086d73}
QLabel#number {font-size:21px;font-weight:600;color:#193946}
QLabel#mainNumber {font-size:26px;font-weight:600;color:#006d67}
QTabWidget::pane {border-top-left-radius:0px}
QTabBar::tab {font-size:14px;font-weight:600;padding:10px 11px;background:#e3e9eb;border:none;color:#52636d}
QTabBar::tab:selected {background:white;color:#006b65;border-bottom:3px solid #008578}
QPushButton {font-weight:500;padding:7px 12px;border:1px solid #c9d7dc;border-radius:6px;background:white;color:#1d4752;min-height:18px}
QPushButton:hover {background:#e3f5f1;border-color:#4e988e}
QPushButton#primary {font-weight:600;color:white;background:#00766e;border-color:#00766e;padding:9px 10px}
QPushButton#primary:hover {background:#006157}
QPushButton#danger {color:white;background:#b53c34;border-color:#b53c34;font-weight:600}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#danger:disabled {color:#858f94;background:#edf1f2;border-color:#d9e2e5}
QPushButton:focus,QComboBox:focus,QSpinBox:focus {border:1px solid #00877d}
QComboBox,QSpinBox {background:white;border:1px solid #c7d5db;border-radius:5px;padding:6px;min-height:19px}
QComboBox:disabled,QSpinBox:disabled {background:#f0f4f4;color:#697980}
QProgressBar {background:#dce7e9;border-radius:4px;border:none;max-height:8px}
QProgressBar::chunk {background:#009489;border-radius:4px}
QCheckBox {spacing:5px}
QCheckBox:disabled {color:#77858c}
QScrollArea {border:0;background:transparent}
QScrollBar:vertical {width:9px;background:#eef3f4}
QScrollBar::handle:vertical {background:#b6c8cb;border-radius:4px;min-height:25px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QFrame#divider {background:#dce5e7;max-height:1px}
"""


def setup_font():
    if "Microsoft YaHei UI" not in QFontDatabase().families():
        for file in ("msyh.ttc", "msyhbd.ttc", "consola.ttf"):
            path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / file
            if path.exists():
                QFontDatabase.addApplicationFont(str(path))


def mark():
    pix = QPixmap(72, 72)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#006f6c"))
    painter.drawRoundedRect(0, 0, 72, 72, 16, 16)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor("#c4fff1"), 4))
    painter.drawEllipse(11, 39, 50, 17)
    painter.drawLine(36, 37, 36, 12)
    painter.setPen(QPen(QColor("#ffffff"), 4))
    painter.drawLine(16, 22, 36, 46)
    painter.drawLine(56, 22, 36, 46)
    painter.end()
    return pix


class Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.raw = None
        self.grid = None
        self.setMouseTracking(True)
        self.empty = "相机尚未打开"
        self.subtitle = "手动打开相机后，在这里检查画面"
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(128)

    def set_image(self, frame, grid=None):
        self.grid = grid
        self.setCursor(Qt.CrossCursor if grid else Qt.ArrowCursor)
        if frame is None:
            self.raw = None
        else:
            a = np.ascontiguousarray(frame)
            h, w = a.shape[:2]
            self.raw = QImage(a.data, w, h, a.strides[0], QImage.Format_BGR888).copy()
        self.update()

    def viewport(self):
        size = self.raw.size().scaled(self.size(), Qt.KeepAspectRatio)
        return QRectF(
            (self.width() - size.width()) * 0.5,
            (self.height() - size.height()) * 0.5,
            size.width(),
            size.height(),
        )

    def height_at(self, point):
        if not self.raw or self.grid is None:
            return ""
        dest = self.viewport()
        if not dest.contains(point):
            return ""
        g = self.grid
        col = min(len(g.x) - 1, int((point.x() - dest.left()) * len(g.x) / dest.width()))
        row = max(0, len(g.y) - 1 - int((point.y() - dest.top()) * len(g.y) / dest.height()))
        if not g.domain[row, col]:
            return ""
        z = g.values[row, col]
        value = "缺测" if not np.isfinite(z) else f"高度 {z:.2f} mm"
        return f"X {g.x[col]:.1f}    Y {g.y[row]:.1f}    {value}"

    def mouseMoveEvent(self, event):
        if self.grid is not None:
            text = self.height_at(event.localPos())
            if text:
                QToolTip.showText(event.globalPos(), text, self)
            else:
                QToolTip.hideText()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#12262e" if self.raw is None else "#101e25"))
        p.drawRoundedRect(self.rect(), 8, 8)
        w, h = self.width(), self.height()
        if self.raw:
            dest = self.viewport()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(dest, self.raw)
        else:
            x, y = w // 2, h // 2
            p.setPen(QPen(QColor("#28434b"), 1))
            for i in range(-w // 80, w // 80 + 1):
                p.drawLine(x + i * 40, 0, x + i * 40, h)
            for i in range(-h // 80, h // 80 + 1):
                p.drawLine(0, y + i * 40, w, y + i * 40)
            p.setPen(QPen(QColor("#76c9bc"), 2))
            for a in (-1, 1):
                for b in (-1, 1):
                    c, d = x + 32 * a, y - 40 + 23 * b
                    p.drawLine(c, d, c - 11 * a, d)
                    p.drawLine(c, d, c, d - 11 * b)
            p.drawEllipse(x - 10, y - 50, 20, 20)
            p.setPen(QColor("#ecfaf9"))
            p.setFont(QFont("Microsoft YaHei UI", 14, QFont.DemiBold))
            p.drawText(0, y + 5, w, 35, Qt.AlignCenter, self.empty)
            p.setPen(QColor("#b4cdd2"))
            p.setFont(QFont("Microsoft YaHei UI", 10))
            p.drawText(0, y + 42, w, 32, Qt.AlignCenter, self.subtitle)
        p.end()


class Window(QMainWindow):
    def __init__(self, workdir, offline=False, virtual=False):
        super().__init__()
        setup_font()
        self.setWindowTitle(f"光电三维测量 · V3.5 · {ALGORITHM_VERSION}")
        self.setStyleSheet(STYLE)
        self.setWindowIcon(QIcon(mark()))
        screen = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(860, 580)
        self.resize(min(1140, screen.width() - 16), min(786, screen.height() - 42))
        self.offline = offline
        self.virtual = virtual
        self.last = None
        self.live = None
        self.task = None
        self.closing = False
        self.display_result = False
        self.in_cloud = False
        self.follow_cloud = False
        self.stage = ""
        self.counter = (0, 0)
        self.worker = Runner(workdir, offline, virtual)
        self.status = self.worker.station.status()
        self.root = QWidget()
        self.root.setObjectName("root")
        self.setCentralWidget(self.root)
        outer = block(QVBoxLayout(self.root), 0, 0)
        head = QFrame()
        head.setObjectName("header")
        h = block(QHBoxLayout(head), 0, 13)
        h.setContentsMargins(20, 12, 20, 12)
        logo = label()
        logo.setPixmap(mark().scaled(37, 37, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        h.addWidget(logo)
        h.addWidget(label("光电三维测量", "h1"))
        h.addWidget(label("V3.5   /   " + ALGORITHM_VERSION, "tag"))
        h.addStretch()
        self.ready = label()
        h.addWidget(self.ready)
        self.path_button = button("保存位置", self.pick_output)
        h.addWidget(self.path_button)
        h.addWidget(button("数据目录", self.open_folder))
        outer.addWidget(head)
        body = block(QHBoxLayout(), 16, 14)
        outer.addLayout(body, 1)
        left = block(QVBoxLayout(), 0, 12)
        body.addLayout(left, 1)
        preview, pv = card()
        self.canvas = Canvas()
        self.view_name = label("相机预览", "h2")
        self.view_info = label("1440 × 1080", "note")
        self.view_info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.view_info.setMinimumWidth(108)
        self.toggle = button("看高度图", self.switch_view)
        self.cloud_button = button("三维点云", self.cloud_toggle)
        self.cloud_view = CloudView()
        self.views = QStackedWidget()
        self.views.addWidget(self.canvas)
        self.views.addWidget(self.cloud_view)
        line(pv, self.view_name, None, self.view_info, self.cloud_button, self.toggle)
        pv.addWidget(self.views, 1)
        self.legend = label("相机直接连接电脑，打开预览不会下发步进或开光指令。", "note", True)
        self.legend.setMinimumHeight(21)
        pv.addWidget(self.legend)
        left.addWidget(preview, 1)
        result, layout = card()
        self.kind = label("本次结果", "h2")
        self.detail = label("体积单位 cm³", "note")
        self.detail.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.detail.setMinimumWidth(182)
        self.files = button("打开结果", self.results)
        self.sections = button("截面复核", self.open_sections)
        self.sections.setToolTip("在浏览器离线查看截面，选择基准点测量高差，导出 CSV")
        line(layout, self.kind, None, self.detail, self.sections, self.files)
        self.metrics = []
        self.metric_names = []
        self.measurement_titles = ("高度场主值", "分层积分", "封闭网格", "缺测率")
        values = block(QHBoxLayout(), 0, 12)
        for i, text in enumerate(self.measurement_titles):
            v = block(QVBoxLayout(), 0, 3)
            item = label("—", "mainNumber" if i == 0 else "number")
            key = label(text, "note")
            self.metric_names.append(key)
            v.addWidget(key)
            v.addWidget(item)
            values.addLayout(v, 3 if i == 0 else 2)
            self.metrics.append(item)
        layout.addLayout(values)
        self.review = label("体积与缺测情况将在计算完成后显示。", "note", True)
        self.review.setMinimumHeight(20)
        layout.addWidget(self.review)
        left.addWidget(result)
        right = QScrollArea()
        right.setObjectName("scroll")
        right.setWidgetResizable(True)
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right.setFixedWidth(380)
        body.addWidget(right)
        controls = QWidget()
        controls.setObjectName("root")
        self.controls = block(QVBoxLayout(controls), 0, 12)
        right.setWidget(controls)
        self.devices_panel()
        self.tabs = QTabWidget()
        self.controls.addWidget(self.tabs, 1)
        self.scan_tab()
        self.calibration_tab()
        self.offline_tab()
        self.extra = StationControls(self)
        for i, title in enumerate(("扫描", "标定", "离线", "联调", "比赛", "补偿")):
            self.tabs.setTabText(i, title)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.currentChanged.connect(self.view_changed)
        if self.offline:
            self.tabs.setTabEnabled(0, False)
            self.tabs.setTabEnabled(1, False)
            self.tabs.setCurrentIndex(2)
            self.tabs.setTabVisible(0, False)
            self.tabs.setTabVisible(1, False)
        if self.virtual:
            self.setWindowTitle(f"虚拟整机演练 · 不连接硬件 · {ALGORITHM_VERSION}")
            self.port.clear()
            self.port.addItem("虚拟 E6", "虚拟 E2")
            self.protected.setChecked(True)
            self.format.setCurrentIndex(
                self.format.findData("npz") if self.status["ready"] else 1
            )
            self.format.model().item(0).setEnabled(False)
        previous_round = self.status.get("competition")
        if previous_round and previous_round["status"] == "running" and not self.offline:
            locked = previous_round["settings"]
            self.exposure.setValue(int(round(locked["exposure"])))
            self.step.setCurrentIndex(self.step.findData(locked["step"]))
            self.mode.setCurrentIndex(0)
            self.format.setCurrentIndex(self.format.findData(locked["format"]))
        foot = QFrame()
        foot.setObjectName("header")
        v = block(QVBoxLayout(foot), 0, 8)
        v.setContentsMargins(20, 11, 20, 13)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        v.addWidget(self.bar)
        self.msg = label("", "note", True)
        self.msg.setMinimumHeight(36)
        self.time = label("00:00", "h2")
        self.stop = button("停止任务", self.request_stop, "danger")
        line(v, (self.msg, 1), self.time, self.stop)
        outer.addWidget(foot)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.timing)
        self.worker.completed.connect(self.success)
        self.worker.failed.connect(self.error)
        self.worker.image.connect(self.new_image)
        self.worker.cloud.connect(self.new_cloud)
        self.worker.progress.connect(self.show_progress)
        self.worker.finished.connect(self.worker_ended)
        self.worker.start()
        self.view_changed()
        self.refresh()
        self.notice(
            "离线演示不会打开设备。选择工件并运行，或载入已有清单。"
            if offline
            else "请先打开相机，确认画面后再开始。没有完整标定时可以先采图。"
        )
        if virtual:
            self.notice(
                "虚拟整机独立运行。点“打开相机”，在标定页连拍 7 组虚拟姿态，拟合后拍空盘、转一圈标定轴。"
            )
        if previous_round and previous_round["status"] == "running":
            self.notice("本轮计时仍在继续。未自动恢复设备或未完成的动作。")

    def devices_panel(self):
        self.connection, v = card()
        self.controls.addWidget(self.connection)
        self.camera = button("打开相机", self.camera_toggle, "primary")
        self.exposure = QSpinBox()
        self.exposure.setRange(50, 30000)
        self.exposure.setSingleStep(250)
        self.exposure.setValue(2000)
        self.exposure.setSuffix(" μs")
        self.apply_exposure = button("应用", lambda: self.submit("exposure"))
        line(v, label("曝光", "h2"), (self.exposure, 1), self.apply_exposure, self.camera)
        self.exposure.valueChanged.connect(self.refresh)
        self.port = QComboBox()
        self.port.setToolTip("点击“刷新”枚举 STM32 虚拟串口。自检仅查询设备信息。")
        self.port.addItem("待刷新", None)
        self.reload = button("刷新", lambda: self.submit("ports"))
        self.probe = button("整机自检", lambda: self.submit("probe"))
        line(v, label("下位机"), (self.port, 1), self.reload, self.probe)
        self.port.currentIndexChanged.connect(self.refresh)
        self.protected = QCheckBox(
            "仅使用虚拟设备" if self.virtual else "已实测遮光、门联锁和独立急停"
        )
        self.protected.toggled.connect(self.refresh)
        v.addWidget(self.protected)
        tip = label(
            (
                "模拟图像与标定另存，禁止用于实机。"
                if self.virtual
                else "控制板 USB 须隔断 5 V，保留数据线和地线。"
            ),
            "note",
            True,
        )
        tip.setMinimumHeight(20)
        v.addWidget(tip)

    def tab(self, title):
        panel = QWidget()
        v = block(QVBoxLayout(panel), 14, 8)
        self.tabs.addTab(panel, title)
        return v

    def scan_tab(self):
        v = self.tab("扫描测量")
        self.mode = choice({"measure": "采集并计算体积", "raw": "仅保存原始图像"})
        if not self.status["ready"]:
            self.mode.setCurrentIndex(1)
        self.step = choice({0.5: "0.5°    标准", 0.25: "0.25°   精细", 1.0: "1°       快速预览"})
        self.format = choice(
            {
                "bmp": "BMP    无损原图",
                "png": "PNG    压缩无损",
                "csv": "分角度截面    CSV",
                "npz": "整圈截面    NPZ 单文件",
            }
        )
        for key, field in [
            ("工作模式", self.mode),
            ("转台步距", self.step),
            ("保存内容", self.format),
        ]:
            line(v, label(key), (field, 1))
            field.currentIndexChanged.connect(self.refresh)
        if self.virtual:
            self.object_case = choice(CASES)
            line(v, label("模拟工件"), (self.object_case, 1))
        self.estimate = label("", "note", True)
        self.estimate.setMinimumHeight(26)
        v.addWidget(self.estimate)
        self.start = button("开始扫描", lambda: self.submit(self.mode.currentData()), "primary")
        self.test_shot = button("静止试拍双光", lambda: self.submit("inspect"))
        line(v, self.test_shot, (self.start, 1))
        self.scan_tip = label("", "note", True)
        self.scan_tip.setMinimumHeight(36)
        v.addWidget(self.scan_tip)
        v.addWidget(label("每次从当前位置开始，转一圈后停止。", "note"))
        v.addStretch()

    def calibration_tab(self):
        v = self.tab("装机标定")
        v.setSpacing(7)
        self.poses = label("", "h2")
        self.fresh = button("新建一组", lambda: self.submit("new_batch"))
        line(v, (self.poses, 1), self.fresh)
        v.addWidget(
            label(
                "11 × 8 内角点，15 mm 格。换高度和倾角，至少 5 组。大标定板只做静止拍摄。",
                "note",
                True,
            )
        )
        self.take = button("静止拍一组", lambda: self.submit("pose"))
        self.solve = button("拟合双平面", lambda: self.submit("planes"))
        line(v, (self.take, 1), (self.solve, 1))
        v.addSpacing(5)
        self.plane = label("", "h2")
        v.addWidget(self.plane)
        v.addWidget(
            label(
                "移走标定板，先拍空盘。再固定哑光平顶圆柱，偏心约 10 mm 且顶面覆盖轴心。",
                "note",
                True,
            )
        )
        self.empty = button("拍空盘", lambda: self.submit("empty"))
        self.axis = button("转一圈标定轴", lambda: self.submit("axis"))
        line(v, (self.empty, 1), (self.axis, 1))
        self.import_axis = button("导入已有轴观测 NPZ", self.pick_npz)
        v.addWidget(self.import_axis)
        v.addStretch()

    def offline_tab(self):
        v = self.tab("离线复算")
        v.addWidget(label("回放一次完整扫描", "h2"))
        v.addWidget(
            label(
                "支持原图或相机坐标截面清单。优先读取采集时保存的标定副本。每次复算都另存结果。",
                "note",
                True,
            )
        )
        self.replay = button("选择 scan.csv 复算", self.pick_scan, "primary")
        v.addWidget(self.replay)
        div = QFrame()
        div.setObjectName("divider")
        div.setFixedHeight(1)
        v.addSpacing(9)
        v.addWidget(div)
        v.addSpacing(6)
        v.addWidget(label("离线演示", "h2"))
        self.example = choice(CASES)
        self.demo_step = choice({0.5: "0.5°   标准", 0.25: "0.25°   精细", 1.0: "1°   快速预览"})
        v.addWidget(self.example)
        line(v, label("模拟步距"), (self.demo_step, 1))
        self.run_demo = button("运行合成工件", lambda: self.submit("simulate"))
        v.addWidget(self.run_demo)
        v.addWidget(
            label(
                "用 V3.5 安装参数和相机内参模拟投影与三角化。演示值和耗时不能代表实物精度或采集用时。",
                "note",
                True,
            )
        )
        v.addStretch()

    def camera_toggle(self):
        self.submit("close" if self.status["camera"] else "open")

    def view_changed(self):
        offline = self.offline or self.tabs.currentIndex() in (2, 5)
        self.connection.setVisible(not offline)
        self.canvas.empty = "等待离线数据" if offline else "相机尚未打开"
        self.canvas.subtitle = (
            "选择扫描清单或运行合成工件" if offline else "手动打开相机后，在这里检查画面"
        )
        self.display_result = bool(self.last and (offline or self.live is None))
        self.in_cloud = False
        self.cloud_button.setEnabled(self.cloud_view.points is not None)
        self.render_view()

    def refresh(self, *_):
        if not hasattr(self, "stop"):
            return
        s = self.status
        idle = self.task is None
        connected = bool(s["camera"])
        port = bool(self.port.currentData())
        armed = idle and connected and port and self.protected.isChecked()
        exposure_pending = connected and self.exposure.value() != round(s["exposure"])
        in_round = bool(s["competition"] and s["competition"]["status"] == "running")
        armed = armed and not exposure_pending
        ready = s["ready"]
        self.path_button.setEnabled(idle)
        self.path_button.setToolTip(str(self.worker.station.output))
        if self.virtual:
            self.ready.setText("虚拟整机  ·  " + s["calibration"])
            self.ready.setObjectName("attention")
        elif not self.offline:
            self.ready.setText(s["calibration"])
            self.ready.setToolTip(s["calibration"])
            self.ready.setMaximumWidth(350)
            self.ready.setObjectName("ok" if ready else "attention")
        else:
            self.ready.setText("离线模式 · 设备已禁用")
            self.ready.setObjectName("ok")
        self.ready.style().unpolish(self.ready)
        self.ready.style().polish(self.ready)
        self.tabs.setEnabled(idle)
        self.connection.setEnabled(idle)
        self.stop.setEnabled(not idle and not self.closing)
        self.camera.setText("关闭相机" if connected else "打开相机")
        self.exposure.setEnabled(not in_round or not connected)
        self.apply_exposure.setVisible(connected)
        self.apply_exposure.setEnabled(exposure_pending and not in_round)
        self.probe.setEnabled(port)
        self.test_shot.setEnabled(armed)
        self.start.setEnabled(armed and (self.mode.currentData() == "raw" or ready))
        self.start.setText(
            "开始扫描" if self.mode.currentData() == "measure" else "开始扫描 · 仅存图"
        )
        step = self.step.currentData()
        can_compact = ready and self.mode.currentData() == "measure"
        for key in ("csv", "npz"):
            self.format.model().item(self.format.findData(key)).setEnabled(can_compact)
        if not can_compact and self.format.currentData() in ("csv", "npz"):
            self.format.setCurrentIndex(1 if self.virtual else 0)
        compact = self.format.currentData() in ("csv", "npz")
        size = storage_bytes(step, fmt=self.format.currentData())
        count = f"{2*int(360/step)} 份截面" if compact else f"{3*int(360/step)} 张图"
        if self.format.currentData() == "npz":
            count = "1 份截面包"
        self.estimate.setText(
            f"{int(360/step)} 个工位   /   {count}   /   预留 {size/1e9:.1f} GB"
        )
        self.scan_tip.setText(
            "尚未完成标定。先采图可留待标定完成后复算。"
            if not ready
            else (
                "只保存三维截面，无法重新提取光条。建议先用原图验证标定。"
                if compact
                else (
                    "1° 稀疏采样可能漏测，结果仅供预览。"
                    if step == 1
                    else "每个角度依次采暗场、左激光、右激光。保存后转动。"
                )
            )
        )
        self.poses.setText(f"双光平面  ·  {s['pose_count']} 组")
        self.plane.setText("转轴与盘面  ·  " + ("已拍空盘" if s["empty"] else "未拍空盘"))
        self.take.setEnabled(armed)
        self.solve.setEnabled(s["pose_count"] >= 5)
        self.empty.setEnabled(armed and s["planes"])
        self.axis.setEnabled(armed and s["planes"] and s["empty"])
        self.import_axis.setEnabled(s["planes"])
        self.toggle.setEnabled(self.last is not None and self.live is not None)
        self.files.setEnabled(bool(self.last and self.last.folder))
        self.sections.setEnabled(
            bool(
                idle
                and isinstance(self.last, Result)
                and self.last.folder
                and self.last.report.get("section_file") == SECTION_FILE
            )
        )
        self.cloud_button.setEnabled(self.cloud_view.points is not None)
        self.extra.refresh(armed, port, connected, self.protected.isChecked(), ready)
        if exposure_pending and not self.task:
            self.notice("曝光已编辑，请点击“应用”后再采集。")

    def render_view(self):
        self.views.setCurrentWidget(self.cloud_view if self.in_cloud else self.canvas)
        self.cloud_button.setText("返回二维" if self.in_cloud else "三维点云")
        if self.in_cloud:
            self.view_name.setText("点云预览" if self.task else "融合点云")
            self.view_info.setText(f"{len(self.cloud_view.points):,} 点")
            self.legend.setText(
                "拖动旋转 · 滚轮缩放 · 双击复位。仅抽样显示，体积计算使用完整数据。"
            )
            return
        if self.display_result and isinstance(self.last, BenchResult):
            self.canvas.set_image(self.last.image)
            self.view_name.setText("模拟标靶" if self.offline or self.virtual else "角度标靶")
            self.view_info.setText("独立测角")
            self.toggle.setText("看相机")
            self.legend.setText("标记四角用于估计朝向。回转复核不使用激光。")
        elif self.display_result and isinstance(self.last, Inspection):
            self.canvas.set_image(self.last.preview)
            self.view_name.setText("静止试拍")
            self.view_info.setText("光条中心线")
            self.toggle.setText("看相机")
            self.legend.setText("青色为左激光，橙色为右激光。位于灰色暗场上的线是提取结果。")
        elif self.display_result and self.last:
            self.canvas.set_image(self.last.preview, self.last.grid)
            self.view_name.setText(
                "模拟高度图" if self.last.report["synthetic"] else "测量高度图"
            )
            self.view_info.setText(
                f"{compute_label(self.last.report)}   ·   最高 {self.last.report['peak_height_mm']:.2f} mm"
            )
            self.toggle.setText("看相机")
            self.legend.setText(
                "橙框为双光高差，白框为半圈高差，红框为疑似多重回波。悬停读取原高度。"
                if self.last.report.get("review_map")
                else "悬停读高度。深蓝为零，蓝绿到黄色由低到高，粉色缺测，浅灰为域外。"
            )
        else:
            self.canvas.set_image(self.live)
            self.view_name.setText(
                "离线工作区"
                if self.tabs.currentIndex() == 2 and self.live is None
                else "相机预览"
            )
            self.view_info.setText(self.status["camera"] or "1440 × 1080")
            self.toggle.setText(
                "看标靶"
                if isinstance(self.last, BenchResult)
                else ("看试拍" if isinstance(self.last, Inspection) else "看高度图")
            )
            self.legend.setText(
                "离线功能不发送运动或开光指令。"
                if self.tabs.currentIndex() == 2
                else "打开预览不会下发步进或开光指令。遇到危险请用实体急停。"
            )

    def switch_view(self):
        self.in_cloud = False
        self.follow_cloud = False
        self.display_result = not self.display_result
        self.render_view()

    def new_cloud(self, points):
        if self.closing or not self.task:
            return
        self.cloud_view.set_points(points)
        self.cloud_button.setEnabled(True)
        if self.follow_cloud and not self.in_cloud:
            self.in_cloud = True
            self.render_view()
        elif self.in_cloud:
            self.view_info.setText(f"{len(points):,} 点")

    def cloud_toggle(self):
        if self.cloud_view.points is not None:
            self.in_cloud = not self.in_cloud
            self.follow_cloud = False
            self.render_view()

    def new_image(self, frame):
        self.live = frame
        if not self.display_result:
            self.canvas.set_image(frame)

    def pick_scan(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择完整扫描清单", str(self.worker.station.output), "扫描清单 (*.csv)"
        )
        if path:
            self.submit("replay", path=path)

    def pick_npz(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择转轴观测", str(self.worker.station.root), "转轴观测 (*.npz)"
        )
        if path:
            self.submit("npz", path=path)

    def open_folder(self):
        try:
            path = self.worker.station.output
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(path)
        except OSError as e:
            self.notice(str(e), True)

    def pick_output(self):
        path = QFileDialog.getExistingDirectory(
            self, "选择保存扫描数据和结果的目录", str(self.worker.station.output)
        )
        if path:
            try:
                self.worker.station.set_output(path)
                self.refresh()
                self.notice(f"扫描数据及结果保存在 {path}，当前标定保持不变。")
            except (ValueError, OSError) as e:
                self.notice(str(e), True)

    def results(self):
        if self.last and self.last.folder and self.last.folder.exists():
            os.startfile(self.last.folder)

    def open_sections(self):
        if self.task or not isinstance(self.last, Result) or not self.last.folder:
            return
        try:
            os.startfile(self.last.folder / SECTION_FILE)
        except OSError as exc:
            self.notice(f"无法打开截面复核文件 · {exc}", True)

    def notice(self, text, error=False):
        self.msg.setText(text if len(text) <= 110 else text[:108] + "…")
        self.msg.setToolTip(text)
        self.msg.setStyleSheet("color:" + ("#a22e20" if error else "#245762"))

    def submit(self, op, **extra):
        if self.closing or self.task:
            return
        self.task = op
        self.started = time.monotonic()
        self.stage = TASKS[op]
        self.counter = (0, 0)
        self.bar.setValue(0)
        self.follow_cloud = op in (
            "measure",
            "round_piece",
            "round_retry",
            "round_auto",
            "replay",
            "simulate",
        )
        if self.follow_cloud or op in ("raw", "inspect", "rotation", "angle_target"):
            self.reset_measurement()
        if op in (
            "exposure",
            "rotation",
            "angle_target",
            "round_piece",
            "round_auto",
            "round_retry",
            "open",
            "raw",
            "measure",
            "pose",
            "empty",
            "axis",
            "simulate",
            "replay",
            "inspect",
        ):
            self.display_result = False
            self.in_cloud = False
        self.render_view()
        self.refresh()
        self.timing()
        self.timer.start()
        self.worker.submit(
            op,
            dict(
                port=self.port.currentData(),
                step=(
                    self.demo_step.currentData() if op == "simulate" else self.step.currentData()
                ),
                case=(
                    self.object_case.currentData()
                    if self.virtual and op != "simulate"
                    else self.example.currentData()
                ),
                exposure=self.exposure.value(),
                format=self.format.currentData(),
                protected=self.protected.isChecked(),
                **extra,
            ),
        )

    def reset_measurement(self):
        self.last = None
        self.in_cloud = False
        self.cloud_view.set_points(None)
        self.cloud_view.reset()
        self.kind.setText("本次结果")
        for item in self.metrics:
            item.setText("—")
        for widget, caption in zip(self.metric_names, self.measurement_titles):
            widget.setText(caption)
        self.review.setStyleSheet("")
        self.review.setText("正在采集或计算，请等待本次结果。")
        self.detail.setText("体积单位 cm³")

    def request_stop(self):
        self.worker.cancel()
        self.stop.setEnabled(False)
        self.stage = "正在中止，请勿触碰转台"
        self.counter = (0, 0)
        self.timing()

    def timing(self):
        elapsed = time.monotonic() - self.started
        self.time.setText(f"{int(elapsed//60):02d}:{int(elapsed%60):02d}")
        i, total = self.counter
        suffix = f"    {i} / {total}" if total else ""
        if total and i >= 8 and i < total and self.stage in ("同步采集", "读取截面"):
            suffix += f"    本阶段预计还需 {elapsed*(total-i)/i:.0f} 秒"
        self.notice(self.stage + suffix)

    def show_progress(self, stage, i, total):
        if not self.task or self.worker.token.event.is_set():
            return
        self.stage = STAGES.get(stage, stage)
        self.counter = (i, total)
        if total:
            self.bar.setValue(int(810 * i / total))
        else:
            self.bar.setValue(
                {
                    "echo": 825,
                    "outliers": 855,
                    "axis": 905,
                    "grid": 900,
                    "slice": 930,
                    "mesh": 955,
                    "sensitivity": 967,
                    "export": 980,
                }.get(stage, 30)
            )
        self.timing()

    def finish(self, status):
        self.timer.stop()
        self.timing()
        lost_camera = self.status["camera"] and not status["camera"]
        self.status = status
        self.task = None
        if not self.status["camera"]:
            self.live = None
        if lost_camera:
            self.protected.setChecked(False)
        self.refresh()
        self.render_view()

    def success(self, op, result, status):
        if self.closing:
            return
        self.finish(status)
        if op == "ports":
            previous = self.port.currentData()
            self.port.clear()
            if len(result) != 1:
                self.port.addItem("请选择" if result else "未检测到", None)
            for name in result:
                self.port.addItem(name, name)
            self.port.setCurrentIndex(self.port.findData(previous) if previous in result else 0)
            self.notice(
                f"找到 {len(result)} 个候选串口。选择后点“自检”。"
                if result
                else "未检测到控制板串口，请检查电源和连接。"
            )
        elif isinstance(result, BenchResult):
            self.extra.debug.setText(result.text)
            if result.folder or result.image is not None:
                self.last = result
                self.display_result = True
                self.kind.setText("模拟联调" if self.offline or self.virtual else "转台联调")
                self.detail.setText("角度检查，不计算体积")
                self.review.setText("。".join(result.values.get("warnings", [])) or result.text)
                if "peak_closure_deg" in result.values:
                    n = result.values["stations"]
                    rms = result.values["peak_fit_px"]
                    self.extra.debug.setText(
                        f"完成 {n} 个工位。最大重投影误差 {rms:.3f} px。测角全程未请求开光。"
                    )
                    if not result.values["warnings"]:
                        self.review.setText(
                            "未触发试用复核值。打开结果可查看逐工位角度、误差曲线与原图。"
                        )
                    for item, key, name, title in zip(
                        self.metrics,
                        (
                            "peak_step_error_deg",
                            "peak_closure_deg",
                            "repeatability_range_deg",
                            "directional_difference_deg",
                        ),
                        self.metric_names,
                        ("单步最大偏差", "闭合差", "重复极差", "换向差"),
                    ):
                        name.setText(title)
                        item.setText(f"{result.values[key]:.3f}°")
                    self.detail.setText(
                        "相机实读" if not result.values["synthetic"] else "合成图像测角"
                    )
                self.refresh()
                self.render_view()
            self.bar.setValue(1000)
            self.notice(result.text)
        elif op in ("scale_demo", "scale_fit"):
            self.extra.show_model(result)
            self.refresh()
            self.notice(
                "已完成独立验证。演练系数不会写入实测配置。"
                if op == "scale_demo"
                else "请核对验证结果，手动点击启用后才生效。"
            )
        elif isinstance(result, Inspection):
            self.last = result
            self.display_result = True
            self.kind.setText("试拍完成 · 未转台")
            self.detail.setText("本次不计算体积")
            self.bar.setValue(1000)
            self.review.setText(
                "。".join(result.notes) or "两路均已提取。请检查线条是否连续、有无反射重影。"
            )
            self.notice(
                "    ".join(
                    f"{tag} {stats['points']} 点，饱和 {stats['saturated_fraction']*100:.1f}%"
                    for tag, stats in zip(("左路", "右路"), result.stats.values())
                )
            )
            self.refresh()
            self.render_view()
        elif isinstance(result, Result):
            self.last = result
            self.in_cloud = False
            self.cloud_view.set_points(result.cloud)
            r = result.report
            self.display_result = True
            warnings = r["warnings"]
            title = "模拟结果" if r["synthetic"] else "本次测量"
            if warnings:
                title += " · 需复核"
            self.kind.setText(title)
            self.detail.setText(f"单位 cm³    三法极差 {r['spread_pct']:.3f}%")
            for k, item in zip(("height_mm3", "slices_mm3", "mesh_mm3"), self.metrics):
                item.setText(f"{r[k]/1000:,.3f}")
            self.metrics[3].setText(f"{100*r['missing_fraction']:.3f}%")
            if warnings:
                detail = "。打开结果查看复核定位图。" if r.get("review_map") else ""
                self.review.setText("。".join(warnings) + detail)
                self.review.setStyleSheet("color:#aa4714")
            elif r.get("correction", {}).get("applied"):
                self.review.setText(
                    f"补偿后采用值 {r['display_cm3']:.3f} cm³ · 系数 {r['correction']['factor']:.7f}。上方保留原始值。"
                )
            elif "truth_mm3" in r:
                self.review.setText(
                    f"合成真值 {r['truth_mm3']/1000:.3f} cm³，主值误差 {r['errors_pct'][0]:.4f}%。"
                )
            else:
                info = r.get("channel_agreement", {})
                diff = (
                    f"双光中位高差 {info['bias_mm']:+.3f} mm  ·  "
                    if info.get("common_body_cells", 0) >= 48
                    else ""
                )
                self.review.setText(
                    diff + f"缺测体积上界 {r['missing_bound_cm3']:.3f} cm³，仅计未知格点。"
                )
            self.bar.setValue(1000)
            self.refresh()
            self.render_view()
            self.notice(
                f"{title}已保存 · {r['positions']} 个角度，{r['points']:,} 个点。点击“打开结果”查看高度场、点云和报告。"
            )
            if not r["pdf_available"]:
                self.notice("数值结果已保存，PDF 导出失败。请查看报告导出提示。", True)
        else:
            self.notice(str(result))
            if op in ("open", "exposure") and status["camera"]:
                self.exposure.setValue(round(status["exposure"]))
            if op in ("target_pdf", "scale_template"):
                self.notice("已生成 · " + str(result))
            if op in ("scale_off", "scale_on", "axis", "npz", "planes"):
                self.extra.reviewed = False
                self.refresh()
            if op in ("axis", "raw", "planes", "npz", "pose", "empty"):
                self.bar.setValue(1000)
            if op in ("axis", "npz"):
                self.mode.setCurrentIndex(0)
                if self.virtual:
                    self.format.setCurrentIndex(self.format.findData("npz"))
            if op == "open" and not self.port.currentData():
                self.submit("ports")
            if op == "raw":
                self.review.setText("本次仅保存原始图像，尚未计算体积。")

    def error(self, op, error, status):
        if self.closing:
            return
        if self.task and op != "preview":
            self.finish(status)
        else:
            self.status = status
            self.live = None
            self.protected.setChecked(False)
            self.refresh()
            self.render_view()
        if op in (
            "simulate",
            "raw",
            "measure",
            "replay",
            "inspect",
            "round_piece",
            "round_retry",
            "round_auto",
            "angle_target",
            "rotation",
        ):
            self.review.setText("本次未生成有效测量结果。")
            self.in_cloud = False
            self.cloud_view.set_points(None)
            self.render_view()
            self.refresh()
        if op == "scale_fit":
            self.extra.outcome.setText("验证未通过，当前模型未改变。")
        if op in ("jog", "rotation", "angle_target", "motor_status", "board", "diagnostics"):
            self.extra.debug.setText(error[:65])
            self.protected.setChecked(False)
        self.notice(error, True)

    def closeEvent(self, event):
        if self.worker.isRunning():
            self.closing = True
            self.timer.stop()
            self.worker.shutdown()
            self.notice("正在停止并释放设备…")
            event.ignore()
        else:
            event.accept()

    def worker_ended(self):
        if self.closing:
            self.close()

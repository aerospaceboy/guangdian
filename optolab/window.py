"""OptoLab desktop. One cancellable computation at a time, with no device adapters."""

from __future__ import annotations
from pathlib import Path
import os
import sys
from threading import Event
from time import monotonic

from PyQt5.QtCore import QSize, QThread, QTimer, pyqtSignal, QUrl
from PyQt5.QtGui import QFontDatabase, QFont
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QFrame,
    QWidget,
    QStackedWidget,
    QFileDialog,
    QProgressBar,
    QSizePolicy,
    QScrollArea,
)

from . import LAB_DIST, ROOT, VERSION
from .catalog import Catalog
from .pages import LibraryPage, PairPage
from .experiments import PrecisionPage, SignalPage, LogPage
from .widgets import label, row, layout, button, icon, STYLE, TEAL, RED

PAGES = [
    ("复测统计", "stats", "筛选同一工件的独立首测，查看离散程度与偏差"),
    ("高度对照", "pair", "比较同一工件的两次高度场，定位观测变化"),
    ("精度复算", "precision", "用同一圈数据复核光条端点、径向截面与轮廓体积"),
    ("光条诊断", "laser", "检查曝光、断续及各路饱和，仅读取已保存照片"),
    ("停机记录", "log", "解读 E6 任务记录，核查中断采集和异常提示"),
]


class Cancelled(RuntimeError):
    pass


class Job(QThread):
    step = pyqtSignal(str, int, int)

    def __init__(self, title, operation):
        super().__init__()
        self.title = title
        self.operation = operation
        self.interrupt = Event()
        self.output = None
        self.error = None
        self.since = monotonic()
        self.last = 0.0

    def check(self):
        if self.interrupt.is_set():
            raise Cancelled("已停止本次分析")

    def progress(self, text, i, n):
        self.check()
        now = monotonic()
        if n == 0 or i in (1, n) or now - self.last > 0.07:
            self.last = now
            self.step.emit(text, i, n)

    def run(self):
        try:
            self.check()
            self.output = self.operation(self.check, self.progress)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


def default_examples():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "演示数据"
    for folder in [ROOT / "build/lab1/examples", LAB_DIST / "OptoLab/演示数据"]:
        if folder.is_dir():
            return folder
    return ROOT / "build/lab1/examples"


class Window(QMainWindow):
    def __init__(self, examples=None, optics=None, folder=None):
        super().__init__()
        if os.name == "nt" and "Microsoft YaHei UI" not in QFontDatabase().families():
            fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
            for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
                if (fonts / name).is_file():
                    QFontDatabase.addApplicationFont(str(fonts / name))
        self.setFont(QFont("Microsoft YaHei UI", 10))
        self.examples = Path(examples or default_examples())
        self.optics = (
            Path(optics)
            if optics
            else (
                Path(sys.executable).parent / "双光扫描实验台.html"
                if getattr(sys, "frozen", False)
                else LAB_DIST / "双光扫描实验台.html"
            )
        )
        self.job = None
        self.catalog = None
        self.closing = False
        self.last_output = None
        self.ready_demo = False
        self.last_error = ""
        self.setMinimumSize(780, 530)
        room = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1340, room.width() - 40), min(845, room.height() - 64))
        self.setWindowTitle("光测实验室　·　OptoLab " + VERSION)
        self.setWindowIcon(icon("logo", TEAL, 38))
        self.setStyleSheet(STYLE)
        root = QWidget()
        root.setObjectName("root")
        root.setMinimumSize(1050, 680)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(root)
        self.setCentralWidget(scroll)
        top = layout(root, 0, 0, False)
        self.rail = QFrame()
        self.rail.setObjectName("rail")
        self.rail.setFixedWidth(196)
        menu = layout(self.rail, 14, 6)
        menu.addSpacing(8)
        mark = label()
        mark.setPixmap(icon("logo", "#55ebd2", 31).pixmap(31, 31))
        row(menu, 4, mark, label("光测实验室", "brand"), None)
        menu.addWidget(label("  OptoLab    /    " + VERSION, "sub"))
        menu.addSpacing(24)
        menu.addWidget(label("   分析工具", "railHead"))
        menu.addSpacing(4)
        self.nav = []
        for i, (name, key, _) in enumerate(PAGES):
            nav = button("   " + name, lambda j=i: self.navigate(j))
            nav.setIcon(icon(key))
            nav.setIconSize(QSize(18, 18))
            nav.setCheckable(True)
            self.nav.append(nav)
            menu.addWidget(nav)
        menu.addSpacing(17)
        menu.addWidget(label("   光学演示", "railHead"))
        menu.addSpacing(5)
        self.scene = button("   双光实验台", self.open_optics)
        self.scene.setIcon(icon("cube", "#68e5d4"))
        self.scene.setEnabled(self.optics.is_file())
        self.scene.setToolTip(
            "打开本机离线模型"
            if self.optics.is_file()
            else "未找到双光扫描实验台.html，请先构建离线网页"
        )
        menu.addWidget(self.scene)
        menu.addStretch()
        self.demo = button("   使用演示数据", self.samples)
        self.demo.setIcon(icon("refresh"))
        menu.addWidget(self.demo)
        menu.addSpacing(4)
        menu.addWidget(label("   本地分析　·　不连接设备", "sub"))
        menu.addSpacing(3)
        top.addWidget(self.rail)
        main = layout(gap=0)
        top.addLayout(main, 1)
        wrap = layout(gap=15)
        wrap.setContentsMargins(22, 18, 22, 17)
        main.addLayout(wrap, 1)
        self.title = label("", "h1")
        self.subtitle = label("", "sub")
        header = QWidget()
        hv = layout(header, 0, 2)
        hv.addWidget(self.title)
        hv.addWidget(self.subtitle)
        self.badge = label("未加载", "tag")
        self.badge.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.folder = button("打开测量目录", self.choose_folder, image="folder")
        self.again = button("", self.refresh, image="refresh")
        self.again.setToolTip("重新读取所选目录")
        row(wrap, (header, 1), self.badge, self.again, self.folder)
        self.tabs = QStackedWidget()
        wrap.addWidget(self.tabs, 1)
        self.stats = LibraryPage(self)
        self.pair = PairPage(self)
        self.precision = PrecisionPage(self)
        self.signal = SignalPage(self)
        self.log = LogPage(self)
        for pg in (self.stats, self.pair, self.precision, self.signal, self.log):
            self.tabs.addWidget(pg)
        foot = QFrame()
        foot.setObjectName("foot")
        footer = layout(foot, 0, 10, False)
        footer.setContentsMargins(22, 7, 20, 7)
        self.status = label("", "sub")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(132)
        self.bar.hide()
        self.stop = button("停止", self.cancel)
        self.stop.hide()
        self.show_result = button("打开导出目录", self.results)
        self.show_result.hide()
        self.surface = button("三维复核", self.open_surface, primary=True, image="cube")
        self.surface.hide()
        self.mode = label("原始文件只读", "sub")
        footer.addWidget(self.status, 1)
        footer.addWidget(self.bar)
        footer.addWidget(self.stop)
        footer.addWidget(self.surface)
        footer.addWidget(self.show_result)
        footer.addWidget(self.mode)
        foot.setMinimumHeight(47)
        main.addWidget(foot)
        self.navigate(0)
        self.demo.setEnabled(self.examples.is_dir())
        self.signal.demo.setEnabled((self.examples / "曝光测试").is_dir())
        if folder is not None:
            self.apply_catalog(Catalog.open(folder))
        elif self.examples.is_dir():
            self.apply_catalog(Catalog.open(self.examples))
        else:
            self.apply_catalog(Catalog(self.examples, [], []))

    def navigate(self, i, automatic=True):
        if self.job:
            return
        for j, b in enumerate(self.nav):
            b.setChecked(j == i)
        self.tabs.setCurrentIndex(i)
        self.title.setText(PAGES[i][0])
        self.subtitle.setText(PAGES[i][2])
        self.message(PAGES[i][2])
        if (
            automatic
            and i == 1
            and self.ready_demo
            and self.pair.data is None
            and self.pair.auto.isEnabled()
        ):
            self.pair.start("auto")
        if automatic and i == 3 and not self.signal.rows and self.ready_demo:
            self.signal.simulate()

    def safe(self, fn):
        try:
            fn()
        except Exception as exc:
            self.message(str(exc), True)

    def open_optics(self):
        self.safe(lambda: self.open_path(self.optics))

    def open_surface(self):
        if self.last_output:
            self.safe(lambda: self.open_path(self.last_output / "三维复核.html"))

    def open_path(self, path):
        if not path.exists() or not QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(path.resolve()))
        ):
            raise OSError("无法打开文件，请检查位置及默认应用 · " + path.name)

    def message(self, text, error=False):
        self.status.setStyleSheet("color:" + (RED if error else TEAL))
        self.status.setText(text if len(text) < 102 else text[:100] + "…")
        self.status.setToolTip(text)
        if error:
            self.last_error = text

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择保存报告的工件目录或整批测量目录")
        if folder:
            self.load(folder)

    def samples(self):
        self.load(self.examples)

    def refresh(self):
        if self.catalog and self.catalog.root.is_dir():
            self.load(self.catalog.root)
        else:
            self.choose_folder()

    def load(self, root):
        self.run(
            "索引测量报告",
            lambda check, progress: Catalog.open(root, check=check),
            self.apply_catalog,
        )

    def apply_catalog(self, catalog):
        self.catalog = catalog
        self.last_output = None
        self.show_result.hide()
        self.surface.hide()
        self.ready_demo = catalog.root == self.examples.resolve() and bool(catalog.records)
        self.stats.show_catalog(catalog)
        self.pair.show_catalog(catalog)
        self.log.show_catalog(catalog)
        self.precision.unload()
        self.precision.set_scans(catalog.scans)
        self.signal.unload()
        if self.ready_demo:
            self.log.example()
        self.badge.setText(
            "目录 · 演示" if self.ready_demo else "本地目录" if catalog.root.is_dir() else "未加载"
        )
        self.badge.setToolTip(str(catalog.root))
        self.again.setEnabled(catalog.root.is_dir())
        n = len(catalog.records)
        pending = len(catalog.scans)
        if not n and pending:
            self.navigate(2)
            self.message(f"找到 {pending} 份工件扫描，选择一圈后点击复算。")
            return
        if self.tabs.currentIndex() != 0:
            self.navigate(0)
        self.message(
            (
                (
                    f"已读取 {n} 份报告，{pending} 圈扫描，{len(catalog.problems)} 条异常记录　·　"
                    + str(catalog.root)
                )
                if n
                else "没有测量报告。请选择含 report.json 的结果目录，或单独打开照片与扫描清单。"
            ),
            not n,
        )

    def pick_export(self):
        return QFileDialog.getExistingDirectory(self, "选择父目录，将新建独立的实验文件夹")

    def results(self):
        if self.last_output:
            self.safe(lambda: self.open_path(self.last_output))

    def export_job(self, action):
        def done(path):
            self.last_output = path
            self.surface.setVisible((path / "三维复核.html").is_file())
            self.surface.setToolTip(str(path / "三维复核.html"))
            self.show_result.setToolTip(str(path))
            self.show_result.show()
            self.message("已保存至 " + str(path))

        self.run("保存独立实验报告", lambda *_: action(), done, can_cancel=False)

    def update_progress(self, text, i, n):
        if not self.job or self.job.interrupt.is_set():
            return
        self.bar.setRange(0, n)
        if n:
            self.bar.setValue(i)
        self.message(
            text + (f"　{i} / {n}" if n else "") + f"　·　{monotonic()-self.job.since:.1f} s"
        )

    def run(self, title, operation, success, *, on_error=None, can_cancel=True):
        if self.job or self.closing:
            return
        self.last_error = ""
        self.can_cancel = can_cancel
        self.done = success
        self.problem = on_error
        self.bar.show()
        self.bar.setRange(0, 0)
        self.stop.setVisible(can_cancel)
        self.stop.setEnabled(True)
        self.job = Job(title, operation)
        self.job.step.connect(self.update_progress)
        self.job.finished.connect(self.finish)
        self.message(title + "…")
        self.busy(True)
        self.job.start()

    def busy(self, value):
        for q in (self.tabs, self.rail, self.folder, self.again, self.show_result, self.surface):
            q.setEnabled(not value)

    def cancel(self):
        if self.job and self.can_cancel:
            self.stop.setEnabled(False)
            self.job.interrupt.set()
            self.message("正在完成当前小段并停止…")

    def finish(self):
        job = self.job
        if job is None:
            return
        job.wait()
        self.job = None
        self.busy(False)
        self.bar.hide()
        self.stop.hide()
        if job.interrupt.is_set() or job.error:
            message = "已停止，本次结果未发布" if job.interrupt.is_set() else job.error
            self.message(message, True)
            if self.problem:
                self.problem(message)
        elif not self.closing:
            self.safe(lambda: self.done(job.output))
        job.deleteLater()
        if self.closing:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, e):
        if self.job:
            self.closing = True
            self.cancel()
            e.ignore()
        else:
            e.accept()

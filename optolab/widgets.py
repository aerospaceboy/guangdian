"""Local widgets for the independent inspection application."""

from __future__ import annotations
import math
import numpy as np
from PyQt5.QtCore import Qt, QRectF, QPointF, pyqtSignal
from PyQt5.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QLinearGradient,
    QImage,
    QPixmap,
    QIcon,
)
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import (
    QLabel,
    QFrame,
    QWidget,
    QPushButton,
    QHBoxLayout,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QSizePolicy,
    QComboBox,
    QDoubleSpinBox,
)

TEAL = "#066f68"
INK = "#163342"
SUB = "#5b7280"
AMBER = "#a05713"
RED = "#ad3957"
BLUE = "#325d96"
STYLE = """
* {font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI";font-size:13px;color:#193645}
QWidget#root,QStackedWidget{background:#f2f6f7}
QFrame#rail{background:#102c3a;border:0}
QFrame#rail QLabel{color:#f5fbff;background:transparent}
QFrame#rail QLabel#sub{color:#a0bac5}
QFrame#rail QLabel#railHead{color:#86a7b6;font-size:12px;font-weight:600}
QFrame#rail QPushButton{background:transparent;color:#d8e6ed;border:0;text-align:left;padding:11px 13px;border-radius:8px;font-size:14px}
QFrame#rail QPushButton:hover{background:#203f4c}
QFrame#rail QPushButton:checked{background:#146862;color:#fff;font-weight:600}
QFrame#rail QPushButton:disabled{color:#829aa6}
QFrame#card{background:white;border:1px solid #dce6e9;border-radius:12px}
QFrame#foot{background:#fff;border-top:1px solid #dce6e9}
QLabel{background:transparent}
QLabel#brand{font-size:18px;font-weight:700}
QLabel#h1{font-size:23px;font-weight:700;color:#102f40}
QLabel#h2{font-size:15px;font-weight:650}
QLabel#sub{font-size:12px;color:#647c89}
QLabel#muted{color:#647c89}
QLabel#tag{font-size:12px;color:#007063;padding:5px 10px;border-radius:6px;background:#e3f4ef}
QLabel#caution{background:#fff0dc;color:#934f10;border-radius:6px;font-size:12px;padding:5px 9px}
QLabel#value{font-size:24px;color:#173646;font-weight:650;font-family:"Segoe UI","Microsoft YaHei"}
QLabel#lead{font-size:26px;color:#006e63;font-weight:650;font-family:"Segoe UI","Microsoft YaHei"}
QLabel#mini{font-size:17px;color:#173646;font-weight:600;font-family:"Segoe UI","Microsoft YaHei"}
QPushButton,QComboBox,QLineEdit,QDoubleSpinBox{min-height:31px;border:1px solid #cddce1;background:#fff;border-radius:7px;padding:1px 10px}
QPushButton{font-weight:500}
QPushButton:hover,QComboBox:hover{background:#eef9f6;border-color:#89b9b3}
QPushButton:checked{background:#e0f3ee;color:#00675f;border-color:#9acfc2;font-weight:600}
QPushButton#primary{background:#08786e;color:white;border-color:#08786e;font-weight:600}
QPushButton#primary:hover{background:#08655d}
QPushButton:disabled,QPushButton#primary:disabled,QComboBox:disabled,QDoubleSpinBox:disabled{background:#edf2f4;color:#9eafb6;border-color:#dbe4e7}
QLineEdit:focus,QDoubleSpinBox:focus,QComboBox:focus,QPushButton:focus{border-color:#2e978c}
QComboBox{padding-right:20px}
QComboBox::drop-down{border:none;background:transparent;width:22px}
QComboBox::down-arrow{image:none;width:0px;height:0px}
QComboBox QAbstractItemView{background:white;selection-background-color:#d9f1ed;selection-color:#12675d;outline:none}
QTableWidget{background:white;border:none;gridline-color:#e0e9ec;outline:none;selection-color:#104c48;selection-background-color:#e6f4f1;alternate-background-color:#f8fbfc}
QTableView::item{padding:0 6px;border-bottom:1px solid #eef2f4}
QTableView::item:selected{color:#064738;background:#dbf2ec}
QHeaderView::section{background:#edf3f5;color:#4d6571;border:0;padding:6px 7px;font-size:12px;font-weight:600}
QScrollBar:vertical{width:11px;background:#f3f7f8}
QScrollBar::handle:vertical{background:#c4d4d9;border-radius:4px;min-height:34px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px}
QProgressBar{border:0;background:#dfeeed;color:#004a44;border-radius:3px;max-height:6px}
QProgressBar::chunk{background:#159884;border-radius:3px}
QToolTip{background:#112f3d;color:white;padding:6px;border:0}
"""
ICONS = {
    "stats": "M4 19H21 M5 15L10 10L14 13L21 5 M16 5H21V10",
    "pair": "M3 5H14V16H3Z M10 16V20H21V9H14 M7 10H10 M17 13V16",
    "precision": "M12 2V6M12 18V22M2 12H6M18 12H22 M4 12A8 8 0 1 0 20 12A8 8 0 1 0 4 12 M10 12A2 2 0 1 0 14 12A2 2 0 1 0 10 12",
    "laser": "M2 14H6L9 5L13 20L16 9L18 14H22",
    "log": "M5 3H19V21H5Z M9 8H15M9 12H15M9 16H12",
    "cube": "M12 2L22 8V17L12 22L2 17V8Z M2 8L12 13L22 8M12 13V22",
    "swap": "M3 8H21L16 3 M21 16H3L8 21",
    "folder": "M2 6H10L12 8H22V20H2Z M2 6V4H9L11 6",
    "refresh": "M20 6V11H15 M19.5 10A8 8 0 1 0 19 16",
    "out": "M12 3V15 M7 10L12 15L17 10 M3 16V21H21V16",
    "logo": "M2 5L12 17L22 5 M12 2V12 M7 14C-1 15 -1 21 12 21C25 21 25 15 17 14",
}


def icon(k, color="#d7e9ee", size=19):
    path = ICONS[k]
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><path d="{path}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    render = QSvgRenderer(svg.encode())
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    render.render(p)
    p.end()
    pix.setDevicePixelRatio(2.0)
    return QIcon(pix)


def label(text="", role="", wrap=False):
    q = QLabel(str(text))
    q.setTextFormat(Qt.PlainText)
    if role:
        q.setObjectName(role)
    q.setWordWrap(wrap)
    return q


def button(caption, action, *, primary=False, image=None):
    b = QPushButton(caption)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: action())
    if primary:
        b.setObjectName("primary")
    if image:
        b.setIcon(icon(image, "white" if primary else TEAL, 16))
    return b


def layout(parent=None, padding=0, gap=10, vertical=True):
    q = (QVBoxLayout if vertical else QHBoxLayout)(parent)
    q.setContentsMargins(padding, padding, padding, padding)
    q.setSpacing(gap)
    return q


def row(parent, *parts, gap=8):
    r = layout(gap=gap, vertical=False)
    for item in parts:
        if item is None:
            r.addStretch()
        elif isinstance(item, tuple):
            r.addWidget(*item)
        elif isinstance(item, int):
            r.addSpacing(item)
        else:
            r.addWidget(item)
    parent.addLayout(r)
    return r


def card(padding=16, gap=9):
    f = QFrame()
    f.setObjectName("card")
    return f, layout(f, padding, gap)


class Metric(QFrame):
    def __init__(self, name, lead=False):
        super().__init__()
        self.setObjectName("card")
        box = layout(self, 14, 2)
        self.title = label(name, "sub")
        self.value = label("—", "lead" if lead else "value")
        box.addWidget(self.title)
        box.addWidget(self.value)
        self.setMinimumWidth(100)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumHeight(83)

    def set(self, text):
        self.value.setText(str(text))
        self.value.setToolTip(str(text))


def metrics(parent, *titles):
    items = [Metric(t, i == 0) for i, t in enumerate(titles)]
    row(parent, *[(v, 1) for v in items], gap=12)
    return items


def populate(items, values):
    for item, v in zip(items, values):
        item.set(v)


def spin(lo=0, hi=10000, step=0.1, digits=2, value=0):
    q = QDoubleSpinBox()
    q.setButtonSymbols(QDoubleSpinBox.NoButtons)
    q.setRange(lo, hi)
    q.setDecimals(digits)
    q.setSingleStep(step)
    q.setValue(value)
    q.setKeyboardTracking(False)
    return q


class Choice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setPen(
            QPen(
                QColor("#52717c" if self.isEnabled() else "#b2c6cb"),
                1.6,
                Qt.SolidLine,
                Qt.RoundCap,
                Qt.RoundJoin,
            )
        )
        x = self.width() - 14
        y = self.height() * 0.5
        g.drawLine(QPointF(x - 3.5, y - 1.5), QPointF(x, y + 2))
        g.drawLine(QPointF(x, y + 2), QPointF(x + 3.5, y - 1.5))
        g.end()


def combo(options=()):
    q = Choice()
    q.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    q.setMinimumContentsLength(4)
    for value, title in options:
        q.addItem(title, value)
    return q


def table(headers, widths, *, height=37):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(height)
    h = t.horizontalHeader()
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    for i, w in enumerate(widths):
        if w:
            h.setSectionResizeMode(i, QHeaderView.Fixed)
            t.setColumnWidth(i, w)
        else:
            h.setSectionResizeMode(i, QHeaderView.Stretch)
    t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    return t


def cell(t, i, j, text, *, color=None, tip=None, check=None):
    q = QTableWidgetItem(str(text))
    q.setToolTip(str(tip or text))
    if color:
        q.setForeground(QColor(color))
    if check is not None:
        q.setFlags(q.flags() | Qt.ItemIsUserCheckable)
        q.setCheckState(Qt.Checked if check else Qt.Unchecked)
    t.setItem(i, j, q)
    return q


class Trend(QWidget):
    """Measured values and optional external reference in cm³."""

    picked = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.values = []
        self.reference = None
        self.names = []
        self.sources = []
        self.setMouseTracking(True)
        self.setMinimumHeight(116)
        self.setCursor(Qt.CrossCursor)
        self.poslist = []
        self.hot = -1

    def setdata(self, records, series):
        self.sources = list(series.counted)
        self.values = [records[i].value for i in self.sources]
        self.names = [records[i].title for i in self.sources]
        self.reference = series.reference
        self.hot = -1
        self.update()

    def mouseMoveEvent(self, e):
        if not self.poslist:
            return
        idx = min(range(len(self.poslist)), key=lambda i: abs(self.poslist[i].x() - e.x()))
        self.hot = idx
        self.setToolTip(f"{self.names[idx]}   {self.values[idx]:.6f} cm³")
        self.update()

    def leaveEvent(self, e):
        self.hot = -1
        self.update()

    def mousePressEvent(self, e):
        if 0 <= self.hot < len(self.sources):
            self.picked.emit(self.sources[self.hot])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.poslist = []
        if not self.values:
            p.setPen(QColor(SUB))
            p.drawText(self.rect(), Qt.AlignCenter, "选中同一工件的独立首测后显示趋势")
            return
        vals = self.values
        lo, hi = min(vals), max(vals)
        if self.reference is not None:
            lo = min(lo, self.reference)
            hi = max(hi, self.reference)
        gap = max((hi - lo) * 0.20, 0.015)
        lo -= gap
        hi += gap
        left, right, top, bottom = 78, self.width() - 26, 12, self.height() - 24
        y = lambda v: top + (bottom - top) * (hi - v) / (hi - lo)
        p.setFont(QFont("Segoe UI", 9))
        for j in range(4):
            val = lo + (hi - lo) * j / 3
            at = y(val)
            p.setPen(QPen(QColor("#e2ebee"), 1))
            p.drawLine(QPointF(left, at), QPointF(right, at))
            p.setPen(QColor(SUB))
            p.drawText(
                QRectF(0, at - 10, left - 10, 20), Qt.AlignVCenter | Qt.AlignRight, f"{val:.3f}"
            )
        dx = (right - left) / max(len(vals) - 1, 1)
        points = [
            QPointF(left + i * dx if len(vals) > 1 else (right + left) / 2, y(v))
            for i, v in enumerate(vals)
        ]
        self.poslist = points
        path = QPainterPath()
        path.moveTo(points[0])
        for q in points[1:]:
            path.lineTo(q)
        if len(vals) > 1:
            gradient = QLinearGradient(0, top, 0, bottom)
            gradient.setColorAt(0, QColor(20, 155, 137, 46))
            gradient.setColorAt(1, QColor(20, 155, 137, 3))
            area = QPainterPath(path)
            area.lineTo(right, bottom)
            area.lineTo(left, bottom)
            area.closeSubpath()
            p.fillPath(area, gradient)
        for value, color in [(sum(vals) / len(vals), "#608bbc"), (self.reference, "#df8b34")]:
            if value is not None:
                p.setPen(QPen(QColor(color), 1.35, Qt.DashLine))
                p.drawLine(QPointF(left, y(value)), QPointF(right, y(value)))
        p.setPen(QPen(QColor("#02887a"), 2.25))
        p.drawPath(path)
        for i, q in enumerate(points):
            if dx > 9 or i == self.hot:
                p.setBrush(QColor("#07877d"))
                p.setPen(QPen(QColor("white"), 1.7))
                size = 6 if i == self.hot else 4.8
                p.drawEllipse(q, size, size)
            p.setPen(QColor(SUB))
            if i % max(1, math.ceil(42 / max(0.01, dx))) == 0:
                p.drawText(QRectF(q.x() - 24, bottom + 3, 48, 21), Qt.AlignCenter, str(i + 1))
            if dx > 100 or self.hot == i:
                p.setPen(QColor(TEAL))
                p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
                x = np.clip(q.x() - 43, left - 18, right - 65)
                rect = QRectF(float(x), q.y() - 21 if q.y() > 24 else q.y() + 6, 86, 18)
                p.fillRect(rect, QColor(255, 255, 255, 211))
                p.drawText(rect, Qt.AlignCenter, f"{vals[i]:.4f}")
                p.setFont(QFont("Segoe UI", 9))
        p.end()


class Canvas(QWidget):
    """Pixel accurate for image and height views. Zoom at cursor without resampling the input."""

    hover = pyqtSignal(int, int)
    reset = pyqtSignal()

    def __init__(self, message=""):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(200, 170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.bitmap = None
        self.msg = message
        self.magnify = 1.0
        self.offset = QPointF()
        self.hold = None
        self.cross = None
        self.setCursor(Qt.CrossCursor)

    def set_array(self, bgr=None, reset=True):
        if bgr is None:
            self.bitmap = None
        else:
            bgr = np.ascontiguousarray(bgr)
            if bgr.ndim == 2:
                im = QImage(
                    bgr.data, bgr.shape[1], bgr.shape[0], bgr.strides[0], QImage.Format_Grayscale8
                )
            else:
                im = QImage(
                    bgr.data, bgr.shape[1], bgr.shape[0], bgr.strides[0], QImage.Format_BGR888
                )
            self.bitmap = im.copy()
        if reset:
            self.fit()
        self.update()

    def fit(self):
        self.magnify = 1.0
        self.offset = QPointF()
        self.cross = None
        self.update()

    def focus_bounds(self, x0, y0, x1, y1, margin=0.82):
        if self.bitmap is None or x1 <= x0 or y1 <= y0:
            return
        iw, ih = self.bitmap.width(), self.bitmap.height()
        scale = min(self.width() / iw, self.height() / ih)
        if scale <= 0:
            return
        close = margin * min(self.width() / (x1 - x0), self.height() / (y1 - y0))
        self.magnify = min(10.0, max(1.0, close / scale))
        self.offset = QPointF(iw - x0 - x1, ih - y0 - y1) * (0.5 * self.magnify * scale)
        self._limit()
        self.update()

    def fit_surface(self, values):
        mask = (values > 0.4) & np.isfinite(values)
        y = np.flatnonzero(mask.any(1))
        x = np.flatnonzero(mask.any(0))
        if len(y) and len(x):
            self.focus_bounds(x[0], len(values) - 1 - y[-1], x[-1] + 1, len(values) - y[0])

    def dest(self):
        if self.bitmap is None:
            return QRectF()
        iw, ih = self.bitmap.width(), self.bitmap.height()
        rho = min(self.width() / iw, self.height() / ih) * self.magnify
        return QRectF(
            (self.width() - iw * rho) * 0.5 + self.offset.x(),
            (self.height() - ih * rho) * 0.5 + self.offset.y(),
            iw * rho,
            ih * rho,
        )

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#132536"))
        if self.bitmap is None:
            p.setPen(QColor("#b4c8d5"))
            p.drawText(
                self.rect().adjusted(24, 12, -24, -12), Qt.AlignCenter | Qt.TextWordWrap, self.msg
            )
        else:
            r = self.dest()
            p.drawImage(r, self.bitmap)
            if self.cross is not None:
                p.setPen(QPen(QColor(255, 255, 255, 206), 1, Qt.DashLine))
                p.drawLine(self.cross.x(), 0, self.cross.x(), self.height())
                p.drawLine(0, self.cross.y(), self.width(), self.cross.y())
                p.setPen(QPen(QColor("#102b3b"), 1.4))
                p.drawEllipse(self.cross, 4, 4)
        p.end()

    def _limit(self):
        r = self.dest()
        for dim, x in [(r.width(), True), (r.height(), False)]:
            limit = max(0, (dim - (self.width() if x else self.height())) / 2)
            value = self.offset.x() if x else self.offset.y()
            (self.offset.setX if x else self.offset.setY)(max(-limit, min(limit, value)))

    def mouseMoveEvent(self, e):
        if self.bitmap is None:
            return
        if self.hold is not None:
            self.offset += e.pos() - self.hold
            self.hold = e.pos()
            self._limit()
            self.update()
            return
        r = self.dest()
        if not r.contains(QPointF(e.pos())):
            self.cross = None
            self.update()
            return
        i = int((e.x() - r.left()) * self.bitmap.width() / r.width())
        j = int((e.y() - r.top()) * self.bitmap.height() / r.height())
        if 0 <= i < self.bitmap.width() and 0 <= j < self.bitmap.height():
            self.cross = e.pos()
            self.hover.emit(i, j)
            self.update()

    def leaveEvent(self, e):
        self.cross = None
        self.update()
        self.reset.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.bitmap is not None:
            self.hold = e.pos()
            self.cross = None
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        self.hold = None
        self.setCursor(Qt.CrossCursor)

    def mouseDoubleClickEvent(self, e):
        self.hold = None
        self.fit()
        self.reset.emit()

    def wheelEvent(self, e):
        if not self.bitmap:
            return
        old = self.magnify
        self.magnify = float(np.clip(old * 1.25 ** (e.angleDelta().y() / 120.0), 1.0, 24.0))
        anchor = QPointF(e.pos()) - QPointF(self.width() / 2, self.height() / 2)
        self.offset = anchor + (self.offset - anchor) * (self.magnify / old)
        self._limit()
        self.cross = None
        self.update()
        e.accept()

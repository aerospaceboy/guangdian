"""CPU point viewer. Requires neither a GPU nor a network/browser service."""

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPainter
from PyQt5.QtWidgets import QWidget
from opto3d.station.cloud import render_cloud


class CloudView(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(128)
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.points = None
        self.drag = None
        self.image = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        self.reset()

    def reset(self):
        self.yaw = -28.0
        self.pitch = 37.0
        self.zoom = 1.0
        self.schedule()

    def schedule(self):
        if self.isVisible() and not self.timer.isActive():
            self.timer.start(22)

    def set_points(self, points):
        self.points = points
        if points is None:
            self.image = None
            self.update()
        self.schedule()

    def showEvent(self, event):
        self.schedule()

    def resizeEvent(self, event):
        self.schedule()

    def redraw(self):
        if self.points is None or not self.isVisible():
            return
        w, h = self.width(), self.height()
        scale = min(1, 1280 / max(w, h, 1))
        img = render_cloud(
            self.points,
            max(32, int(w * scale)),
            max(32, int(h * scale)),
            self.yaw,
            self.pitch,
            self.zoom,
        )
        self.image = QImage(
            img.data, img.shape[1], img.shape[0], img.strides[0], QImage.Format_BGR888
        ).copy()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        if self.image:
            p.drawImage(self.rect(), self.image)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag = event.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None and event.buttons() & Qt.LeftButton:
            delta = event.pos() - self.drag
            self.drag = event.pos()
            self.yaw = (self.yaw - 0.5 * delta.x()) % 360
            self.pitch = min(90.0, max(-85.0, self.pitch + 0.5 * delta.y()))
            self.schedule()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        self.reset()

    def wheelEvent(self, event):
        self.zoom = min(7.0, max(0.35, self.zoom * 1.13 ** (event.angleDelta().y() / 120)))
        self.schedule()
        event.accept()

    def keyPressEvent(self, event):
        k = event.key()
        if k == Qt.Key_Home:
            self.reset()
        elif k == Qt.Key_Left:
            self.yaw -= 8
        elif k == Qt.Key_Right:
            self.yaw += 8
        elif k == Qt.Key_Up:
            self.pitch = min(90, self.pitch + 5)
        elif k == Qt.Key_Down:
            self.pitch = max(-85, self.pitch - 5)
        else:
            return super().keyPressEvent(event)
        self.schedule()

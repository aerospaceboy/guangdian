"""Shared presentation helpers."""

from PyQt5.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)
from PyQt5.QtCore import Qt


def label(text="", style="", wrap=False):
    l = QLabel(text)
    l.setTextFormat(Qt.PlainText)
    l.setObjectName(style)
    if wrap:
        l.setWordWrap(True)
        l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return l


def block(layout, pad=0, gap=9):
    layout.setContentsMargins(pad, pad, pad, pad)
    layout.setSpacing(gap)
    return layout


def card():
    box = QFrame()
    box.setObjectName("sheet")
    return box, block(QVBoxLayout(box), 16)


def line(layout, *fields):
    row = block(QHBoxLayout(), gap=9)
    for w in fields:
        if w is None:
            row.addStretch()
        elif isinstance(w, tuple):
            row.addWidget(w[0], w[1])
        else:
            row.addWidget(w)
    layout.addLayout(row)
    return row


def button(text, callback, style=""):
    b = QPushButton(text)
    b.setObjectName(style)
    b.clicked.connect(lambda: callback())
    return b


def choice(mapping):
    c = QComboBox()
    for key, title in mapping.items():
        c.addItem(title, key)
    return c

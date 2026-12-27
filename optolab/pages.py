"""Independent repeats and rigid comparisons, backed by immutable imported files."""

from __future__ import annotations

from pathlib import Path
import numpy as np

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QFileDialog, QLineEdit, QSizePolicy

from .alignment import load_sheet, compare, register, Pose, check_pair
from .catalog import CASE_NAMES, summarize, resolve_selection, read_json
from .reports import fmt, save_series, save_difference, difference_image
from .widgets import (
    layout,
    row,
    label,
    button,
    card,
    metrics,
    populate,
    combo,
    spin,
    table,
    cell,
    Canvas,
    Trend,
    SUB,
    TEAL,
    INK,
    AMBER,
    BLUE,
)


class LibraryPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.editing = False
        outer = layout(self, gap=12)
        self.group = combo()
        self.group.setMinimumWidth(126)
        self.group.currentIndexChanged.connect(self.filter_group)
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        self.name.setPlaceholderText("输入工件名称")
        self.name.setMinimumWidth(90)
        self.reference = spin(0, 1000000.0, 0.01, 6)
        self.reference.setSpecialValueText("未设置")
        self.reference.setFixedWidth(142)
        self.reference.valueChanged.connect(self.update_series)
        self.save = button("导出本组", self.export, primary=True, image="out")
        self.restore = button("载入分组", self.open_plan)
        row(
            outer,
            self.group,
            label("组名", "sub"),
            (self.name, 1),
            label("参考体积 / cm³", "sub"),
            self.reference,
            self.restore,
            self.save,
        )
        self.meters = metrics(
            outer,
            "平均体积   /   cm³",
            "独立首测   /   已选",
            "样本标准差   /   cm³",
            "平均相对偏差",
        )
        graph, stack = card(15, 5)
        self.trend = Trend()
        self.trend.picked.connect(self.find_row)
        self.legend = label("", "sub")
        row(stack, label("复测趋势", "h2"), label("cm³", "sub"), None, self.legend)
        stack.addWidget(self.trend, 1)
        self.explanation = label("", "sub", True)
        stack.addWidget(self.explanation)
        outer.addWidget(graph, 4)
        box, b = card(14, 8)
        self.all = button("全选", lambda: self.choose_all(True))
        self.clear = button("清空选择", lambda: self.choose_all(False))
        self.remark = label("", "sub")
        self.compare = button("对照选中两次", self.open_pair)
        row(b, label("测量明细", "h2"), self.remark, None, self.all, self.clear, self.compare)
        self.grid = table(
            ["选", "记录", "来源", "原始 / cm³", "分层 / cm³", "网格 / cm³", "缺测率", "统计状态"],
            [40, 0, 64, 106, 106, 106, 82, 127],
            height=34,
        )
        self.grid.itemChanged.connect(self.update_series)
        self.grid.cellDoubleClicked.connect(self.toggle_row)
        b.addWidget(self.grid, 1)
        self.note = label("", "sub", True)
        b.addWidget(self.note)
        outer.addWidget(box, 6)
        self.indices = []
        self.catalog = None
        self.series = None

    def show_catalog(self, catalog):
        self.catalog = catalog
        self.group.blockSignals(True)
        self.group.clear()
        keys = list(dict.fromkeys(r.case for r in catalog.records if r.case))
        self.group.addItem("全部记录", "")
        for case in keys:
            self.group.addItem(CASE_NAMES.get(case, case), case)
        if keys and all(r.synthetic for r in catalog.records):
            self.group.setCurrentIndex(1)
        self.group.blockSignals(False)
        self.filter_group()

    def filter_group(self, *_):
        if self.catalog is None:
            return
        key = self.group.currentData()
        self.indices = [i for i, r in enumerate(self.catalog.records) if not key or r.case == key]
        self.editing = True
        self.name.setText(CASE_NAMES.get(key, key or ""))
        self.grid.setRowCount(0)
        self.grid.setRowCount(len(self.indices))
        listed = [self.catalog.records[k] for k in self.indices]
        known = {q.truth for q in listed}
        self.reference.setValue(
            next(iter(known)) if len(known) == 1 and None not in known and key else 0.0
        )
        for i, r in enumerate(listed):
            cell(self.grid, i, 0, "", check=bool(key and r.synthetic))
            detail = f"{r.folder}\n{r.version} · " + ("可对照高度" if r.has_grid else "仅有报告")
            cell(
                self.grid,
                i,
                1,
                r.title.replace("_", "  ·  ") if r.synthetic else r.title,
                tip=detail,
            )
            cell(self.grid, i, 2, r.origin, color=TEAL if r.origin == "实采" else BLUE)
            for j, v in enumerate(r.volumes):
                cell(self.grid, i, j + 3, fmt(v, 4), color=TEAL if j == 0 else INK)
            cell(self.grid, i, 6, fmt(r.missing, 3) + "%", color=AMBER if r.missing else SUB)
        self.editing = False
        self.update_series()

    def choose_all(self, yes):
        self.editing = True
        for i in range(self.grid.rowCount()):
            self.grid.item(i, 0).setCheckState(Qt.Checked if yes else Qt.Unchecked)
        self.editing = False
        self.update_series()

    def toggle_row(self, i, j):
        if j and self.grid.item(i, 0):
            it = self.grid.item(i, 0)
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def find_row(self, i):
        if i in self.indices:
            j = self.indices.index(i)
            self.grid.selectRow(j)
            self.grid.scrollToItem(self.grid.item(j, 1))

    def update_series(self, *_):
        if self.editing or self.catalog is None:
            return
        self.editing = True
        try:
            checked = [
                k
                for i, k in enumerate(self.indices)
                if self.grid.item(i, 0).checkState() == Qt.Checked
            ]
            s = summarize(self.catalog.records, checked, self.reference.value() or None)
            self.series = s
            populate(
                self.meters,
                [
                    fmt(s.mean, 4),
                    f"{len(s.counted)} / {len(checked)}",
                    fmt(s.deviation, 5),
                    fmt(s.bias_pct, 4, True) + "%" if s.bias_pct is not None else "—",
                ],
            )
            for i, k in enumerate(self.indices):
                r = self.catalog.records[k]
                reason = s.excluded.get(k) or (
                    "计入" if k in s.counted else "、".join(r.reasons) or "未选择"
                )
                detail = "\n".join((reason, *r.warnings))
                cell(
                    self.grid,
                    i,
                    7,
                    reason,
                    color=TEAL if reason == "计入" else AMBER if k in s.excluded else SUB,
                    tip=detail,
                )
            self.legend.setText(
                "实线为首测　蓝虚线为均值" + ("　橙虚线为参考体积" if s.reference else "")
            )
            self.remark.setText(f"共 {len(self.indices)} 份　·　勾选同一工件")
            self.trend.setdata(self.catalog.records, s)
            self.explanation.setText(
                s.note
                + (
                    f"　·　极差 {s.span:.4f} cm³　·　变异系数 {s.cv_pct:.4f}%"
                    + (f"　·　均方根误差 {s.rmse:.5f} cm³" if s.rmse is not None else "")
                    if s.span is not None
                    else ""
                )
            )
            self.compare.setEnabled(
                len(checked) == 2 and all(self.catalog.records[k].has_grid for k in checked)
            )
            self.save.setEnabled(bool(s.chosen))
            warn = len(self.catalog.problems)
            self.note.setText(
                (f"{warn} 份异常记录见停机页。 " if warn else "")
                + "双击切换勾选。复测采用未补偿主值，复算和告警记录不重复计入。"
            )
        finally:
            self.editing = False

    def open_pair(self):
        if self.series and len(self.series.chosen) == 2:
            self.w.pair.set_pair(*self.series.chosen)
            self.w.navigate(1, automatic=False)
            self.w.pair.start("auto")

    def export(self):
        if not self.name.text().strip():
            self.w.message("请填写本组工件名称，确认只统计同一工件。", True)
            self.name.setFocus()
            return
        folder = self.w.pick_export()
        if folder:
            name = self.name.text()
            self.w.export_job(lambda: save_series(folder, self.catalog, name, self.series))

    def open_plan(self):
        path = QFileDialog.getOpenFileName(self, "载入导出的复测方案", "", "复测方案 (*.json)")[0]
        if not path:
            return
        self.w.safe(lambda: self.apply_plan(Path(path)))

    def apply_plan(self, path):
        name, s = resolve_selection(self.catalog, read_json(path))
        self.group.setCurrentIndex(0)
        self.editing = True
        self.name.setText(name)
        self.reference.setValue(s.reference or 0.0)
        for i, k in enumerate(self.indices):
            self.grid.item(i, 0).setCheckState(Qt.Checked if k in s.chosen else Qt.Unchecked)
        self.editing = False
        self.update_series()
        self.w.message("已核对报告内容并载入分组")


class PairPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.data = None
        self.catalog = None
        self.notes = []
        outer = layout(self, gap=12)
        self.a = combo()
        self.b = combo()
        for box in (self.a, self.b):
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            box.currentIndexChanged.connect(self.invalidate)
        self.auto = button("自动对齐", lambda: self.start("auto"), primary=True)
        self.swap = button("", self.reverse, image="swap")
        self.swap.setToolTip("交换 A 与 B")
        self.exporter = button("导出对照", self.export, image="out")
        row(
            outer,
            label("A", "h2"),
            (self.a, 1),
            self.swap,
            label("B", "h2"),
            (self.b, 1),
            self.auto,
            self.exporter,
        )
        self.meters = metrics(
            outer, "高差中位数 / mm", "绝对高差 P95 / mm", "新增可见 / mm²", "新增缺测 / mm²"
        )
        left, l = card(14, 9)
        self.mode = combo([("delta", "高差  B − A"), ("a", "A 原始高度"), ("b", "B 对齐高度")])
        self.mode.setMinimumWidth(142)
        self.mode.currentIndexChanged.connect(lambda *_: self.draw())
        self.legend = label("", "sub", True)
        row(l, label("台面坐标对照", "h2"), None, self.mode)
        self.canvas = Canvas(
            "选择同一工件的两次结果，点击自动对齐。\n如果物体没有方向特征，可选择仅平移。"
        )
        l.addWidget(self.canvas, 1)
        self.readout = label("", "sub", True)
        l.addWidget(self.readout)
        self.canvas.hover.connect(self.on_hover)
        self.canvas.reset.connect(self.default_hover)
        l.addWidget(self.legend)
        right, r = card(15, 9)
        right.setFixedWidth(295)
        row(r, label("A 到 B 的位姿", "h2"), None, button("原坐标", lambda: self.start("original")))
        self.dx = spin(-250, 250, 0.2, 3)
        self.dy = spin(-250, 250, 0.2, 3)
        self.phi = spin(-360, 360, 0.25, 3)
        for title, b in [
            ("X 平移 / mm", self.dx),
            ("Y 平移 / mm", self.dy),
            ("逆时针 / °", self.phi),
        ]:
            b.setFixedWidth(123)
            row(r, label(title), None, b)
            b.valueChanged.connect(self.dirty)
        self.shift = button("仅平移", lambda: self.start("shift"))
        self.apply = button("应用输入", lambda: self.start("manual"))
        row(r, (self.shift, 1), (self.apply, 1))
        self.threshold = spin(0.001, 200, 0.05, 3, 0.2)
        self.threshold.setFixedWidth(123)
        self.threshold.valueChanged.connect(lambda *_: self.draw())
        row(r, label("高差阈值 / mm"), None, self.threshold)
        self.area = label("", "h2", True)
        r.addWidget(self.area)
        self.info = label("", "sub", True)
        r.addWidget(self.info)
        self.quality = label("", "muted", True)
        r.addWidget(self.quality)
        r.addStretch()
        r.addWidget(
            label(
                "仅对齐测得的水平位置。正高差表示 B 更高。轮廓误差也会产生高差，不用于自动补洞或改写体积。",
                "sub",
                True,
            )
        )
        row(outer, (left, 1), right, gap=12)
        outer.setStretch(2, 1)
        self.invalidate()

    def show_catalog(self, cat):
        self.catalog = cat
        for box in (self.a, self.b):
            box.blockSignals(True)
            box.clear()
            for i, r in enumerate(cat.records):
                if r.has_grid:
                    box.addItem(f"{r.title}  ·  {r.origin}", i)
            box.blockSignals(False)
        self.set_pair(self.a.itemData(0), self.b.itemData(1))

    def set_pair(self, a, b):
        self.a.setCurrentIndex(self.a.findData(a))
        self.b.setCurrentIndex(self.b.findData(b))
        self.invalidate()

    def reverse(self):
        self.set_pair(self.b.currentData(), self.a.currentData())

    def dirty(self, *_):
        if self.data:
            self.quality.setText("位姿参数有改动，请点击“应用输入”。")
            self.exporter.setEnabled(False)
            self.canvas.set_array()
            populate(self.meters, ["—"] * 4)
            self.area.clear()
            self.info.clear()
            self.legend.clear()
            self.data = None
            self.default_hover()

    def invalidate(self, *_):
        self.data = None
        self.area.clear()
        self.info.clear()
        self.legend.clear()
        self.canvas.set_array()
        self.exporter.setEnabled(False)
        populate(self.meters, ["—"] * 4)
        self.default_hover()
        for v in (self.dx, self.dy, self.phi):
            v.setValue(0.0)
        ready = (
            self.a.currentIndex() >= 0
            and self.b.currentIndex() >= 0
            and self.a.currentData() != self.b.currentData()
        )
        self.quality.setText(
            "双图对照只读取高度图。自动对齐会检查旋转是否唯一。"
            if ready
            else "请先选择两份不同的高度图。"
        )
        for btn in (self.auto, self.shift, self.apply):
            btn.setEnabled(ready)

    def start(self, mode):
        i, j = self.a.currentData(), self.b.currentData()
        if i is None or j is None or i == j:
            self.w.message("需要同一工件的两份独立高度图", True)
            return
        a, b = self.catalog.records[i], self.catalog.records[j]
        request = Pose(self.dx.value(), self.dy.value(), self.phi.value())
        self.data = None
        self.exporter.setEnabled(False)
        self.canvas.set_array()
        self.area.clear()
        self.info.clear()
        self.legend.clear()
        self.quality.setText("正在读取两份原始高度图…")
        populate(self.meters, ["—"] * 4)

        def task(check, progress):
            notes = check_pair(a, b)
            sa, sb = load_sheet(a), load_sheet(b)
            check()
            if mode in ("auto", "shift"):
                progress("估计水平位姿", 0, 0)
                fit = register(sa, sb, translation_only=mode == "shift", check=check)
                if fit.pose is None:
                    return None, [fit.reason], i, j
                pose = fit.pose
                notes.insert(0, fit.reason)
            else:
                pose = Pose() if mode == "original" else request
                notes.insert(0, "使用原始台面坐标" if mode == "original" else "采用手动输入位姿")
            diff = compare(sa, sb, pose, check=check)
            if diff.iou < 0.8:
                notes.append("表面重合较低，请复核工件和位姿")
            if diff.outside_mm2 > 0.01:
                notes.append(f"域外有 {diff.outside_mm2:.2f} mm² 的参考表面")
            return diff, notes, i, j

        self.w.run("对齐两次扫描", task, self.accept, on_error=self.failure)

    def failure(self, text):
        self.quality.setText(text)
        self.default_hover()

    def accept(self, out):
        diff, notes, self.ia, self.ib = out
        self.notes = notes
        self.quality.setText("。".join(notes))
        if diff is None:
            self.w.message(notes[0], True)
            return
        for spinbox, value in zip(
            (self.dx, self.dy, self.phi), (diff.pose.dx, diff.pose.dy, diff.pose.angle)
        ):
            spinbox.setValue(value)
        self.data = diff
        self.exporter.setEnabled(True)
        self.draw(reset=True)
        self.w.message("已生成高差对照。原始点云和两份体积均保持不变。")

    def draw(self, reset=False):
        if self.data is None:
            return
        d = self.data
        m = d.metrics(self.threshold.value())
        view = self.mode.currentData()
        self.canvas.set_array(difference_image(d, m["threshold_mm"], view), reset=reset)
        if reset:
            self.canvas.fit_surface(np.fmax(d.reference.z, d.aligned))
        populate(
            self.meters,
            [
                fmt(d.median, 4, True),
                fmt(d.p95, 4),
                fmt(m["newly_observed_mm2"], 2),
                fmt(m["newly_missing_mm2"], 2),
            ],
        )
        self.area.setText(f"超阈区域   {m['changed_mm2']:.2f} mm²")
        self.info.setText(f"可比表面 {m['same_support_mm2']:.2f} mm²   ·   轮廓重合 {d.iou:.2%}")
        self.legend.setText(
            "蓝色较低   ·   橙红较高   ·   青绿新增可见   ·   粉色新增缺测"
            if view == "delta"
            else "黄色较高   ·   深蓝零面   ·   粉色缺测   ·   灰色域外"
        )
        self.default_hover()

    def default_hover(self):
        self.readout.setText("悬停查看高度　·　滚轮缩放　·　拖动平移　·　双击复位")

    def on_hover(self, i, j):
        if not self.data:
            return
        d = self.data
        a = d.reference
        j = len(a.y) - 1 - j

        def shown(v, valid):
            return "域外" if not valid else "缺测" if np.isnan(v) else f"{v:.3f}"

        z, u = a.z[j, i], d.aligned[j, i]
        delta = f"{u-z:+.3f}" if np.isfinite(z + u) else "—"
        self.readout.setText(
            f"({a.x[i]:.2f}, {a.y[j]:.2f})   A {shown(z,a.domain[j,i])}   B {shown(u,d.domain[j,i])}   Δ {delta} mm"
        )

    def export(self):
        folder = self.w.pick_export()
        if folder and self.data:
            a, b = self.catalog.records[self.ia], self.catalog.records[self.ib]
            d = self.data
            v = self.threshold.value()
            self.w.export_job(lambda: save_difference(folder, a, b, d, v, self.notes))

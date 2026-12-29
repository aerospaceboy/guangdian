"""Offline image-chain experiments, exposure selection and controller history."""

from __future__ import annotations
from pathlib import Path
import numpy as np
import cv2
from PyQt5.QtWidgets import QWidget, QFileDialog, QLineEdit
from PyQt5.QtCore import Qt

from .widgets import (
    label,
    button,
    layout,
    row,
    card,
    metrics,
    populate,
    Canvas,
    table,
    cell,
    combo,
    TEAL,
    INK,
    RED,
    AMBER,
)
from .reports import fmt, save_precision, save_stripes, report, destination
from .catalog import read_json
from .signals import analyse_frame, measure_folder
from .precision import recompute
from opto3d.scanning.analysis import render_heights
from opto3d.scanning.diagnostics import JobRecord
from opto3d.utils.atomic import write_json


class PrecisionPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.result = None
        self.truth = None
        v = layout(self, gap=12)
        self.replay = button("选择 scan.csv", self.choose, primary=True, image="folder")
        self.demo = button("运行成像演练", self.simulate)
        self.shape = combo(
            [
                ("ellipse", "椭圆起伏面"),
                ("disc", "偏心圆盘"),
                ("block", "旋转方体"),
                ("recesses", "旋转孔槽件"),
                ("annulus", "偏心通孔"),
                ("feature_blind", "偏心盲孔 Ø15×5"),
                ("feature_slot", "方槽 15×15×5"),
                ("feature_through", "通孔 · 理想可见"),
                ("shadow_through", "通孔 · 孔底遮挡"),
                ("feature_free", "弯曲起伏面"),
            ]
        )
        self.shape.setMinimumWidth(134)
        self.exporter = button("导出实验", self.export, image="out")
        self.exporter.setEnabled(False)
        self.jobs = combo()
        self.jobs.setFixedWidth(145)
        self.jobs.currentIndexChanged.connect(
            lambda *_: self.jobs.setToolTip(str(self.jobs.currentData() or ""))
        )
        self.choose_job = button("复算此圈", lambda: self.run_path(self.jobs.currentData()))
        row(
            v,
            self.replay,
            self.jobs,
            self.choose_job,
            10,
            label("演练工件", "sub"),
            self.shape,
            self.demo,
            None,
            self.exporter,
        )
        self.meters = metrics(v, "实验值 / cm³", "E6 原始主值 / cm³", "相对变化", "调整端点数")
        f, g = card()
        self.figure = Canvas(
            "选择 E6 工件扫描，或运行独立成像演练。\n重建使用整圈数据，原文件保持不变。"
        )
        self.mode = combo([("enhanced", "端点复算"), ("base", "原始高度"), ("diff", "端点影响")])
        self.mode.setMinimumWidth(126)
        self.mode.currentIndexChanged.connect(lambda *_: self.paint())
        self.mode.setEnabled(False)
        self.tip = label("离线实验", "tag")
        row(g, label("重建预览", "h2"), self.tip, None, self.mode)
        g.addWidget(self.figure, 1)
        self.hint = label("粉色为缺测。滚轮可放大局部。", "sub", True)
        g.addWidget(self.hint)
        self.figure.hover.connect(self.on_hover)
        self.figure.reset.connect(self.reset_hint)
        box, b = card()
        box.setFixedWidth(383)
        b.addWidget(label("算法与证据", "h2"))
        self.resultTitle = label("尚未计算", "tag")
        b.addWidget(self.resultTitle)
        self.vals = []
        for k in ("原始高度场", "端点高度场", "径向对照", "分层积分", "封闭网格"):
            val = label("—", "mini")
            row(b, label(k, "muted"), None, val)
            self.vals.append(val)
        self.reason = label(
            "有原图时重新核对曲线端点。截面文件可作几何对照，不能恢复图像。", "muted", True
        )
        self.warning = label("保留测量主值。即使三法一致，也需要实物真值验证。", "sub", True)
        self.accuracy = label("", "tag", True)
        self.accuracy.hide()
        b.addWidget(self.reason)
        b.addWidget(self.accuracy)
        b.addWidget(self.warning)
        b.addStretch()
        b.addWidget(label("体积单位为 cm³。P2 仅修正积分，不改原始高度图或比赛记录。", "sub", True))
        row(v, (f, 1), box, gap=12)
        v.setStretch(2, 1)

    def set_scans(self, scans):
        self.jobs.clear()
        for i, path in enumerate(scans, 1):
            self.jobs.addItem(f"{i} · {path.parent.name}", str(path))
            self.jobs.setItemData(i - 1, str(path), Qt.ToolTipRole)
        self.jobs.setVisible(bool(scans))
        self.choose_job.setVisible(bool(scans))

    def clear(self):
        self.meters[0].title.setText("实验值 / cm³")
        self.result = None
        self.truth = None
        self.exporter.setEnabled(False)
        self.mode.setEnabled(False)
        self.figure.set_array()
        self.accuracy.hide()
        self.resultTitle.setText("计算中")
        for val in self.vals:
            val.setText("—")
        self.warning.setText("终止后不会发布本次结果。")
        self.reason.setText("按同组数据检查 E6、P1 和 P2。")
        populate(self.meters, ["—"] * 4)

    def unload(self):
        self.clear()
        self.tip.setText("离线实验")
        self.resultTitle.setText("尚未计算")
        self.reason.setText("保存原图时可重查曲线端点。只有截面时可用几何对照，不能恢复原始像素。")
        self.warning.setText("实验值不自动替换原测量。")
        self.reset_hint()

    def choose(self):
        path = QFileDialog.getOpenFileName(self, "选择工件扫描", "", "扫描清单 (scan.csv)")[0]
        if path:
            self.run_path(path)

    def run_path(self, path):
        self.clear()
        self.tip.setText("读取采集文件")

        def job(check, progress):
            return recompute(path, check=check, progress=progress), None

        self.w.run("读取扫描", job, self.accept, on_error=self.failed)

    def simulate(self):
        self.clear()
        kind = self.shape.currentData()
        self.tip.setText("成像演练 · " + self.shape.currentText())

        def job(check, progress):
            if kind.startswith(("feature_", "shadow_")):
                from .validate_features import demonstration

                return demonstration(kind, check, progress)
            from .validation import simulation

            return simulation(kind, check=check, progress=progress)

        self.w.run("模拟独立光路", job, self.accept, on_error=self.failed)

    def failed(self, text):
        self.resultTitle.setText("未完成")
        self.reason.setText(text[:150])
        self.warning.setText("未导出结果。")

    def accept(self, pair):
        r, self.truth = pair
        self.result = r
        base = r.base.report
        other = r.optical.report
        self.tip.setText(
            ("模拟" if base["synthetic"] else "采集") + " · " + ("原图" if r.images else "截面")
        )
        title = "沿用 E6" if r.selected == "E6" else r.selected.split()[0] + " 实验值"
        self.meters[0].title.setText(title + " / cm³")
        change = (r.candidate_cm3 / base["volume_cm3"] - 1) * 100
        populate(
            self.meters,
            [
                fmt(r.candidate_cm3, 4),
                fmt(base["volume_cm3"], 4),
                fmt(change, 4, True) + "%",
                r.shifts,
            ],
        )
        self.resultTitle.setText(("需要复核" if r.notes else "实验采用") + "　" + r.selected)
        self.resultTitle.setObjectName("caution" if r.notes else "tag")
        self.resultTitle.style().unpolish(self.resultTitle)
        self.resultTitle.style().polish(self.resultTitle)
        for label_, val in zip(
            self.vals,
            (
                base["volume_cm3"],
                other["volume_cm3"] if r.images else None,
                r.polar.value_cm3,
                other["slices_mm3"] / 1000,
                other["mesh_mm3"] / 1000,
            ),
        ):
            label_.setText(fmt(val, 5))
        detail = r.reason
        if r.boundary:
            if r.boundary.value_cm3 is not None:
                detail += f"。P1 对照 {r.boundary.previous_cm3:.5f} cm³"
            elif not r.notes:
                detail += "。P2 未采用，" + r.boundary.status
        self.reason.setText(detail)
        self.warning.setText(
            (
                "；".join(r.notes)[:115]
                if r.notes
                else f"{base['positions']} 个工位 · {r.adjusted_frames} 份截面调整端点 · {r.elapsed:.1f} s"
            )
            + ("。此记录没有保存原图。" if not r.images else "")
        )
        bound = base.get("missing_bound_cm3", 0)
        self.warning.setToolTip(
            "\n".join([*r.notes, f"E6 缺测体积上界 {bound:.4f} cm³，仅计未观测面积。"])
        )
        if self.truth is not None:
            ae = lambda v: abs(v / self.truth - 1) * 100
            previous = r.boundary.previous_cm3 if r.boundary else r.candidate_cm3
            self.accuracy.setText(
                f"合成真值 {self.truth:.5f} cm³\n"
                f"P1 误差 {ae(previous):.4f}%　当前 {ae(r.candidate_cm3):.4f}%"
            )
            self.accuracy.show()
        self.mode.setEnabled(r.images)
        self.exporter.setEnabled(True)
        self.mode.setCurrentIndex(0 if r.images else 1)
        self.paint(True)
        self.w.message("复算完成。实验值单独保存，未覆盖工作站报告。")

    def on_hover(self, i, j):
        if not self.result:
            return
        first = self.result.base.grid
        second = self.result.optical.grid
        j = len(first.y) - 1 - j
        if not first.domain[j, i]:
            self.hint.setText("测量区域外")
            return
        z = lambda a: "缺测" if np.isnan(a) else f"{a:.3f}"
        if not self.result.images:
            self.hint.setText(
                f"({first.x[i]:.1f}, {first.y[j]:.1f})   原高 {z(first.values[j,i])} mm"
            )
            return
        self.hint.setText(
            f"({first.x[i]:.1f}, {first.y[j]:.1f})   原高 {z(first.values[j,i])}   复算 {z(second.values[j,i])} mm"
        )

    def reset_hint(self):
        self.hint.setText(
            "端点影响只比较高度场。红色升高，蓝色降低，粉色为缺测。"
            if self.mode.currentData() == "diff"
            else "粉色为缺测。悬停读取高度，滚轮缩放，双击复位。"
        )

    def paint(self, reset=False):
        if not self.result:
            return
        r = self.result
        key = self.mode.currentData()
        if key == "diff":
            a = r.base.grid
            b = r.optical.grid
            img = np.full(a.values.shape + (3,), [62, 42, 23], dtype="u1")
            img[a.values > 0] = [180, 190, 180]
            delta = b.values - a.values
            img[delta > 1.0e-6] = [45, 82, 230]
            img[delta < -1.0e-6] = [231, 103, 42]
            img[np.isnan(delta)] = [153, 53, 234]
            img[~a.domain] = [238, 235, 232]
            img = img[::-1]
        else:
            img = render_heights(r.base.grid if key == "base" else r.optical.grid)
        self.figure.set_array(img, reset=reset)
        self.reset_hint()
        if reset:
            self.figure.fit_surface(r.base.grid.values)

    def export(self):
        folder = self.w.pick_export()
        if self.result and folder:
            self.w.export_job(lambda: save_precision(folder, self.result, self.truth))


class SignalPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.rows = []
        self.index = -1
        self.view = None
        self.rank = None
        outer = layout(self, gap=12)
        self.open = button("打开照片目录", self.load_folder, image="folder", primary=True)
        self.circle = button("整圈原图", self.load_scan)
        self.demo = button("演示曝光组", self.simulate)
        self.exporter = button("导出诊断", self.export, image="out")
        self.exporter.setEnabled(False)
        row(outer, self.open, self.circle, self.demo, None, self.exporter)
        self.meters = metrics(outer, "候选曝光 / μs", "当前曝光 / μs", "最大饱和比例", "光条点数")
        body, v = card(14, 9)
        self.mode = combo(
            [
                (0, "中心线叠加"),
                (1, "左光或单光原图"),
                (2, "右光原图"),
                (3, "暗场"),
                (4, "左光差分"),
                (5, "右光差分"),
            ]
        )
        self.mode.setMinimumWidth(157)
        self.mode.currentIndexChanged.connect(lambda *_: self.draw())
        self.title = label("待选择", "tag")
        row(v, label("光条图像", "h2"), self.title, None, self.mode)
        self.canvas = Canvas(
            "可读取静止试拍的三张图、整圈原图或历史曝光组。\n直接分析文件，不访问相机。"
        )
        v.addWidget(self.canvas, 1)
        self.legend = label("青色为 A 或单光，橙色为 B，粉色为饱和点。", "sub", True)
        v.addWidget(self.legend)
        self.canvas.hover.connect(self.on_hover)
        self.canvas.reset.connect(self.reset_hint)
        side, s = card(12, 8)
        side.setFixedWidth(366)
        self.select = label("光条检查", "h2")
        s.addWidget(self.select)
        self.table = table(["曝光 / μs", "点数", "饱和", "判定"], [84, 74, 75, 0], height=32)
        self.table.currentCellChanged.connect(self.choose)
        s.addWidget(self.table, 1)
        self.diagnosis = label("未加载照片", "muted", True)
        s.addWidget(self.diagnosis)
        self.detail = label("", "sub", True)
        s.addWidget(self.detail)
        self.tip = label(
            "对比曝光时保持场景、相机、增益一致。曝光建议仅供试拍，不会写入相机。", "sub", True
        )
        self.tip.setToolTip(
            "投影覆盖沿光条主方向每两像素计一格。三档以上的曝光取覆盖最长两档的均值作为参考，两档时取较大值。断续也可能来自工件阶跃。"
        )
        s.addWidget(self.tip)
        row(outer, (body, 1), side, gap=12)
        outer.setStretch(2, 1)

    def load_folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择曝光照片或双光三帧的目录")
        if path:
            self.start(path)

    def unload(self):
        self.index = -1
        self.rows = []
        self.view = None
        self.rank = None
        self.table.setRowCount(0)
        self.canvas.set_array()
        self.title.setText("待选择")
        self.select.setText("光条检查")
        self.tip.setText("使用同一静态场景的照片比较曝光，不会修改相机。")
        self.diagnosis.setText("未加载照片")
        self.detail.clear()
        self.reset_hint()
        self.exporter.setEnabled(False)
        populate(self.meters, ["—"] * 4)

    def load_scan(self):
        path = QFileDialog.getOpenFileName(self, "选择 BMP 或 PNG 扫描", "", "扫描清单 (scan.csv)")[
            0
        ]
        if path:
            self.start(path)

    def simulate(self):
        self.start(self.w.examples / "曝光测试")

    def start(self, path):
        self.unload()
        self.w.run(
            "分析曝光",
            lambda check, progress: measure_folder(path, check=check, progress=progress),
            self.accept,
        )

    def accept(self, result):
        self.rows, self.rank = result
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.rows))
        scan = self.rows[0].source.kind == "scan"
        self.table.setHorizontalHeaderLabels(
            [
                "角度 / °" if scan else "曝光 / μs",
                "较弱路" if len(self.rows[0].channels) == 2 else "点数",
                "饱和",
                "判定",
            ]
        )
        self.select.setText(f"原图检查　·　{len(self.rows)} 组")
        scores = []
        for i, r in enumerate(self.rows):
            k = r.source
            n = min(q.points for q in r.channels)
            sat = max(q.saturated for q in r.channels)
            scores.append((int(n < 40), sat, -n))
            cell(self.table, i, 0, f"{k.angle:g}°" if scan else f"{k.exposure:g}")
            cell(self.table, i, 1, n)
            cell(self.table, i, 2, fmt(sat * 100, 2) + "%", color=AMBER if sat > 0.05 else INK)
            cell(
                self.table,
                i,
                3,
                "候选" if self.rank.index == i else r.reason,
                color=TEAL if r.reason == "可比较" else RED,
            )
        chosen = self.rank.index
        active = (
            chosen
            if chosen is not None
            else max(range(len(scores)), key=scores.__getitem__) if scan else 0
        )
        self.meters[0].set("—" if chosen is None else f"{self.rows[chosen].source.exposure:g}")
        self.table.setCurrentCell(active, 0)
        self.table.blockSignals(False)
        self.exporter.setEnabled(True)
        self.index = -1
        self.tip.setText(self.rank.reason)
        self.mode.setCurrentIndex(0)
        self.choose(active)
        self.w.message("光条诊断完成。仅根据本次影像估计，未修改相机。")

    def choose(self, i, *_):
        if i < 0 or i >= len(self.rows) or i == self.index:
            return
        self.index = i
        r = self.rows[i]
        self.view = None
        self.canvas.set_array()
        try:
            frame = analyse_frame(r.source)
            if frame.channels != r.channels:
                raise ValueError("当前图像与刚才分析的照片不同，请重新加载")
        except Exception as exc:
            self.diagnosis.setText("图像无法读取")
            self.w.message(str(exc), True)
            return
        self.view = frame
        self.title.setText("模拟影像" if r.source.synthetic else "本地影像")
        self.meters[1].set(f"{frame.source.exposure:g}")
        self.meters[2].set(f"{max(q.saturated for q in frame.channels):.2%}")
        self.meters[3].set(" / ".join(str(q.points) for q in frame.channels))
        for k in [2, 5]:
            self.mode.model().item(k).setEnabled(len(r.channels) > 1)
        if self.mode.currentData() in (2, 5) and len(r.channels) == 1:
            self.mode.setCurrentIndex(0)
        self.diagnosis.setText(
            "\n".join(
                f"{'AB'[k] if len(r.channels)==2 else '单光'}　{q.points} 点　饱和 {q.saturated:.2%}　{q.reason}"
                for k, q in enumerate(r.channels)
            )
        )
        self.detail.setText(
            "\n".join(
                f"{'AB'[k] if len(r.channels)==2 else '单光'}　覆盖 {q.coverage} px　最大断续 {q.longest_gap} px"
                for k, q in enumerate(r.channels)
            )
            + "\n覆盖沿主方向估算。真实台阶也会引起断续。"
        )
        self.draw(True)

    def draw(self, reset=False):
        if not self.view:
            return
        r = self.view
        kind = self.mode.currentData()
        if kind == 0:
            dark = r.images[0]
            gray = cv2.cvtColor(dark, cv2.COLOR_BGR2GRAY) if dark.ndim == 3 else dark
            img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
            for i, pts in enumerate(r.points):
                x, y = np.rint(pts).astype(int).T
                x = np.clip(x, 0, img.shape[1] - 1)
                y = np.clip(y, 0, img.shape[0] - 1)
                a = r.images[i + 1]
                sat = (a[y, x, 2] if a.ndim == 3 else a[y, x]) >= 250
                markers = np.zeros_like(gray)
                markers[y, x] = 1
                markers[y[sat], x[sat]] = 2
                markers = cv2.dilate(markers, np.ones((3, 3), np.uint8))
                img[markers == 1] = [(211, 224, 26), (64, 163, 248)][i]
                img[markers == 2] = [139, 51, 255]
        elif kind in (1, 2, 3):
            img = r.images[0 if kind == 3 else kind]
        else:
            img = cv2.applyColorMap(
                np.clip(r.diffs[kind - 4], 0, 255).astype("u1"), cv2.COLORMAP_INFERNO
            )
        self.canvas.set_array(img, reset=reset)
        if reset and any(len(points) for points in r.points):
            pts = np.vstack(r.points)
            self.canvas.focus_bounds(*pts.min(0), *pts.max(0), margin=0.86)
        self.reset_hint()

    def reset_hint(self):
        self.legend.setText("青色为 A 或单光，橙色为 B，粉色为饱和点。悬停读差分强度。")

    def on_hover(self, x, y):
        if self.view:
            val = "   ".join(f"{'AB'[k]} 差分 {d[y,x]:.1f}" for k, d in enumerate(self.view.diffs))
            self.legend.setText(f"像素 ({x}, {y})    {val}")

    def export(self):
        folder = self.w.pick_export()
        if folder:
            self.w.export_job(lambda: save_stripes(folder, self.rows, self.rank))


SAMPLES = {
    "完整 0.5° 扫描": "E6 SO 11999 11530 14400 0720 017 0045 0",
    "USB 中断": "E6 SU 11980 11470 04340 0217 028 0058 0",
    "激光支路报警": "E6 SP 11600 11210 02000 0100 018 0050 1",
    "到位超时": "E6 ST 11300 11030 01500 0075 021 0850 0",
    "开光超时": "E6 PL 11800 11740 00000 0000 180 0000 0",
    "电压异常": "E6 SV 10548 10548 01000 0050 021 0045 0",
}


class LogPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.details = []
        v = layout(self, gap=12)
        frame, form = card(15, 9)
        self.preset = combo([(v, k) for k, v in SAMPLES.items()])
        self.preset.setMinimumWidth(160)
        self.tag = label("示例", "caution")
        row(
            form,
            label("E6 停机记录解读", "h2"),
            self.tag,
            None,
            self.preset,
            button("载入示例", self.example),
        )
        self.entry = QLineEdit()
        self.entry.setMaxLength(250)
        self.entry.setPlaceholderText("粘贴 DIAG? 的完整单行应答")
        self.entry.returnPressed.connect(self.decode)
        self.entry.textEdited.connect(lambda *_: self.clear())
        self.decodeBtn = button("解读记录", self.decode, primary=True)
        row(form, (self.entry, 1), self.decodeBtn)
        self.info = label("", "muted", True)
        form.addWidget(self.info)
        v.addWidget(frame)
        self.meters = metrics(v, "确认指令脉冲", "已确认步数", "最低采样 / V", "最长开光指令 / ms")
        box, b = card(14, 8)
        self.sub = label("", "sub")
        self.exporter = button("导出明细", self.export, image="out")
        row(
            b,
            label("目录事件", "h2"),
            self.sub,
            None,
            button("打开记录", self.import_json),
            self.exporter,
        )
        self.table = table(["类别", "来源", "记录位置", "检查结果"], [130, 88, 0, 370], height=38)
        self.table.currentCellChanged.connect(self.select)
        b.addWidget(self.table, 1)
        self.detail = label("选择一条目录记录查看详情。", "muted", True)
        b.addWidget(self.detail)
        b.addWidget(
            label(
                "仅解释文件中的控制器历史记录。指令脉冲无法证明真实转角，电气状态也无法证明实际光功率。",
                "sub",
                True,
            )
        )
        v.addWidget(box, 1)
        self.example()

    def clear(self):
        self.tag.setText("待解读")
        self.info.setText("请粘贴或选择一条记录。")
        populate(self.meters, ["—"] * 4)

    def example(self):
        self.read(self.preset.currentData(), "示例")

    def decode(self):
        self.read(self.entry.text().strip(), "手动输入")

    def read(self, line, source):
        self.entry.setText(line)
        self.clear()
        self.tag.setText(source)
        try:
            r = JobRecord.parse(line)
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.info.setText(
            r.describe() + (f"　·　末次 {r.last_mv/1000:.3f} V" if r.mode != "B" else "")
        )
        if r.mode != "B":
            populate(
                self.meters, [f"{r.pulses:,}", r.steps, fmt(r.minimum_mv / 1000), r.max_light_ms]
            )

    def show_catalog(self, cat):
        self.catalog = cat
        self.details = []
        for err in cat.problems:
            kind = "模拟" if err.data.get("synthetic") is True else "本地记录"
            self.details.append((err.kind, kind, err.folder.name, err.text, None))
        for rec in cat.records:
            line = rec.acquisition.get("controller_record")
            if line and not rec.replay:
                self.details.append(
                    ("下位机", rec.origin, rec.title, JobRecord.parse(line).describe(), line)
                )
            for msg in rec.warnings:
                self.details.append(("测量待复核", rec.origin, rec.title, msg, None))
        self.sub.setText(f"{len(self.details)} 条")
        self.exporter.setEnabled(bool(self.details))
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.details))
        for i, x in enumerate(self.details):
            for j, v in enumerate(x[:4]):
                cell(self.table, i, j, v, color=AMBER if j == 0 and not x[4] else INK)
        self.table.blockSignals(False)
        self.detail.setText(
            "选择记录查看完整提示。"
            if self.details
            else "所选目录中没有可读的下位机记录或异常事项。"
        )
        self.entry.clear()
        self.clear()
        if self.details:
            self.table.setCurrentCell(0, 0)

    def select(self, i, *_):
        if not 0 <= i < len(self.details):
            return
        kind, origin, name, text, line = self.details[i]
        self.detail.setText(str(text)[:190])
        self.detail.setToolTip(str(text))
        if line:
            self.read(line, origin)
        else:
            self.entry.clear()
            self.clear()
            self.tag.setText(origin)
            self.info.setText("此记录没有下位机应答。可在上方载入示例或粘贴真实的 E6 应答。")

    def import_json(self):
        path = QFileDialog.getOpenFileName(self, "测量报告或采集记录", "", "采集记录 (*.json)")[0]
        if not path:
            return

        def load():
            data = read_json(Path(path))
            m = data.get("acquisition", data)
            if not isinstance(m, dict) or not isinstance(m.get("controller_record"), str):
                raise ValueError("此文件没有 E6 停机记录")
            self.read(m["controller_record"], "模拟" if m.get("synthetic") else "本地文件")

        self.w.safe(load)

    def export(self):
        folder = self.w.pick_export()
        if folder:

            def write():
                with destination(folder, "目录检查") as (stage, path):
                    entries = [item[:4] for item in self.details]
                    report(
                        stage,
                        "目录事件与复核提示",
                        "离线检查",
                        [("事件总数", len(entries))],
                        ["类别", "来源", "记录位置", "检查结果"],
                        entries,
                        ["仅包含目录内已有信息，未连接设备。"],
                    )
                    write_json(stage / "记录.json", dict(events=self.details))
                return path

            self.w.export_job(write)

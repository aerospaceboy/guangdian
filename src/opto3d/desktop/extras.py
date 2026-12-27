"""Commissioning, three-item clock and reference workflow for the operator window."""

from __future__ import annotations
import csv
import io
import json
import os
import math
from pathlib import Path
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QFileDialog,
    QDialog,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QDoubleSpinBox,
    QLineEdit,
)

from opto3d.scanning.analysis import next_directory
from opto3d.scanning.devices import JOG_STEPS
from opto3d.station.reporting import STATES
from opto3d.station.correction import collect_reference
from opto3d.utils.atomic import write_text
from .widgets import label, block, line, button, choice


class ReferenceTable(QDialog):
    """Record traceable references from the operator's individual E2 reports."""

    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("标准件数据录入")
        self.resize(782, 514)
        self.root = window.worker.station.output
        self.saved = None
        self.rows = []
        v = block(QVBoxLayout(self), 18, 10)
        v.addWidget(label("使用独立测得的标准件真值", "h2"))
        v.addWidget(
            label(
                "选择首次实测的 report.json。一个编号只属于一组，重复测量请沿用原编号。至少四件拟合、两件独立验证。",
                "note",
                True,
            )
        )
        self.key = QLineEdit()
        self.key.setPlaceholderText("例如  01")
        self.split = choice({"train": "拟合", "check": "独立验证"})
        self.truth = QDoubleSpinBox()
        self.truth.setDecimals(4)
        self.truth.setRange(0, 800)
        self.truth.setSpecialValueText("请填真值")
        self.truth.setSuffix(" cm³")
        self.truth.setMinimumWidth(150)
        line(
            v,
            label("编号"),
            (self.key, 1),
            label("真值"),
            self.truth,
            self.split,
            button("选报告并加入", self.add),
        )
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["编号", "分组", "真值 cm³", "主值 cm³", "来源"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        v.addWidget(self.table, 1)
        self.hint = label("只有通过独立验证后才可单独启用。", "note", True)
        self.hint.setMinimumHeight(34)
        v.addWidget(self.hint)
        line(
            v,
            button("移除所选", self.remove),
            None,
            button("取消", self.reject),
            button("保存并验证", self.save, "primary"),
        )

    def add(self):
        name = self.key.text().strip()
        if not name or not name[0].isalnum() or self.truth.value() < 50:
            self.hint.setText("编号应以文字或数字开头。请填写 50 至 800 cm³ 的独立真值。")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "选择该件的首次测量报告", str(self.root), "测量报告 (report.json)"
        )
        if not path:
            return
        try:
            res = json.loads(Path(path).read_text("utf8"))
            ref, _ = collect_reference(name, self.split.currentData(), self.truth.value(), res)
            if any(row[0].run_id == ref.run_id for row in self.rows):
                raise ValueError("这份报告已经加入")
        except (OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.hint.setText(str(e))
            return
        self.rows.append((ref, path))
        n = self.table.rowCount()
        self.table.insertRow(n)
        for i, val in enumerate(
            [
                name,
                self.split.currentText(),
                f"{ref.truth_cm3:.4f}",
                f"{ref.measured_cm3:.4f}",
                Path(path).parent.parent.name,
            ]
        ):
            cell = QTableWidgetItem(val)
            cell.setToolTip(path)
            self.table.setItem(n, i, cell)
        self.hint.setText(f"已加入 {len(self.rows)} 条记录。")
        self.key.clear()
        self.truth.setValue(0)

    def remove(self):
        for index in sorted(
            [q.row() for q in self.table.selectionModel().selectedRows()], reverse=True
        ):
            self.table.removeRow(index)
            self.rows.pop(index)

    def save(self):
        if not self.rows:
            self.hint.setText("尚未添加记录。")
            return
        out = io.StringIO(newline="")
        w = csv.writer(out)
        w.writerow(["sample_id", "split", "truth_cm3", "report_path"])
        for ref, path in self.rows:
            w.writerow([ref.sample_id, ref.split, ref.truth_cm3, path])
        try:
            self.saved = write_text(
                next_directory(self.root / "标准件", "参考值").with_suffix(".csv"),
                "\ufeff" + out.getvalue(),
            )
        except OSError as e:
            self.hint.setText(str(e))
            return
        self.accept()


class StationControls:
    def __init__(self, window):
        self.w = window
        self.mock = window.offline or window.virtual
        self.reviewed = False
        self.closing = False
        self.bench_tab()
        self.round_tab()
        self.correction_tab()
        self.timer = QTimer(window)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def bench_tab(self):
        w = self.w
        v = w.tab("联调")
        v.setSpacing(7)
        v.addWidget(
            label("模拟联调  ·  不访问设备" if self.mock else "分步联调  ·  E2 / E5 / E6", "h2")
        )
        self.board = button("裸板通信", lambda: w.submit("board"))
        self.motor = button("电机状态", lambda: w.submit("motor_status"))
        self.history = button("停机记录", lambda: w.submit("diagnostics"))
        self.history.setToolTip(
            "读取 E6 在本次上电期间最后一次动作的记录。步数来自驱动应答，实际角度用下方标靶检查。"
        )
        line(v, (self.board, 1), (self.motor, 1), (self.history, 1))
        self.step = choice({s: f"{s:g}°" for s in JOG_STEPS})
        self.step.setCurrentIndex(2)
        self.minus = button("反向一次", lambda: self.jog(-1))
        self.plus = button("正向一次", lambda: self.jog(1))
        line(v, self.minus, (self.step, 1), self.plus)
        self.debug = label(
            "选择裸板通信只检查 USB。点动需空载、断开激光并确认转台没有障碍。", "note", True
        )
        self.debug.setMinimumHeight(37)
        v.addWidget(self.debug)
        line(v, label("光学测角", "h2"), None, button("导出标靶", lambda: w.submit("target_pdf")))
        self.angle = choice(
            {15: "15° 整圈", 5: "5° 整圈", 0.25: "0.25° 往返", 0.5: "0.5° 往返", 1.0: "1° 往返"}
        )
        self.cycles = choice({2: "重复 2 次", 3: "重复 3 次"})
        self.target = button("检查标靶", lambda: w.submit("angle_target"))
        line(v, (self.angle, 1), self.cycles, self.target)
        self.go = button("开始检查", self.rotation, "primary")
        v.addWidget(self.go)
        self.angle.currentIndexChanged.connect(self.describe)
        self.cycles.currentIndexChanged.connect(self.describe)
        self.describe()
        v.addStretch()

    def describe(self, *_):
        n = self.cycles.currentData()
        if self.angle.currentData() <= 1:
            title = f"8 步往返 × {n}"
        else:
            title = f"正反各 {n} 圈"
        self.go.setText(("模拟测角" if self.mock else "转台测角") + " · " + title)

    def jog(self, sign):
        self.w.submit("jog", jog_deg=sign * self.step.currentData())

    def rotation(self):
        self.w.submit(
            "rotation", rotation_step=self.angle.currentData(), cycles=self.cycles.currentData()
        )

    def round_tab(self):
        w = self.w
        v = w.tab("比赛")
        v.setSpacing(7)
        self.clock = label("10:00", "mainNumber")
        self.round_label = label("准备开始", "tag")
        line(v, self.clock, None, self.round_label)
        self.task_labels = []
        for i in range(3):
            x = label(f"{i+1} 号     等待测量", "note")
            x.setMinimumHeight(21)
            self.task_labels.append(x)
            v.addWidget(x)
        self.settings = label("", "note", True)
        self.settings.setMinimumHeight(36)
        v.addWidget(self.settings)
        self.begin = button("开始 600 秒计时", lambda: w.submit("round_start"), "primary")
        self.piece = button("测量下一件", lambda: w.submit("round_piece"), "primary")
        self.redo = button("重测上一件", lambda: w.submit("round_retry"))
        self.end = button("中止本轮", lambda: w.submit("round_end"))
        self.auto = button("演练剩余工件", lambda: w.submit("round_auto"))
        self.folder = button("打开三件汇总", self.open_round)
        v.addWidget(self.begin)
        line(v, (self.piece, 1), self.redo)
        if w.offline:
            v.addWidget(self.auto)
        else:
            self.auto.hide()
        line(v, (self.folder, 1), self.end)
        self.tip = label("计时包含换件和重测。实机每件都需手动启动。", "note", True)
        v.addWidget(self.tip)
        v.addStretch()

    def open_round(self):
        s = self.w.status.get("competition")
        if s:
            try:
                os.startfile(s["export_folder"])
            except OSError as e:
                self.w.notice(str(e), True)

    def tick(self):
        w = self.w
        if w.closing or self.closing:
            return
        contest = w.worker.station.contest
        if contest is None:
            return
        s = contest.snapshot()
        if not s:
            return
        remain = s["remaining_s"]
        n = math.ceil(remain)
        self.clock.setText(f"{n//60:02d}:{n%60:02d}")
        self.clock.setStyleSheet("color:#af3519" if remain < 60 else "")
        self.round_label.setText(
            ("演练  ·  " if self.mock else "现场  ·  ") + STATES[s["status"]]
        )
        for i, lab in enumerate(self.task_labels):
            if i < len(s["items"]):
                item = s["items"][i]
                note = (
                    "需复核" if item["warnings"] else ("已补偿" if item["corrected"] else "主值")
                )
                lab.setText(
                    f"{i+1} 号    {item['value_cm3']:.3f} cm³     {note}     累计 {item['finish_s']:.1f} s"
                )
                lab.setToolTip("。".join(item["warnings"]))
            else:
                active = bool(s["pending"] and s["pending"]["number"] == i + 1)
                lab.setText(f"{i+1} 号     " + ("测量中" if active else "等待测量"))
        if s["status"] == "running" and not remain:
            if not w.task:
                w.submit("round_end")
            elif (
                w.task in ("round_piece", "round_retry", "round_auto")
                and w.worker.token is not None
                and not w.worker.token.event.is_set()
            ):
                w.request_stop()

    def correction_tab(self):
        w = self.w
        v = w.tab("补偿")
        v.addWidget(label("标准件体积校正", "h2"))
        self.factor = label("", "tag")
        v.addWidget(self.factor)
        v.addWidget(
            label(
                "使用同一标定、相机和采集设置的首次测量报告。至少 4 个独立标准件用于拟合、2 个不同标准件用于验证。重复测量按标准件取中位数。",
                "note",
                True,
            )
        )
        self.input = button("录入标准件", self.input_refs)
        self.template = button("导出模板", lambda: w.submit("scale_template"))
        self.import_csv = button("选择表格验证", self.import_refs)
        if not self.mock:
            v.addWidget(self.input)
            line(v, (self.template, 1), (self.import_csv, 1))
        else:
            for b in (self.input, self.template, self.import_csv):
                b.hide()
        self.demo = button("演练补偿验证", lambda: w.submit("scale_demo"))
        self.audit_folder = None
        self.audit = button("查看逐件偏差", self.open_audit)
        self.audit.setEnabled(False)
        line(v, (self.demo, 1), (self.audit, 1))
        self.outcome = label("模拟数据不会启用补偿。", "note", True)
        self.outcome.setMinimumHeight(100)
        v.addWidget(self.outcome)
        self.enable = button("启用验证结果", lambda: w.submit("scale_on"), "primary")
        self.disable = button("停用补偿", lambda: w.submit("scale_off"))
        if not self.mock:
            line(v, (self.enable, 1), (self.disable, 1))
        else:
            self.enable.hide()
            self.disable.hide()
        v.addWidget(
            label(
                "原始体积始终保留。超出验证范围、测量条件变化或出现复核告警时，不使用校正值。",
                "note",
                True,
            )
        )
        v.addStretch()

    def input_refs(self):
        dlg = ReferenceTable(self.w)
        if dlg.exec_() and dlg.saved:
            self.submit_fit(dlg.saved)

    def open_audit(self):
        if self.audit_folder:
            try:
                os.startfile(self.audit_folder)
            except OSError as exc:
                self.w.notice(str(exc), True)

    def import_refs(self):
        path, _ = QFileDialog.getOpenFileName(
            self.w, "标准件表", str(self.w.worker.station.output), "标准件 (*.csv)"
        )
        if path:
            self.submit_fit(path)

    def submit_fit(self, path):
        self.reviewed = False
        self.audit_folder = None
        self.audit.setEnabled(False)
        self.outcome.setText("正在核对每个标准件的原始报告…")
        self.w.submit("scale_fit", path=str(path))

    def show_model(self, model):
        demo = model["synthetic"]
        self.audit_folder = model.get("audit_folder")
        self.audit.setEnabled(bool(self.audit_folder))
        self.reviewed = not demo
        v = model["validation"]
        self.outcome.setText(
            ("演示数据 · 不启用" if demo else "标定组通过独立验证，尚未启用")
            + f"\n系数 {model['factor']:.7f}    验证件 {v['n']} 个"
            + f"\n验证 RMS    {v['before_rms_pct']:.3f}% → {v['after_rms_pct']:.3f}%"
            + f"\n适用主值    {model['min_cm3']:.2f}–{model['max_cm3']:.2f} cm³"
        )

    def refresh(self, armed, port, connected, protected, ready):
        w = self.w
        state = w.status
        r = state["competition"]
        running = bool(r and r["status"] == "running")
        if running:
            w.tabs.setCurrentIndex(4)
        for i in range(6):
            w.tabs.setTabEnabled(
                i, (not running or i == 4) and (not w.offline or i not in (0, 1))
            )
        w.path_button.setEnabled(not running and not w.task)
        self.board.setEnabled(self.mock or port)
        self.history.setEnabled(self.mock or port)
        self.motor.setEnabled(self.mock or port)
        for b in (self.minus, self.plus):
            b.setEnabled(self.mock or (protected and port))
        self.target.setEnabled(self.mock or connected)
        self.go.setEnabled(self.mock or armed)
        self.factor.setText("模拟数据专用" if self.mock else "当前状态  ·  " + state["scale"])
        self.enable.setEnabled(self.reviewed and ready)
        self.disable.setEnabled(state["scale"] != "未启用")
        self.folder.setEnabled(bool(r))
        self.begin.setVisible(not running)
        can = w.offline or (armed and ready and w.step.currentData() != 1.0)
        self.begin.setEnabled(can and not state["round_error"])
        self.end.setEnabled(running)
        self.piece.setEnabled(can and running)
        self.redo.setEnabled(can and running and bool(r and r["items"]))
        self.auto.setEnabled(self.mock and running)
        self.settings.setText(
            "离线演练  ·  圆柱、孔槽、自由曲面。使用模拟数据，不会打开设备。"
            if self.mock
            else (
                f"沿用扫描页的 {w.step.currentData():g}° 与 {w.format.currentData().upper()}。每件都重新采集并计算。"
                if ready
                else "请先完成标定并核对采集设置。"
            )
        )
        self.tip.setText(
            state["round_error"]
            or (r or {}).get("export_note")
            or "计时包含换件和重测。实机每件都需手动启动。"
        )
        self.tick()

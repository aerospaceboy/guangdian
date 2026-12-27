"""Offscreen release acceptance. No real-mode run may enter this module."""

from __future__ import annotations
from datetime import datetime
from pathlib import Path
from time import monotonic
import traceback
import json

from PyQt5.QtCore import QTimer, QCoreApplication, QEvent
from opto3d.utils.atomic import write_json, write_text


class Exercise:
    """Drive the same GUI buttons used in the field, one completed request at a time."""

    def __init__(self, window, output, *, contest=False):
        if not (window.offline or window.virtual):
            raise ValueError("设备模式不能启动自动验收")
        self.w = window
        self.contest = contest
        self.runs = []
        self.root = Path(output)
        self.ok = False
        self.failure = None
        self.start = monotonic()
        self.trace = []
        self.cloud_updates = 0
        self.maximum = 0
        self.clock = QTimer(window)
        self.clock.setInterval(55)
        window.worker.failed.connect(self.failed)
        window.worker.cloud.connect(self.cloud)
        self.steps = iter(self.virtual_steps() if window.virtual else self.fast_steps())
        self.clock.timeout.connect(self.poll)
        self.clock.start()

    def failed(self, op, msg, status):
        self.failure = f"{op} · {msg}"

    def cloud(self, points):
        self.cloud_updates += 1
        self.maximum = max(self.maximum, len(points))

    def save(self, name):
        # A completed request can queue its new labels in this same event tick.
        # Settle layouts without re-entering the timer or dispatching a button.
        for _ in range(3):
            QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        if not self.w.grab().save(str(self.root / (name + ".png"))):
            raise RuntimeError("无法保存界面验收图")

    def run(self, b):
        if not b.isEnabled() or not b.isVisible():
            raise RuntimeError(f"按钮不可用 · {b.text()}")
        self.trace.append({"button": b.text(), "at_s": round(monotonic() - self.start, 3)})
        b.click()

    @staticmethod
    def verify_file(path):
        if not path.exists() or path.stat().st_size < 50:
            raise RuntimeError(f"输出缺失 · {path.name}")

    def verify_result(self):
        r = self.w.last
        if not r or not r.report["synthetic"] or r.report["warnings"]:
            raise RuntimeError("未得到完整的模拟工件结果")
        for name in (
            "测量报告.pdf",
            "height.npz",
            "截面复核.html",
            "height.png",
            "cloud.ply",
            "cloud.png",
            "report.json",
        ):
            self.verify_file(r.folder / name)

    def fast_steps(self):
        w = self.w
        w.tabs.setCurrentIndex(3)
        yield
        for b in (
            w.extra.board,
            w.extra.motor,
            w.extra.minus,
            w.extra.plus,
            w.extra.history,
            w.extra.target,
        ):
            self.run(b)
            yield
        self.save("target")
        self.run(w.extra.go)
        yield
        if w.last.values["stations"] != 96 or w.last.values["warnings"]:
            raise RuntimeError("整圈验证失败")
        self.verify_file(w.last.folder / "回转检查.pdf")
        self.save("rotation")
        w.extra.angle.setCurrentIndex(w.extra.angle.findData(0.25))
        self.run(w.extra.go)
        yield
        if w.last.values["stations"] != 32 or w.last.values["warnings"]:
            raise RuntimeError("小步验证失败")
        w.tabs.setCurrentIndex(5)
        yield
        self.run(w.extra.demo)
        yield
        if w.worker.station.scales.path.exists():
            raise RuntimeError("演练不应写入补偿参数")
        for name in ("逐件偏差.csv", "验证记录.json"):
            self.verify_file(Path(w.extra.audit_folder) / name)
        self.save("scale")
        w.tabs.setCurrentIndex(4)
        yield
        self.run(w.extra.begin)
        yield
        self.run(w.extra.auto)
        yield
        self.verify_result()
        run = w.worker.station.contest
        if run.data["status"] != "complete" or not run.synthetic or len(run.data["items"]) != 3:
            raise RuntimeError("三件演练未完成")
        self.verify_file(run.folder / "三件汇总.pdf")
        self.verify_file(run.folder / "三件汇总.csv")
        self.save("competition")
        self.run(w.cloud_button)
        yield
        yield
        if w.cloud_view.image is None:
            raise RuntimeError("三维视图没有绘制")
        self.save("points")

    def virtual_steps(self):
        w = self.w
        self.run(w.camera)
        yield
        if w.status["camera"] != "SIM-E2":
            raise RuntimeError("相机隔离失败")
        self.run(w.probe)
        yield
        self.run(w.test_shot)
        yield
        if w.last.notes:
            raise RuntimeError(str(w.last.notes))
        self.save("inspect")
        w.tabs.setCurrentIndex(1)
        yield
        self.run(w.fresh)
        yield
        for i in range(7):
            self.run(w.take)
            yield
            if w.status["pose_count"] != i + 1:
                raise RuntimeError("模拟标定板计数错误")
        self.run(w.solve)
        yield
        self.save("planes")
        self.run(w.empty)
        yield
        self.run(w.axis)
        yield
        if not w.status["ready"]:
            raise RuntimeError("转轴标定失败")
        w.tabs.setCurrentIndex(0)
        w.mode.setCurrentIndex(0)
        w.format.setCurrentIndex(w.format.findData("npz"))
        yield
        if self.contest:
            yield from self.verified_round()
            return
        self.run(w.start)
        yield
        self.verify_result()
        self.save("calibrated_measurement")
        first = w.last
        self.verify_file(first.folder.parent / "profiles.npz")
        w.tabs.setCurrentIndex(2)
        w.submit("replay", path=str(first.folder.parent / "scan.csv"))
        yield
        self.verify_result()
        if not w.last.report["replayed"]:
            raise RuntimeError("未回放")
        for key in (
            "height_mm3",
            "slices_mm3",
            "mesh_mm3",
            "points",
            "missing_fraction",
            "channel_agreement",
        ):
            if w.last.report[key] != first.report[key]:
                raise RuntimeError(f"复算不一致 · {key}")
        from opto3d.simulation import TRUTHS

        if not all(
            abs(w.last.report[key] / TRUTHS["B_pockets"] - 1) < 0.005
            for key in ("height_mm3", "slices_mm3", "mesh_mm3")
        ):
            raise RuntimeError("图像闭环体积误差超限")
        self.save("replayed")

    def verified_round(self):
        """Exercise the operator path. Never dispatch these actions to real equipment."""
        from opto3d.station.competition import EXAMPLES
        from opto3d.simulation import TRUTHS

        w = self.w
        if not w.virtual or w.status["camera"] != "SIM-E2":
            raise RuntimeError("三件验收仅限虚拟整机")
        w.tabs.setCurrentIndex(4)
        yield
        self.run(w.extra.begin)
        yield
        for i, key in enumerate(EXAMPLES, 1):
            self.run(w.extra.piece)
            yield
            self.verify_result()
            data = w.last.report
            acq = data["acquisition"]
            if (
                acq["mode"] != "measure"
                or acq["completed"] != 720
                or acq["status"] != "complete"
                or acq["serial"] != "SIM-E2"
                or acq["format"] != "npz"
                or not acq["synthetic"]
                or acq["step_deg"] != 0.5
            ):
                raise RuntimeError("三件验收的采集信息异常")
            truth = TRUTHS[key]
            errors = [
                100 * abs(data[k] / truth - 1) for k in ("height_mm3", "slices_mm3", "mesh_mm3")
            ]
            if max(errors) >= dict(A=0.3, B=0.5, C=0.8)[key[0]]:
                raise RuntimeError(f"第 {i} 件误差超限 · {errors}")
            self.runs.append(
                dict(
                    case=key,
                    truth_cm3=truth / 1000,
                    errors_pct=errors,
                    acquisition=acq,
                    points=data["points"],
                )
            )
            self.save("piece_" + str(i))
        run = w.worker.station.contest
        if (
            not run.synthetic
            or run.data["status"] != "complete"
            or len(run.data["items"]) != 3
            or len({r["acquisition"]["run_id"] for r in self.runs}) != 3
        ):
            raise RuntimeError("三件记录不完整或有重复")
        self.verify_file(run.folder / "三件汇总.pdf")
        self.verify_file(run.folder / "三件汇总.csv")
        w.tabs.setCurrentIndex(2)
        yield
        for row, trial in zip(run.data["items"], self.runs):
            folder = Path(row["folder"])
            original = json.loads((folder / "report.json").read_text("utf8"))
            w.submit("replay", path=str(folder.parent / "scan.csv"))
            yield
            self.verify_result()
            actual = w.last.report
            if not actual["replayed"] or any(
                actual[k] != original[k]
                for k in (
                    "height_mm3",
                    "slices_mm3",
                    "mesh_mm3",
                    "signal_quality",
                    "channel_agreement",
                    "repeatability",
                    "points",
                    "missing_fraction",
                )
            ):
                raise RuntimeError("三件验收回放不一致")
            trial["replay_identical"] = True
            trial["replay_s"] = actual["elapsed_s"]
        self.save("replayed")

    def finish(self, ok):
        from opto3d.laser._native import backend, verified_features

        self.clock.stop()
        self.ok = ok
        data = dict(
            ok=ok,
            mode="contest" if self.contest else "virtual" if self.w.virtual else "offline",
            hardware=False,
            pixel_backend=backend(),
            verified_pixels=verified_features(),
            elapsed_s=round(monotonic() - self.start, 3),
            steps=self.trace,
            error=self.failure,
            cloud_updates=self.cloud_updates,
            peak_preview_points=self.maximum,
        )
        if self.contest:
            data["scans"] = self.runs
        if self.w.last is not None and hasattr(self.w.last, "report"):
            data["report"] = self.w.last.report
        if self.w.worker.station.contest:
            data["competition"] = self.w.worker.station.contest.snapshot()
        write_json(self.root / "check.json", data)
        write_text(
            self.root / "验收结果.txt",
            "\ufeff"
            + ("通过" if ok else "未通过")
            + f"　/　仅离线验证\n耗时 {data['elapsed_s']:.2f} s\n点云更新 {self.cloud_updates} 次\n"
            + (self.failure or ""),
        )
        self.w.close()

    def poll(self):
        try:
            if self.failure:
                self.finish(False)
                return
            if monotonic() - self.start > 900:
                raise TimeoutError("离线验收超时")
            if self.w.task:
                return
            next(self.steps)
        except StopIteration:
            self.finish(self.cloud_updates > 0 and self.maximum <= 90000)
        except Exception:
            self.failure = traceback.format_exc()
            self.finish(False)

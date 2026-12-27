"""Three workpieces on one non-pausing clock. No device commands here."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import csv
import io
import json
import math
import logging
import time
import uuid

from opto3d.utils.atomic import write_json, write_text

LIMIT_SECONDS = 600
EXAMPLES = ("A_cylinder", "B_pockets", "C_freeform")


class TimeLimit(RuntimeError):
    pass


def _validate_saved_round(d):
    """Fail before restoring incomplete or contradictory UI/clock state."""
    try:
        if not (
            isinstance(d["items"], list)
            and isinstance(d["attempts"], list)
            and isinstance(d["started_local"], str)
            and d["last_s"] >= 0
        ):
            raise ValueError
        if (len(d["items"]) == 3) != (d["status"] in ("complete", "review")):
            raise ValueError
        for number, item in enumerate(d["items"], 1):
            if (
                item["number"] != number
                or not isinstance(item["warnings"], list)
                or not all(isinstance(m, str) for m in item["warnings"])
                or not isinstance(item["folder"], str)
                or not isinstance(item["corrected"], bool)
                or not 0 <= item["start_s"] <= item["finish_s"] <= d["last_s"]
                or item["finish_s"] >= LIMIT_SECONDS
                or not all(
                    math.isfinite(item[k]) and item[k] >= 0
                    for k in (
                        "duration_s",
                        "raw_cm3",
                        "value_cm3",
                        "missing_pct",
                        "spread_pct",
                        "mesh_cm3",
                        "slices_cm3",
                    )
                )
            ):
                raise ValueError
        p = d["pending"]
        if p is not None and (
            d["status"] != "running"
            or not 0 <= p["start_s"] <= d["last_s"]
            or p["number"] not in (1, 2, 3)
            or p["number"] != len(d["items"]) + int(not p["retry"])
        ):
            raise ValueError
        if any(not isinstance(a, dict) for a in d["attempts"]):
            raise ValueError
        for item in d["items"]:
            if item not in d["attempts"]:
                raise ValueError
        alt = d.get("export_subfolder", "")
        if alt and (
            not isinstance(alt, str) or not alt.startswith("汇总副本_") or Path(alt).name != alt
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("三件记录不完整，请保留原始记录并检查比赛目录") from exc


class Contest:
    """Only the worker mutates this object. The UI may request a read-only snapshot."""

    def __init__(self, root, synthetic, *, wall=time.time, ticks=time.monotonic):
        self.synthetic = bool(synthetic)
        self.index = Path(root) / ("practice_round.json" if synthetic else "live_round.json")
        self.wall = wall
        self.ticks = ticks
        self.data = None
        self.folder = None
        self.epoch = None
        if self.index.is_file():
            pointer = json.loads(self.index.read_text("utf8"))
            f = Path(pointer["folder"])
            if not f.is_absolute() or not (f / "round.json").is_file():
                raise ValueError("计时记录目录不可用，请连接原保存盘")
            data = json.loads((f / "round.json").read_text("utf8"))
            if (
                data["id"] != pointer["id"]
                or data["synthetic"] != self.synthetic
                or data["limit_s"] != LIMIT_SECONDS
                or not 0 <= len(data["items"]) <= 3
                or not isinstance(data["settings"], dict)
                or data["status"]
                not in ("running", "complete", "timeout", "review", "aborted", "clock_error")
                or not math.isfinite(data["started"])
                or not math.isfinite(data["last_s"])
            ):
                raise ValueError("比赛索引不一致，保留原记录")
            _validate_saved_round(data)
            self.data = data
            self.folder = f
            if data["status"] == "running":
                # Never pause time on a restart, never resume an actuator.
                wall_elapsed = self.wall() - data["started"]
                if wall_elapsed + 1 < data["last_s"]:
                    self.finish("clock_error")
                else:
                    self.epoch = self.ticks() - max(data["last_s"], wall_elapsed)
                    if self.elapsed() >= LIMIT_SECONDS:
                        self.finish("timeout")
                    elif data.get("pending"):
                        self.fail("程序退出时本件未完成，需要重新测量")

    def elapsed(self):
        if self.data is None:
            return 0.0
        if self.data["status"] != "running" or self.epoch is None:
            return self.data["last_s"]
        return max(
            self.data["last_s"], self.ticks() - self.epoch, self.wall() - self.data["started"]
        )

    @property
    def running(self):
        return self.data is not None and self.data["status"] == "running"

    def snapshot(self):
        if self.data is None:
            return None
        d = self.data
        elapsed = self.elapsed()
        return dict(
            id=d["id"],
            synthetic=self.synthetic,
            elapsed_s=elapsed,
            status=d["status"],
            limit_s=d["limit_s"],
            remaining_s=max(0, LIMIT_SECONDS - elapsed),
            items=list(d["items"]),
            pending=d["pending"],
            attempts=len(d["attempts"]),
            folder=str(self.folder),
            settings=d["settings"],
            export_folder=str(self.folder / d.get("export_subfolder", "")),
            export_note=d.get("export_note", ""),
        )

    def start(self, parent, settings):
        if self.running:
            if self.elapsed() < LIMIT_SECONDS:
                raise RuntimeError("本轮仍在计时")
            self.finish("timeout")
        key = uuid.uuid4().hex
        name = (
            datetime.now().strftime("%Y%m%d_%H%M%S_")
            + key[:6]
            + ("_演练" if self.synthetic else "_实测")
        )
        self.folder = Path(parent).resolve() / name
        self.folder.mkdir(parents=True, exist_ok=False)
        self.epoch = self.ticks()
        self.data = dict(
            id=key,
            synthetic=self.synthetic,
            status="running",
            started=self.wall(),
            started_local=datetime.now().isoformat(timespec="seconds"),
            limit_s=LIMIT_SECONDS,
            last_s=0.0,
            items=[],
            attempts=[],
            pending=None,
            settings=dict(settings),
        )
        self._commit()
        write_json(self.index, dict(id=key, folder=str(self.folder)))

    def _commit(self):
        self.data["last_s"] = self.elapsed()
        write_json(self.folder / "round.json", self.data)

    def check(self):
        if not self.running:
            raise RuntimeError("尚未开始比赛或本轮已结束")
        if self.elapsed() >= LIMIT_SECONDS:
            raise TimeLimit("600 秒已到，未完成工件不计入成绩")

    def begin_piece(self, settings, retry=False):
        self.check()
        d = self.data
        if d["pending"] is not None:
            raise RuntimeError("一件工件正在测量")
        if settings != d["settings"]:
            raise ValueError("本轮的标定、相机、曝光、步距或补偿设置已改变")
        i = len(d["items"]) + (0 if retry else 1)
        if not 1 <= i <= 3:
            raise ValueError("无可重测的工件或已完成三件")
        d["pending"] = dict(number=i, start_s=self.elapsed(), retry=bool(retry))
        self._commit()
        return i

    def accept(self, result):
        d = self.data
        if not self.running or not d["pending"]:
            raise RuntimeError("没有等待中的工件")
        self.check()
        meta = result.report
        if meta["synthetic"] != self.synthetic or meta.get("replayed"):
            raise ValueError("离线、回放及现场成绩不得混用")
        if not self.synthetic:
            acq = meta.get("acquisition", {})
            if (
                acq.get("status") != "complete"
                or acq.get("mode") != "measure"
                or acq.get("synthetic") is not False
                or not acq.get("run_id")
            ):
                raise ValueError("该工件没有完整实机采集记录")
            if any(a.get("run_id") == acq["run_id"] for a in d["attempts"]):
                raise ValueError("一份采集不能计分两次")
        raw = float(meta["volume_cm3"])
        value = float(meta.get("display_cm3", raw))
        if not all(math.isfinite(x) and x > 0 for x in (raw, value)):
            raise ValueError("工件体积无效")
        end = self.elapsed()
        if end >= LIMIT_SECONDS:
            raise TimeLimit("本件超时")
        item = dict(
            **d["pending"],
            finish_s=end,
            duration_s=end - d["pending"]["start_s"],
            raw_cm3=raw,
            value_cm3=value,
            slices_cm3=meta["slices_mm3"] / 1000,
            mesh_cm3=meta["mesh_mm3"] / 1000,
            corrected=meta.get("correction", {}).get("applied", False),
            spread_pct=meta["spread_pct"],
            missing_pct=meta["missing_fraction"] * 100,
            warnings=meta["warnings"],
            run_id=meta.get("acquisition", {}).get("run_id"),
            folder=str(result.folder),
            source=meta["source"],
        )
        d["attempts"].append(item)
        d["pending"] = None
        d["items"] = [*d["items"][: item["number"] - 1], item]
        if len(d["items"]) == 3:
            d["status"] = "review" if any(i["warnings"] for i in d["items"]) else "complete"
            d["last_s"] = end
        self._commit()
        self.export()
        return item

    def fail(self, reason):
        if not self.running:
            return
        d = self.data
        if d["pending"]:
            d["attempts"].append(dict(**d["pending"], error=str(reason), finish_s=self.elapsed()))
            d["pending"] = None
        if self.elapsed() >= LIMIT_SECONDS:
            self.finish("timeout")
        else:
            self._commit()

    def finish(self, reason):
        if reason not in ("timeout", "aborted", "clock_error"):
            raise ValueError("非法状态")
        if not self.running:
            return
        if reason == "timeout" and self.elapsed() < LIMIT_SECONDS:
            raise RuntimeError("计时仍在进行")
        if self.data.get("pending"):
            self.data["attempts"].append(
                dict(**self.data["pending"], error=reason, finish_s=self.elapsed())
            )
            self.data["pending"] = None
        self.data["last_s"] = self.elapsed()
        self.data["status"] = reason
        self._commit()
        self.export()

    def export(self):
        d = self.data
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(
            [
                "类型",
                "轮次状态",
                "工件序号",
                "主值 cm³",
                "采用值 cm³",
                "补偿",
                "分层 cm³",
                "网格 cm³",
                "缺测 %",
                "三法极差 %",
                "本件秒数",
                "累计秒数",
                "复核提示",
            ]
        )
        for r in d["items"]:
            writer.writerow(
                [
                    "模拟" if self.synthetic else "现场",
                    d["status"],
                    r["number"],
                    *[f"{r[k]:.5f}" for k in ("raw_cm3", "value_cm3")],
                    "是" if r["corrected"] else "否",
                    *[
                        f"{r[k]:.5f}"
                        for k in (
                            "slices_cm3",
                            "mesh_cm3",
                            "missing_pct",
                            "spread_pct",
                            "duration_s",
                            "finish_s",
                        )
                    ],
                    " · ".join(r["warnings"]),
                ]
            )
        from .reporting import contest_report

        # Excel or a PDF reader can hold the previous summary open while the
        # next reading arrives. Never turn an accepted measurement into a retry.
        def save(folder):
            write_text(folder / "三件汇总.csv", "\ufeff" + out.getvalue())
            pdf = contest_report(d, folder)
            if pdf is None and (folder / "三件汇总.pdf").exists():
                raise PermissionError("无法更新上一份 PDF")
            return "" if pdf is not None else "PDF 未生成，请查看汇总表和导出提示。"

        alt = ""
        try:
            note = save(self.folder)
        except OSError:
            try:
                alt = "汇总副本_" + datetime.now().strftime("%H%M%S_%f")
                note = "原汇总被占用，已另存最新副本。" + save(self.folder / alt)
            except OSError:
                logging.exception("Could not write the optional contest summary")
                alt = ""
                note = "汇总导出失败，测量已保存在 round.json。"
        d.update(export_subfolder=alt, export_note=note)
        try:
            write_json(self.folder / "round.json", d)
        except OSError:
            logging.warning("Updated export status could not be written")

"""Optional, verifiable scale correction, never trained using the test workpiece.

A protocol signature includes camera, calibration files and acquisition settings.
Real models accept matching original measurement reports, never simulation or
replays of the same acquisition as independent references.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from opto3d import ALGORITHM_VERSION
from opto3d.utils.atomic import write_json, write_text

SCHEMA = "opto3d-scale-1"
CALIBRATION = (
    "calib_camera.yaml",
    "calib_laser_a.yaml",
    "calib_laser_b.yaml",
    "calib_axis.yaml",
    "laser_stage1.yaml",
    "calib_stage2.yaml",
)


def fingerprint(folder):
    h = hashlib.sha256()
    for name in CALIBRATION:
        h.update(name.encode("ascii") + b"\0")
        h.update((Path(folder) / name).read_bytes())
    return h.hexdigest()


def signature(report):
    acq = report.get("acquisition", {})
    required = ("serial", "calibration_id", "step_deg", "exposure_us", "gain_db")
    if (
        not isinstance(acq, dict)
        or acq.get("status") != "complete"
        or not all(k in acq for k in required)
        or not acq.get("serial")
        or not acq.get("calibration_id")
        or not acq.get("run_id")
    ):
        return None
    numeric = ("radius_mm", "pitch_mm", "support_mm", "base_tolerance_mm")
    try:
        if (
            not all(math.isfinite(report[k]) and report[k] > 0 for k in numeric)
            or not isinstance(report["angular_support"], bool)
            or acq["step_deg"] not in (0.25, 0.5)
            or acq["step_deg"] != report["step_deg"]
            or not 50 <= acq["exposure_us"] <= 30000
            or not math.isfinite(acq["gain_db"])
            or not all(
                isinstance(acq[k], str) and acq[k].strip()
                for k in ("serial", "calibration_id", "run_id")
            )
            or acq["serial"] in ("SIMULATOR", "SIM-E2", "SIMULATED-OPTICS")
        ):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return {
        **{k: acq[k] for k in required},
        **{
            k: report.get(k)
            for k in ("radius_mm", "pitch_mm", "support_mm", "angular_support", "base_tolerance_mm")
        },
        "algorithm": report.get("algorithm"),
    }


@dataclass(frozen=True)
class Reference:
    sample_id: str
    split: str
    truth_cm3: float
    measured_cm3: float
    run_id: str


def collect_reference(sample_id, split, truth, report):
    if (
        report.get("synthetic") is not False
        or report.get("assessment") != "measured"
        or report.get("acquisition", {}).get("synthetic") is not False
        or report.get("acquisition", {}).get("mode") != "measure"
        or report.get("warnings") != []
        or report.get("replayed") is not False
    ):
        raise ValueError("只接受无复核告警的真实首测报告，不使用模拟、复算或待复核值")
    sig = signature(report)
    if not sig or sig["algorithm"] not in ("E2", "E3", ALGORITHM_VERSION):
        raise ValueError("报告缺少有效算法版本、测量条件或标定标识")
    measured = float(report["height_mm3"]) / 1000
    if not math.isclose(measured, report["volume_cm3"], abs_tol=1e-8):
        raise ValueError("原始主值和报告单位不一致")
    return (
        Reference(
            sample_id.strip(), split, float(truth), measured, report["acquisition"]["run_id"]
        ),
        sig,
    )


def template(path):
    return write_text(path, "\ufeffsample_id,split,truth_cm3,report_path\n")


def read_table(path):
    path = Path(path)
    values = []
    common = None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["sample_id", "split", "truth_cm3", "report_path"]:
            raise ValueError("请按模板表头填写标准件数据")
        for line, row in enumerate(reader, 2):
            try:
                record = json.loads((path.parent / row["report_path"].strip()).read_text("utf8"))
                ref, sig = collect_reference(
                    row["sample_id"], row["split"], row["truth_cm3"], record
                )
            except (TypeError, AttributeError, KeyError, ValueError, OSError) as exc:
                raise ValueError(f"标准件表第 {line} 行 · {exc}") from exc
            if common is not None and common != sig:
                raise ValueError("不能混用不同相机、标定、步距、曝光或积分条件")
            common = sig
            values.append(ref)
    return values, common


def fit_scale(references, scope, *, synthetic=False):
    references = list(references)
    groups = {}
    runs = set()
    for item in references:
        if (
            not isinstance(item.sample_id, str)
            or not item.sample_id
            or not item.sample_id[0].isalnum()
            or len(item.sample_id) > 80
            or not item.sample_id.isprintable()
            or item.split not in ("train", "check")
            or not item.run_id
            or item.run_id in runs
            or not 50 <= item.truth_cm3 <= 800
            or not 0 < item.measured_cm3 < 1000
        ):
            raise ValueError("编号、分组、真值范围或扫描唯一性不符合要求")
        runs.add(item.run_id)
        records = groups.setdefault(item.sample_id.strip().casefold(), [])
        if records and (records[0].split != item.split or records[0].truth_cm3 != item.truth_cm3):
            raise ValueError("同一个标准件不能跨组或使用不同真值")
        records.append(item)

    def select(label):
        return np.asarray(
            [
                (v[0].truth_cm3, np.median([r.measured_cm3 for r in v]))
                for v in groups.values()
                if v[0].split == label
            ],
            float,
        )

    train = select("train")
    check = select("check")
    if len(train) < 4 or len(check) < 2:
        raise ValueError("至少 4 个拟合标准件和 2 个独立验证件，重复测量只算一件")
    if len(np.unique(train[:, 0])) < 3 or train[:, 0].max() < 1.5 * train[:, 0].min():
        raise ValueError("标准件体积跨度不足")
    low, high = train[:, 1].min(), train[:, 1].max()
    if np.any((check[:, 1] < low) | (check[:, 1] > high)):
        raise ValueError("验证件超出拟合标准件的实测范围")
    factor = float(np.median(train[:, 0] / train[:, 1]))
    if not 0.95 <= factor <= 1.05:
        raise ValueError("比例偏差超过 5%，应先检查光路、单位及标定")

    def stats(data):
        before = 100 * (data[:, 1] / data[:, 0] - 1)
        after = 100 * (factor * data[:, 1] / data[:, 0] - 1)
        return dict(
            before_rms_pct=float(np.sqrt(np.mean(before**2))),
            after_rms_pct=float(np.sqrt(np.mean(after**2))),
            before_max_pct=float(np.max(abs(before))),
            after_max_pct=float(np.max(abs(after))),
            n=len(data),
        )

    fit = stats(train)
    validation = stats(check)
    if (
        fit["after_rms_pct"] >= fit["before_rms_pct"]
        or validation["after_rms_pct"] >= validation["before_rms_pct"]
        or validation["after_max_pct"] > validation["before_max_pct"]
    ):
        raise ValueError("独立验证未改善或最大误差变大，未启用补偿")
    return dict(
        schema=SCHEMA,
        synthetic=synthetic,
        signature=scope,
        factor=factor,
        min_cm3=float(low),
        max_cm3=float(high),
        training=fit,
        validation=validation,
        references=[asdict(item) for item in references],
    )


def demonstration():
    refs = []
    for i, (truth, err) in enumerate(
        [(55, 1.1), (115, 0.9), (360, 1.05), (780, 0.95), (92, 1.07), (442, 0.93), (680, 1.04)]
    ):
        refs.append(
            Reference(
                f"示例{i+1}",
                "train" if i < 4 else "check",
                truth,
                truth * (1 + err / 100),
                f"SIM-{i}",
            )
        )
    return fit_scale(refs, None, synthetic=True)


def validated(model):
    if (
        model.get("schema") != SCHEMA
        or model.get("synthetic") is not False
        or not model.get("signature")
    ):
        raise ValueError("不允许启用示例或未知模型")
    expected = fit_scale([Reference(**r) for r in model["references"]], model["signature"])
    if expected != model:
        raise ValueError("补偿参数与原始标准件不一致")
    return expected


def export_validation(folder, model):
    """Write each independent specimen once, with all run IDs retained in JSON."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    buckets = {}
    for row in model["references"]:
        buckets.setdefault(row["sample_id"].strip().casefold(), []).append(row)
    out = io.StringIO(newline="")
    table = csv.writer(out)
    table.writerow(
        [
            "来源",
            "编号",
            "分组",
            "重复次数",
            "真值 cm³",
            "原始中位数 cm³",
            "应用系数后 cm³",
            "原偏差 %",
            "校正后偏差 %",
        ]
    )
    for values in buckets.values():
        source = values[0]
        truth = source["truth_cm3"]
        raw = float(np.median([r["measured_cm3"] for r in values]))
        corrected = raw * model["factor"]
        table.writerow(
            [
                "演练" if model["synthetic"] else "实测",
                source["sample_id"],
                "独立验证" if source["split"] == "check" else "拟合",
                len(values),
                *[
                    f"{q:.6f}"
                    for q in (
                        truth,
                        raw,
                        corrected,
                        100 * (raw / truth - 1),
                        100 * (corrected / truth - 1),
                    )
                ],
            ]
        )
    write_text(folder / "逐件偏差.csv", "\ufeff" + out.getvalue())
    write_json(folder / "验证记录.json", model)
    return folder


def apply_scale(report, model):
    raw = report["volume_cm3"]
    report["display_cm3"] = raw
    report["correction"] = {"applied": False, "reason": "未启用"}
    if model is None:
        return
    reason = None
    if model.get("synthetic") is not False:
        reason = "演示模型不得用于测量"
    elif (
        report.get("synthetic") is not False
        or report["assessment"] != "measured"
        or report["warnings"]
    ):
        reason = "模拟或待复核数据"
    elif report.get("acquisition", {}).get("synthetic") is not False:
        reason = "没有真实采集来源"
    elif report.get("replayed") and report.get("acquisition", {}).get(
        "acquisition_algorithm"
    ) != report.get("algorithm"):
        reason = "旧版或外部采集，保留独立复算值"
    elif signature(report) != model["signature"]:
        reason = "测量条件或标定已变化"
    elif any(x["run_id"] == report["acquisition"]["run_id"] for x in model["references"]):
        reason = "标准件自身记录"
    elif not model["min_cm3"] <= raw <= model["max_cm3"]:
        reason = "超出已验证范围"
    if reason:
        report["correction"]["reason"] = reason
    else:
        report["display_cm3"] = raw * model["factor"]
        report["correction"] = dict(
            applied=True,
            factor=model["factor"],
            validation=model["validation"],
            verified_range_cm3=[model["min_cm3"], model["max_cm3"]],
        )


class ScaleStore:
    def __init__(self, root):
        self.root = Path(root) / "标准件补偿"
        self.path = self.root / "active.json"

    def load(self):
        if not self.path.is_file():
            return None
        state = json.loads(self.path.read_text("utf8"))
        if state.get("enabled") is False:
            return None
        return validated(state["model"])

    def enable(self, model):
        checked = validated(model)
        write_json(self.root / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"), checked)
        write_json(self.path, dict(enabled=True, model=checked))

    def disable(self):
        write_json(self.path, dict(enabled=False))

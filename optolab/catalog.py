"""Read-only import and statistics for independent Opto3D acquisitions.

A report is a measurement result, not proof of the workpiece's identity. People
explicitly group their physical replicates. A replay can be inspected but never
increases the number of independent acquisitions.
"""

from __future__ import annotations
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import statistics

from opto3d.scanning.diagnostics import scan_record

CASE_NAMES = {
    "A_cylinder": "圆柱",
    "A_cube": "方体",
    "A_cone": "圆锥",
    "B_pockets": "孔槽方体",
    "B_through": "偏心通孔",
    "C_freeform": "起伏曲面",
    "X02_HoleSlotGauge": "X02 孔槽试块",
    "X03_FreeformTest": "X03 倒扣试块",
}
IGNORE = {
    ".git",
    ".idea",
    ".venv",
    "venv",
    "__pycache__",
    "_internal",
    "node_modules",
    "cad",
    "firmware",
    "hardware",
    "calibration",
    "标定版本",
    "标定采集",
}
MAX_JSON = 4 * 1024**2


def _bytes(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_JSON:
        raise ValueError("文件为空、过大或不是常规文件")
    with path.open("rb") as f:
        raw = f.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("文件过大")
    return raw


def _decode(raw):
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("JSON 记录格式无效") from exc
    if not isinstance(value, dict):
        raise ValueError("需要对象格式的记录")
    return value


def read_json(path):
    return _decode(_bytes(path))


def location(path):
    # Use byte digests to invalidate annotations after changes to a report.
    return hashlib.sha256(_bytes(path)).hexdigest()


def inspect_tree(root, *, check=lambda: None, max_depth=10):
    """Walk user-selected directories only. Never descend through junctions or symlinks."""
    root = Path(root).resolve(strict=True)
    if not root.is_dir() or root.parent == root:
        raise ValueError("请选测量数据目录或其中一件工件的结果目录")
    pending = [(root, 0)]
    n = 0
    while pending:
        check()
        path, depth = pending.pop()
        n += 1
        if n > 20000:
            raise ValueError("目录过多，请缩小到本次实验的文件夹")
        children = []
        files = set()
        try:
            with os.scandir(path) as it:
                for p in it:
                    if p.name.startswith(".") or p.is_symlink():
                        continue
                    if p.is_dir(follow_symlinks=False):
                        if depth < max_depth and p.name not in IGNORE:
                            if (
                                os.name == "nt"
                                and p.stat(follow_symlinks=False).st_file_attributes & 0x400
                            ):
                                continue
                            children.append((Path(p.path), depth + 1))
                    elif p.is_file(follow_symlinks=False):
                        files.add(p.name)
        except OSError as exc:
            if path == root:
                raise
            yield path, set(), str(exc)
            continue
        yield path, files, None
        pending.extend(sorted(children, reverse=True))


def number(value, name, *, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + "不是数值")
    if (
        not math.isfinite(value)
        or (minimum is not None and value < minimum)
        or (maximum is not None and value > maximum)
    ):
        raise ValueError(name + "超出合理范围")
    return float(value)


def _text(v):
    return v.strip() if isinstance(v, str) else ""


@dataclass(frozen=True)
class Record:
    folder: Path
    title: str
    digest: str
    version: str
    origin: str
    case: str
    run_id: str
    fingerprint: str
    acquisition: dict
    signature: tuple | None
    replay: bool
    warnings: tuple
    reasons: tuple
    volumes: tuple[float, float, float]
    spread: float
    missing: float
    pitch: float
    has_grid: bool
    truth: float | None
    elapsed: float
    raw: dict = field(repr=False, compare=False)

    @property
    def value(self):
        return self.volumes[0]

    @property
    def synthetic(self):
        return self.origin == "模拟"

    @property
    def eligible(self):
        return not self.reasons

    @property
    def label(self):
        return self.acquisition.get("started_at", "") or self.title

    def unchanged(self):
        if location(self.folder / "report.json") != self.digest:
            raise ValueError("报告已变化，请刷新目录后重试")


def load_record(folder, base=None):
    folder = Path(folder)
    file = folder / "report.json"
    raw = _bytes(file)
    data = _decode(raw)
    digest = hashlib.sha256(raw).hexdigest()
    version = _text(data.get("algorithm"))
    if not version or len(version) > 30:
        raise ValueError("缺少算法版本")
    values = tuple(
        number(data.get(k), k, minimum=1.0e-9, maximum=1.0e9) / 1000
        for k in ("height_mm3", "slices_mm3", "mesh_mm3")
    )
    if not math.isclose(values[0], number(data.get("volume_cm3"), "主值"), abs_tol=1.0e-7):
        raise ValueError("高度场体积的两个单位不一致")
    missing = number(data.get("missing_fraction"), "缺测率", minimum=0, maximum=1) * 100
    spread = (max(values) - min(values)) / values[0] * 100
    if not math.isclose(spread, number(data.get("spread_pct"), "三法极差"), abs_tol=1.0e-5):
        raise ValueError("三法体积与极差记录不一致")
    pitch = number(data.get("pitch_mm"), "网格间距", minimum=0.0001, maximum=100)
    warnings = data.get("warnings")
    if not isinstance(warnings, list) or not all(
        isinstance(s, str) and 0 < len(s) <= 2000 for s in warnings
    ):
        raise ValueError("复核记录无效")
    a = data.get("acquisition", {})
    if not isinstance(a, dict):
        raise ValueError("采集记录无效")
    if not isinstance(data.get("synthetic"), bool) or not isinstance(data.get("replayed"), bool):
        raise ValueError("缺少数据来源或复算标识")
    synthetic = data["synthetic"]
    serial = _text(a.get("serial"))
    if ("synthetic" in a and a["synthetic"] is not synthetic) or (
        not synthetic
        and (
            serial.upper().startswith("SIM-")
            or serial.upper().startswith("SIMULAT")
            or data.get("assessment") == "simulation"
            or "truth_mm3" in data
        )
    ):
        raise ValueError("模拟标记与数据来源矛盾")
    origin = (
        "模拟" if synthetic else ("实采" if serial and a.get("synthetic") is False else "来源未核")
    )
    case = (_text(a.get("case")) or _text(data.get("source"))) if synthetic else ""
    run = _text(a.get("run_id"))
    reasons = []
    if data["replayed"]:
        reasons.append("同圈复算")
    if warnings or data.get("assessment") == "review" or spread > 0.5 or missing > 0.2:
        reasons.append("需复核")
    if not synthetic and data.get("assessment") != "measured" and not reasons:
        reasons.append("未确认首测")
    if a.get("controller") == "E6" or "controller_record" in a:
        scan_record(a, data.get("positions"))
    if a.get("status") != "complete" or a.get("mode") != "measure" or a.get("analysis_error"):
        reasons.append("非完整测量")
    if not run or origin == "来源未核":
        reasons.append("无独立采集标识")
    calibration = _text(a.get("calibration_id"))
    signature = None
    step = data.get("step_deg")
    if (
        step in (0.25, 0.5, 1.0)
        and not isinstance(step, bool)
        and a.get("step_deg") == step
        and a.get("positions") == a.get("completed") == data.get("positions") == int(360 / step)
        and calibration
        and serial
        and isinstance(data.get("angular_support"), bool)
        and a.get("exposure_us") is not None
        and a.get("gain_db") is not None
    ):
        signature = (
            origin,
            case,
            version,
            serial,
            calibration,
            step,
            pitch,
            number(data.get("radius_mm"), "半径", minimum=0.01),
            number(data.get("support_mm"), "支持距离", minimum=1.0e-6),
            number(data.get("base_tolerance_mm"), "基准容差", minimum=0),
            data["angular_support"],
            number(a["exposure_us"], "曝光", minimum=0.001),
            number(a["gain_db"], "增益"),
            a.get("controller") if isinstance(a.get("controller"), str) else "",
        )
    else:
        reasons.append("测量条件不全")
    if step == 1:
        reasons.append("预览步距")
    title = folder.name
    if title == "result" or title == "结果":
        title = folder.parent.name
    if not title:
        title = "工件"
    truth = (
        number(data["truth_mm3"], "模拟真值", minimum=0.001) / 1000
        if synthetic and "truth_mm3" in data
        else None
    )
    fingerprint = _text(a.get("profiles_sha256")) or _text(a.get("manifest_sha256"))
    return Record(
        folder,
        title,
        digest,
        version,
        origin,
        case,
        run,
        fingerprint,
        a,
        signature,
        data["replayed"],
        tuple(warnings),
        tuple(reasons),
        values,
        spread,
        missing,
        pitch,
        (folder / "height.npz").is_file(),
        truth,
        number(data.get("elapsed_s", 0), "计算耗时", minimum=0),
        data,
    )


@dataclass(frozen=True)
class Problem:
    folder: Path
    kind: str
    text: str
    data: dict = field(default_factory=dict)


@dataclass
class Catalog:
    root: Path
    records: list[Record]
    problems: list[Problem]
    scans: list[Path] = field(default_factory=list)

    @classmethod
    def open(cls, root, *, check=lambda: None):
        records = []
        problems = []
        scans = []
        root = Path(root).resolve(strict=True)
        for folder, names, err in inspect_tree(root, check=check):
            if err:
                problems.append(Problem(folder, "目录", err))
                continue
            if "report.json" in names:
                try:
                    records.append(load_record(folder, root))
                except (OSError, ValueError, TypeError, OverflowError) as exc:
                    problems.append(Problem(folder, "报告无效", str(exc)))
            if "session.json" in names:
                try:
                    info = read_json(folder / "session.json")
                    if info.get("status") != "complete" or info.get("analysis_error"):
                        msg = info.get("error") or info.get("analysis_error") or "没有完整一圈数据"
                        problems.append(Problem(folder, "采集未完成", str(msg), info))
                    else:
                        if info.get("controller") == "E6" or "controller_record" in info:
                            scan_record(info, info.get("completed"))
                        if info.get("mode") == "measure" and "scan.csv" in names:
                            scans.append(folder / "scan.csv")
                except (OSError, ValueError, TypeError) as exc:
                    problems.append(Problem(folder, "采集记录", str(exc)))
            elif "incomplete.csv" in names or "incomplete.npz" in names:
                problems.append(Problem(folder, "采集未完成", "只有未完成文件"))
        return cls(root, records, problems, scans)


@dataclass(frozen=True)
class Series:
    chosen: tuple[int, ...]
    counted: tuple[int, ...]
    excluded: dict[int, str]
    reference: float | None
    mean: float | None
    deviation: float | None
    span: float | None
    cv_pct: float | None
    bias_pct: float | None
    rmse: float | None
    note: str

    def error(self, value):
        return (value / self.reference - 1) * 100 if self.reference else None


def summarize(records, chosen, reference=None):
    """Use uncorrected cm³. Never infer agreement just from a shared directory."""
    if reference is not None:
        reference = number(reference, "参考体积", minimum=0.000001, maximum=1.0e6)
    ids = tuple(dict.fromkeys(chosen))
    if any(not isinstance(i, int) or not 0 <= i < len(records) for i in ids):
        raise ValueError("选择的记录已改变")
    excluded = {}
    valid = []
    for i in ids:
        r = records[i]
        if r.reasons:
            excluded[i] = "、".join(r.reasons)
        else:
            valid.append(i)
    modes = {records[i].origin for i in ids}
    cases = {records[i].case for i in ids if records[i].case}
    msg = ""
    if len(modes) > 1:
        msg = "不能混用模拟、实采或来源未核的记录"
    elif len(cases) > 1:
        msg = "请先选同一种模拟工件"
    elif len({records[i].signature for i in valid}) > 1:
        msg = "测量条件不一致，请分开比较相机、标定、版本、曝光和步距"
    if msg:
        excluded.update({i: msg for i in valid})
        valid = []
    counted = []
    seen = {}
    duplicates = {}
    for i in valid:
        r = records[i]
        for key in [("run", r.run_id), ("archive", r.fingerprint)]:
            if key[1]:
                duplicates.setdefault(key, []).append(i)
    conflicts = set()
    for items in duplicates.values():
        if len(items) > 1 and len({records[j].volumes for j in items}) > 1:
            conflicts.update(items)
    for i in valid:
        r = records[i]
        keys = [("run", r.run_id), ("archive", r.fingerprint)]
        if i in conflicts:
            excluded[i] = "同一采集标识出现不同主记录"
        elif any(k in seen for k in keys if k[1]):
            excluded[i] = "重复采集记录"
        else:
            counted.append(i)
            seen.update({k: i for k in keys if k[1]})
    values = [records[i].value for i in counted]
    mean = statistics.fmean(values) if values else None
    sd = statistics.stdev(values) if len(values) > 1 else None
    span = max(values) - min(values) if len(values) > 1 else None
    cv = sd / mean * 100 if sd is not None else None
    bias = (mean / reference - 1) * 100 if mean and reference else None
    rmse = (
        math.sqrt(statistics.fmean((v - reference) ** 2 for v in values))
        if values and reference
        else None
    )
    if not msg:
        if not ids:
            msg = "勾选同一工件的测量记录"
        elif not len(values):
            msg = "选中记录均不满足独立首测要求"
        elif len(values) == 1:
            msg = "只有一次独立首测，不能计算重复性"
        else:
            msg = f"计入 {len(values)} 次独立首测"
    return Series(ids, tuple(counted), excluded, reference, mean, sd, span, cv, bias, rmse, msg)


def resolve_selection(catalog, plan):
    """Restore only exact reports. A plan can select loaded files, never cause arbitrary reads."""
    if not isinstance(plan, dict) or plan.get("format") != "optolab-plan-1":
        raise ValueError("文件不是本版复测方案")
    available = {
        (r.folder.relative_to(catalog.root).as_posix(), r.digest): i
        for i, r in enumerate(catalog.records)
    }
    try:
        chosen = [available[(q["relative"], q["digest"])] for q in plan["records"]]
        name = _text(plan["name"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("选中的报告已移动或改变，请重新选择测量目录") from exc
    if not name or len(name) > 80 or len(set(chosen)) != len(chosen) or not chosen:
        raise ValueError("方案中的工件或报告列表无效")
    return name, summarize(catalog.records, chosen, plan.get("reference_cm3"))


def selection(catalog, name, series):
    if not name.strip() or len(name) > 80 or not series.chosen:
        raise ValueError("请填写本组工件名称并选择报告")
    items = []
    for i in series.chosen:
        r = catalog.records[i]
        r.unchanged()
        items.append(dict(relative=r.folder.relative_to(catalog.root).as_posix(), digest=r.digest))
    return {
        "format": "optolab-plan-1",
        "name": name.strip(),
        "reference_cm3": series.reference,
        "records": items,
    }

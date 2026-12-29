"""New, local-only HTML/CSV evidence. No modification of source measurements."""

from __future__ import annotations
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from html import escape
import csv
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from opto3d.utils.atomic import write_json
from opto3d.utils.image_io import save_lossless_image

from .catalog import selection
from .surface import write_surface


def fmt(x, d=3, signed=False):
    if x is None:
        return "—"
    return format(x, ("+" if signed else "") + f".{d}f")


def safe_cell(v):
    if isinstance(v, str) and v.lstrip().startswith(("=", "-", "+", "@")):
        return "'" + v
    return v


@contextmanager
def destination(parent, name):
    base = Path(parent)
    if not base.is_dir():
        raise ValueError("请选择一个保存目录")
    path = base / (name + "_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    with TemporaryDirectory(prefix=".writing_", dir=base) as tmp:
        stage = Path(tmp) / "data"
        stage.mkdir()
        yield stage, path
        if path.exists():
            raise FileExistsError(path)
        stage.rename(path)


def _trend(values, reference=None):
    """Print the same uncorrected, accepted readings as the desktop trend."""
    if len(values) < 2:
        return ""
    limits = values + ([reference] if reference is not None else [])
    gap = max(0.015, 0.22 * (max(limits) - min(limits)))
    low = min(limits) - gap
    high = max(limits) + gap

    def y(v):
        return 217 - 153 * (v - low) / (high - low)

    def x(i):
        return 103 + 818 * i / (len(values) - 1)

    parts = [
        '<svg viewBox="0 0 1000 260" style="width:100%;display:block;break-inside:avoid;font-size:14px" role="img" aria-label="独立首测体积趋势">',
        '<text x="4" y="26" font-size="17" font-weight="600" fill="#153949">独立首测体积  /  cm³</text>',
    ]
    for i in range(4):
        v = low + (high - low) * i / 3
        parts.append(
            f'<path stroke="#dae5e9" d="M98 {y(v)}h832"/><text fill="#576e7a" text-anchor="end" x="88" y="{y(v)+5}">{v:.4f}</text>'
        )
    for v, c, pos, title in [
        (sum(values) / len(values), "#577fa6", 678, "均值"),
        (reference, "#df8528", 800, "参考体积"),
    ]:
        if v is not None:
            parts.append(
                f'<path stroke="{c}" stroke-width="1.6" stroke-dasharray="7 4" d="M98 {y(v)}h832 M{pos} 20h32"/><text x="{pos+40}" y="25" fill="#436275">{title}</text>'
            )
    coords = " ".join(f"{x(i):.3f},{y(v):.3f}" for i, v in enumerate(values))
    parts.append(
        f'<polygon fill="#0d8c77" opacity=".06" points="103,217 {coords} 921,217"/><polyline points="{coords}" fill="none" stroke-width="2.4" stroke="#08766b"/>'
    )
    for i, v in enumerate(values):
        if len(values) <= 50:
            parts.append(
                f'<circle fill="#04796e" stroke="white" stroke-width="1.8" r="5" cx="{x(i)}" cy="{y(v)}"/>'
            )
        if len(values) <= 9:
            parts.append(
                f'<text font-weight="600" fill="#056861" x="{x(i)}" text-anchor="middle" y="{y(v)-14}">{v:.5f}</text>'
            )
        if i % max(1, math.ceil(len(values) / 16)) == 0:
            parts.append(
                f'<text x="{x(i)}" text-anchor="middle" y="241" fill="#56707f">{i+1}</text>'
            )
    return "".join(parts) + "</svg>"


def report(folder, title, tag, metrics, head, rows, notes, *, picture=None, chart=""):
    with (folder / "明细.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(head)
        for row in rows:
            writer.writerow([safe_cell(x) for x in row])
    txt = lambda x: escape(str(x))
    cards = "".join(f"<div><small>{txt(k)}</small><b>{txt(v)}</b></div>" for k, v in metrics)
    thead = "".join(f"<th>{txt(k)}</th>" for k in head)
    tr = "".join("<tr>" + "".join(f"<td>{txt(v)}</td>" for v in line) + "</tr>" for line in rows)
    image = ""
    if picture:
        import base64

        encoded = base64.b64encode((folder / picture).read_bytes()).decode("ascii")
        image = f'<img alt="对照图" src="data:image/png;base64,{encoded}">'
    tips = "".join(f"<li>{txt(k)}</li>" for k in notes if k)
    link = (
        '<a href="三维复核.html" style="color:#006d63;font-weight:600">打开三维复核与截面 →</a>'
        if (folder / "三维复核.html").is_file()
        else ""
    )
    doc = f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline';base-uri 'none'">
<title>{txt(title)}</title><style>
*{{box-sizing:border-box}}body{{background:#eff4f6;color:#183344;font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif;margin:0}}
article{{max-width:1200px;margin:26px auto;background:white;padding:34px;border-top:5px solid #087973;border-radius:9px}}
header{{border-bottom:1px solid #d7e2e7;padding-bottom:20px}}h1{{font-size:24px;margin:7px 0}}small{{color:#586e7e}}
aside{{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0}}aside div{{background:#ebf5f4;border-radius:8px;flex:1;min-width:165px;padding:10px 16px}}b{{display:block;color:#026962;font-size:20px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{padding:9px 11px;text-align:left;border-bottom:1px solid #dbe5e7;white-space:nowrap}}th{{background:#1c4254;color:white}}
section{{overflow-x:auto}}li{{margin:5px 0}}img{{display:block;margin:16px auto;max-width:100%;max-height:520px;border:1px solid #cbd9dd;border-radius:9px}}
@media print{{article{{margin:0;padding:0}}body{{background:white}}section{{overflow:visible}}th,td{{white-space:normal;font-size:10px;padding:4px}}tr,aside,img{{break-inside:avoid}}*{{print-color-adjust:exact}}}}
</style></head><body><article><header><small>光测实验室　 /　{txt(tag)}</small>
<h1>{txt(title)}</h1><small>{datetime.now().strftime('%Y-%m-%d %H:%M')}　 ·　独立离线分析</small></header>
<aside>{cards}</aside>{link}{chart}{image}<section><table><thead><tr>{thead}</tr></thead><tbody>{tr}</tbody></table></section>
<ul>{tips}</ul><small>原始文件保持不变。统计结果只适用于本次纳入的记录。</small></article></body></html>"""
    (folder / "实验报告.html").write_text(doc, encoding="utf8")


def save_series(parent, catalog, name, series):
    plan = selection(catalog, name, series)
    with destination(parent, "复测统计") as (stage, path):
        write_json(stage / "复测方案.json", plan)
        write_json(stage / "统计.json", asdict(series))
        stats = [
            ("独立记录", len(series.counted)),
            ("平均体积 / cm³", fmt(series.mean, 5)),
            ("样本标准差 / cm³", fmt(series.deviation, 5)),
            (
                "平均相对偏差",
                fmt(series.bias_pct, 4, True) + "%" if series.bias_pct is not None else "未设真值",
            ),
        ]
        header = [
            "记录",
            "来源",
            "原始主值/cm³",
            "分层/cm³",
            "网格/cm³",
            "相对偏差/%",
            "缺测/%",
            "计入状态",
        ]
        items = []
        for i in series.chosen:
            r = catalog.records[i]
            items.append(
                [
                    r.title,
                    r.origin,
                    *[fmt(v, 6) for v in r.volumes],
                    fmt(series.error(r.value), 5, True),
                    fmt(r.missing, 5),
                    series.excluded.get(i, "计入"),
                ]
            )
        kinds = sorted({catalog.records[i].origin for i in series.chosen})
        notes = [
            series.note,
            "统计采用未补偿高度场主值。样本标准差以 n−1 为分母，同一圈的复算不增加样本数。",
            f"参考体积 {fmt(series.reference,6)} cm³　极差 {fmt(series.span,6)} cm³　变异系数 {fmt(series.cv_pct,5)}%　均方根误差 {fmt(series.rmse,6)} cm³",
            "工件身份由使用者确认。样本少于两次时不报告重复性。",
        ]
        chart = _trend([catalog.records[i].value for i in series.counted], series.reference)
        report(
            stage,
            name.strip() + " · 复测统计",
            " / ".join(kinds),
            stats,
            header,
            items,
            notes,
            chart=chart,
        )
    return path


def difference_image(diff, threshold, view="delta"):
    """Rows increase towards +Y in measurement arrays and downwards on screen."""
    a = diff.reference
    if view in ("a", "b"):
        grid = a.z if view == "a" else diff.aligned
        domain = a.domain if view == "a" else diff.domain
        vmax = max(float(np.nanmax(a.z)), float(np.nanmax(diff.aligned)), 1)
        img = cv2.applyColorMap(
            np.clip(np.nan_to_num(grid, nan=0.0) * 255 / vmax, 0, 255).astype("u1"),
            cv2.COLORMAP_VIRIDIS,
        )
        img[grid == 0] = [78, 51, 27]
        img[np.isnan(grid)] = [159, 72, 210]
        img[~domain] = [242, 240, 235]
    else:
        if not 0.000001 <= threshold < 1000:
            raise ValueError("高差阈值无效")
        img = np.empty(a.z.shape + (3,), "u1")
        img[:] = [242, 240, 235]
        img[diff.domain] = [69, 45, 23]
        img[diff.domain & np.isnan(a.z) & np.isnan(diff.aligned)] = [153, 130, 113]
        mid = np.array([209, 224, 219], float)
        value = diff.delta[diff.common]
        strength = np.clip(abs(value) / threshold, 0, 1)
        target = np.where((value > 0)[:, None], np.array([38, 87, 225]), np.array([208, 89, 43]))
        img[diff.common] = (mid + (target - mid) * strength[:, None]).astype("u1")
        img[diff.gained] = [155, 212, 5]
        img[diff.lost] = [155, 60, 238]
    return np.ascontiguousarray(img[::-1])


def save_difference(parent, a, b, diff, limit, notes):
    a.unchanged()
    b.unchanged()
    m = diff.metrics(limit)
    with destination(parent, "高度对照") as (stage, path):
        write_surface(
            stage,
            diff.reference,
            diff.aligned,
            diff.domain,
            title="两次测量的高差",
            simulated=a.synthetic,
            volumes=[a.value, b.value],
            limit=limit,
        )
        save_lossless_image(difference_image(diff, limit), stage / "高差图.png")
        np.savez_compressed(
            stage / "高差.npz",
            x_mm=diff.reference.x,
            y_mm=diff.reference.y,
            height_a=diff.reference.z,
            height_b_aligned=diff.aligned,
            delta_mm=diff.delta,
            common=diff.common,
            gained=diff.gained,
            lost=diff.lost,
            domain=diff.domain,
        )
        write_json(
            stage / "对照.json",
            dict(
                synthetic=a.synthetic,
                transform="B = R(angle) A + offset",
                pose=asdict(diff.pose),
                metrics=m,
                notes=notes,
                sources=[a.digest, b.digest],
            ),
        )
        span = [
            ("高差中位数 / mm", fmt(diff.median, 4, True)),
            ("绝对高差 P95 / mm", fmt(diff.p95, 4)),
            ("新增可见 / mm²", fmt(m["newly_observed_mm2"], 2)),
            ("新增缺测 / mm²", fmt(m["newly_missing_mm2"], 2)),
        ]
        header = ["记录", "名称", "原始主值/cm³", "网格/mm", "缺测/%", "来源"]
        rows = [
            [q, r.title, fmt(r.value, 6), r.pitch, fmt(r.missing, 4), r.origin]
            for q, r in [("A", a), ("B", b)]
        ]
        note = [
            f"A 到 B 先旋转 {diff.pose.angle:.4f}°，再平移 ({diff.pose.dx:.4f}, {diff.pose.dy:.4f}) mm。未缩放或调整高度。",
            f"高差为 B 减 A。共同可比区域 {m['same_support_mm2']:.2f} mm²，绝对高差超过 {limit:g} mm 的投影面积 {m['changed_mm2']:.2f} mm²。",
            "蓝色较低，橙红较高，青绿色为新增可见，粉色为新增缺测。原体积互不覆盖，轮廓附近的差异可能来自采样与配准。",
            *notes,
        ]
        report(
            stage, "两次测量的高度对照", a.origin, span, header, rows, note, picture="高差图.png"
        )
    return path


def save_precision(parent, result, truth=None):
    data = result.record()
    if truth is not None:
        if not data["synthetic"]:
            raise ValueError("实测报告不能套用模拟真值")
        data["synthetic_truth_cm3"] = truth
    with destination(parent, "精度复算") as (stage, path):
        from .alignment import Sheet

        g = result.base.grid
        sheet = Sheet(g.x, g.y, g.values, g.domain, g.pitch)
        write_surface(
            stage,
            sheet,
            result.optical.grid.values,
            result.optical.grid.domain,
            title="曲线端点复核" if result.images else "三维截面复核",
            simulated=data["synthetic"],
            volumes=[
                data["reference"]["volume_cm3"],
                data["optical"]["volume_cm3"] if result.images else result.polar.value_cm3,
            ],
            precision=True,
            single=not result.images,
        )
        write_json(stage / "精度实验.json", data)
        cards = [
            ("E6 / cm³", fmt(data["reference"]["volume_cm3"], 6)),
            (
                (
                    "沿用 E6 / cm³"
                    if result.selected == "E6"
                    else result.selected.split()[0] + " 实验 / cm³"
                ),
                fmt(result.candidate_cm3, 6),
            ),
            ("相对变化", fmt(data["change_pct"], 4, True) + "%"),
            ("调整的光条端点", str(result.shifts)),
        ]
        header = ["复算方式", "高度场/cm³", "分层/cm³", "封闭网格/cm³", "缺测/%", "极差/%"]
        rows = []
        for title, key in [("E6 基准", "reference"), ("P1 端点", "optical")]:
            if not result.images and key == "optical":
                continue
            r = data[key]
            rows.append(
                [
                    title,
                    *[fmt(r[k] / 1000, 6) for k in ("height_mm3", "slices_mm3", "mesh_mm3")],
                    fmt(r["missing_fraction"] * 100, 6),
                    fmt(r["spread_pct"], 5),
                ]
            )
        notes = [
            result.selected + "　" + result.reason,
            result.polar.status + "。径向对照 " + fmt(result.polar.value_cm3, 6) + " cm³",
            f"共同使用 {data['positions']} 个工位，角间隔 {data['step_deg']:g}°。"
            + (
                "仅提供三维截面，不能重新提取光条。"
                if not result.images
                else "根据原始像素复查端点。"
            ),
            "实验结果与正式测量分开保存。相对变化不能代替实际误差。",
            *result.notes,
        ]
        boundary = result.boundary
        if boundary:
            notes.append(
                f"P1 阶段采用 {boundary.previous_method}，体积 {boundary.previous_cm3:.6f} cm³。"
                f"P2 复核结果为“{boundary.status}”。"
            )
            if boundary.value_cm3 is not None:
                notes.append(
                    f"外缘面积双光差 {boundary.channel_delta_pct:.4f}%，"
                    f"轮廓积分变化 {boundary.edge_delta_cm3:+.6f} cm³，"
                    f"外部盘面噪声扣除 {boundary.exterior_noise_cm3:.6f} cm³。"
                    "三维页按已有高度图显示，保留缺测。"
                )
        if data["reference"]["missing_bound_cm3"]:
            bound = data["reference"]["missing_bound_cm3"]
            notes.append(
                f"E6 缺测格可能遗漏至多 {bound:.5f} cm³。此上界只计缺测，不含标定或轮廓偏差。"
            )
        if truth is not None:
            notes.append(
                f"合成真值 {truth:.6f} cm³。E6 绝对相对误差 {100*abs(data['reference']['volume_cm3']/truth-1):.5f}%，实验值 {100*abs(result.candidate_cm3/truth-1):.5f}%。"
            )
        report(
            stage,
            "体积精度复算",
            "模拟" if data["synthetic"] else "采集记录",
            cards,
            header,
            rows,
            notes,
        )
        np.savez_compressed(
            stage / ("端点复核.npz" if result.images else "高度场.npz"),
            x_mm=result.base.grid.x,
            y_mm=result.base.grid.y,
            base_mm=result.base.grid.values,
            **({"optical_mm": result.optical.grid.values} if result.images else {}),
            domain=result.base.grid.domain,
        )
    return path


def save_stripes(parent, rows, rank):
    with destination(parent, "光条诊断") as (stage, path):
        header = [
            "组次",
            "曝光/μs",
            "角度/°",
            "通道",
            "点数",
            "覆盖/px",
            "饱和/%",
            "中位强度",
            "最大断续/px",
            "触边",
            "检查",
        ]
        records = []
        for i, row in enumerate(rows, 1):
            for j, s in enumerate(row.channels):
                channel = "单光" if len(row.channels) == 1 else "AB"[j]
                records.append(
                    [
                        i,
                        row.source.exposure,
                        fmt(row.source.angle, 2),
                        channel,
                        s.points,
                        s.coverage,
                        fmt(s.saturated * 100, 4),
                        fmt(s.strength, 2),
                        s.longest_gap,
                        "是" if s.touches_edge else "否",
                        s.reason,
                    ]
                )
        tips = [
            rank.reason,
            "覆盖按光条主方向统计有点的 2 px 区间。槽壁和阶跃也可能产生断续，不能仅按缺口判断故障。",
            "重复曝光使用覆盖中位数。三档及以上取覆盖最长两档的均值作为参考，两档时取较大值。无自动写入。",
        ]
        metrics = [
            ("图像组", len(rows)),
            ("可比较组", sum(r.reason == "可比较" for r in rows)),
            (
                "候选曝光",
                "待复核" if rank.index is None else f"{rows[rank.index].source.exposure:g} μs",
            ),
            (
                "最大饱和比例",
                fmt(max(s.saturated for r in rows for s in r.channels) * 100, 2) + "%",
            ),
        ]
        tag = "模拟" if all(q.source.synthetic is True for q in rows) else "本地影像"
        report(stage, "光条与曝光诊断", tag, metrics, header, records, tips)
        write_json(
            stage / "光条诊断.json",
            dict(
                recommendation=asdict(rank),
                groups=[
                    dict(
                        exposure_us=r.source.exposure,
                        gain_db=r.source.gain,
                        angle=r.source.angle,
                        synthetic=r.source.synthetic,
                        source=r.source.kind,
                        lines=[asdict(s) for s in r.channels],
                    )
                    for r in rows
                ],
            ),
        )
    return path

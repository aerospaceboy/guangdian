# -*- coding: utf-8 -*-
"""
V3.5 Zero-CNC 3D-Printed Verification & Packaging:
1. Pure-NumPy binary STL loader & watertight closed-volume check for the V3.5 STL set.
2. Exact 3D ray-triangle sightline occlusion check (camera 600 rays, laser A 175 rays, laser B 175 rays).
3. STEP file readback structural integrity check.
4. Complete Zero-CNC BOM & exact mass budget (SolidWorks verified volumes x densities + full auxiliary budget).
5. Key Dimensions CSV.
6. Automated 01-14, 14B, optional 15 and 04B Bambu 256x256mm 3MF print plates covering 100% of V3.5 PLA+ parts (+ backup printed 2020 posts!).
"""
from __future__ import annotations

import csv
import json
import struct
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
import numpy as np

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from layout import C, cfg, circle, items, layout, rotmat, spec


def load_stl_triangles(path: Path) -> np.ndarray:
    data = path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"STL too small: {path}")
    n_tri = struct.unpack_from("<I", data, 80)[0]
    expected = 84 + n_tri * 50
    if len(data) != expected:
        raise ValueError(f"Unexpected binary STL size for {path}: {len(data)} != {expected}")
    dt = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
    arr = np.frombuffer(data, dtype=dt, offset=84, count=n_tri)
    return arr["v"].astype(np.float64)


def signed_volume_mm3(tris: np.ndarray) -> float:
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


def stl_to_indexed(tris: np.ndarray, tol: float = 1e-4):
    pts = tris.reshape(-1, 3)
    keys = np.round(pts / tol).astype(np.int64)
    _, inv, idx = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    verts = pts[inv]
    faces = idx.reshape(-1, 3)
    e01 = np.sort(faces[:, [0, 1]], axis=1)
    e12 = np.sort(faces[:, [1, 2]], axis=1)
    e20 = np.sort(faces[:, [2, 0]], axis=1)
    edges = np.vstack([e01, e12, e20])
    _, counts = np.unique(edges, axis=0, return_counts=True)
    open_edges = int(np.sum(counts % 2 != 0))
    return verts, faces, open_edges


def transform_tris(tris: np.ndarray, pos, rx, ry, rz) -> np.ndarray:
    M = rotmat(rz, 2) @ rotmat(ry, 1) @ rotmat(rx, 0)
    return tris @ M.T + np.asarray(pos, dtype=np.float64)


def ray_hits_mesh(p0: np.ndarray, p1: np.ndarray, tris: np.ndarray, bmin: np.ndarray, bmax: np.ndarray) -> bool:
    rmin = np.minimum(p0, p1)
    rmax = np.maximum(p0, p1)
    if np.any(rmax < bmin - 1e-3) or np.any(rmin > bmax + 1e-3):
        return False
    d = p1 - p0
    e1 = tris[:, 1] - tris[:, 0]
    e2 = tris[:, 2] - tris[:, 0]
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ix = np.abs(det) > 1e-8
    if not np.any(ix):
        return False
    e1, e2, h, det, t0 = e1[ix], e2[ix], h[ix], det[ix], tris[ix, 0]
    s = p0 - t0
    u = np.einsum("ij,ij->i", s, h) / det
    ok = (u >= 0.0) & (u <= 1.0)
    if not np.any(ok):
        return False
    q = np.cross(s[ok], e1[ok])
    v = (q @ d) / det[ok]
    ok2 = (v >= 0.0) & (u[ok] + v <= 1.0)
    if not np.any(ok2):
        return False
    t = np.einsum("ij,ij->i", e2[ok][ok2], q[ok2]) / det[ok][ok2]
    return bool(np.any((t > 1e-4) & (t < 0.9999)))


def run_stl_and_sightline_checks():
    print("=== 1. STL Watertight & SolidWorks Volume Cross-Check ===")
    mesh_cache = {}
    stl_report = {}
    for k in spec:
        p = ROOT / "stl_all" / f"FX35_{k}.STL"
        assert p.exists(), f"Missing STL: {p}"
        tris = load_stl_triangles(p)
        vol_stl = abs(signed_volume_mm3(tris))
        sw_rec = json.loads((ROOT / "evidence" / f"{k}.json").read_text(encoding="utf-8"))
        vol_sw = float(sw_rec["volume_mm3"])
        rel_diff = abs(vol_stl - vol_sw) / max(vol_sw, 1e-6) * 100.0
        _, _, open_edges = stl_to_indexed(tris)
        mesh_cache[k] = tris
        stl_report[k] = {
            "triangles": int(len(tris)),
            "vol_stl_mm3": round(vol_stl, 2),
            "vol_sw_mm3": round(vol_sw, 2),
            "rel_diff_pct": round(rel_diff, 4),
            "open_edges": open_edges,
            "watertight": open_edges == 0 and vol_stl > 0,
        }
    n_wt = sum(1 for v in stl_report.values() if v["watertight"])
    max_diff = max(v["rel_diff_pct"] for v in stl_report.values())
    print(f"  Verified {len(stl_report)} STLs: watertight={n_wt}/{len(stl_report)}, max SW-vs-STL volume diff={max_diff:.3f}%")

    print("\n=== 2. STEP File Readback Integrity Check ===")
    step_report = {}
    for folder in (ROOT / "06_STEP交换模型", ROOT / "15_极限孔槽与自由曲面实物测试件"):
        for sp in sorted(folder.glob("*.STEP")):
            txt = sp.read_text(encoding="latin-1", errors="ignore")
            ok = ("ISO-10303-21;" in txt) and ("END-ISO-10303-21;" in txt) and ("MANIFOLD_SOLID_BREP" in txt)
            step_report[sp.name] = {"bytes": sp.stat().st_size, "valid": ok, "solids": txt.count("MANIFOLD_SOLID_BREP")}
            assert ok, f"Invalid STEP: {sp}"
    print(f"  Verified {len(step_report)} STEP files: 100% valid ISO-10303-21 with MANIFOLD_SOLID_BREP")

    print("\n=== 3. Real 3D Optical Sightline Occlusion Check (Camera 600 + Lasers 175x2) ===")
    obstacles = []
    for it in items:
        k, g = it["k"], it["g"]
        if g not in ("frame", "optic", "bolt", "cover", "electric"):
            continue
        if k in ("O01_Camera", "O02_Lens4mm", "O03_USB", "O04_Laser", "O05_Wire"):
            continue
        tris_w = transform_tris(mesh_cache[k], it["pos"], it["rx"], it["ry"], it["rz"])
        bmin = tris_w.reshape(-1, 3).min(axis=0)
        bmax = tris_w.reshape(-1, 3).max(axis=0)
        obstacles.append((k, tris_w, bmin, bmax))

    sight_report = {}
    for name, (v, az, ph, sgn) in layout.items():
        O_center = np.array(v, dtype=float)
        u_dir = rotmat(az, 2) @ rotmat(-ph, 0) @ np.array([0.0, 1.0, 0.0])
        if name == "camera":
            O_pupil = O_center + u_dir * 45.0
            pts = [np.array([pt[0], pt[1], z], dtype=float) for pt in circle(84.853, 120) for z in (0.0, 30.0, 60.0, 90.0, 120.0)]
            front_plane_dist = 26.5
        else:
            O_pupil = O_center + u_dir * 20.0
            e_rad = O_center[:2] / np.linalg.norm(O_center[:2])
            pts = [np.array([e_rad[0] * rr, e_rad[1] * rr, z], dtype=float) for rr in np.linspace(-84.853, 84.853, 35) for z in (0.0, 30.0, 60.0, 90.0, 120.0)]
            front_plane_dist = 0.5
        hits = Counter()
        for Q in pts:
            vec = Q - O_pupil
            denom = float(np.dot(vec, u_dir))
            if denom <= 1e-6:
                continue
            p_start = O_pupil + vec * (front_plane_dist / denom)
            for k, tw, bmin, bmax in obstacles:
                if ray_hits_mesh(p_start, Q, tw, bmin, bmax):
                    hits[k] += 1
        sight_report[name] = {"samples": len(pts), "hits": dict(hits)}
        print(f"  Sightline [{name:6s}]: samples={len(pts):3d} -> hits={dict(hits)}")

    return stl_report, step_report, sight_report, mesh_cache


def build_bom_and_dimensions():
    print("\n=== 4. Instance BOM, Mass Budget & Key Dimensions Tables ===")
    # PLA+ printed at 35% gyroid infill + 4 walls ~ 0.80 g/cm3 (structural tiles/cartridge conservative!)
    density = {
        "Al": 2.70, "BlackAl": 2.70, "Shade": 2.70, "Door": 2.70,
        "Steel": 7.85, "Brass": 8.40, "PLA": 0.80, "Magnet": 7.40,
        "Belt": 1.25, "Seal": 1.15, "Ins": 1.15,
    }
    fixed_unit_mass = {
        "T01_Bearing": 22.0,
        "T09_Hall": 4.0,
        "T11_Emm42": 364.0,
        "T12_Axis": 0.0,
        "T18_Driver": 90.0,
        "O01_Camera": 100.0,
        "O02_Lens4mm": 95.0,
        "O03_USB": 15.0,
        "O04_Laser": 22.0,
        "O05_Wire": 8.0,
        "E03_STM32": 85.0,
        "G07_Interlock": 48.0,
        "G10_Knob": 6.0,
    }
    counts = Counter(it["k"] for it in items if it["g"] != "envelope")
    bom_rows = []
    cad_mass_g = 0.0
    pla_mass_g = 0.0
    al_mass_g = 0.0

    for k, qty in counts.items():
        v = spec[k]
        rec = json.loads((ROOT / "evidence" / f"{k}.json").read_text(encoding="utf-8"))
        vol_cm3 = rec["volume_mm3"] / 1000.0
        size_str = "×".join(f"{s:.2f}" for s in rec["size_xyz_mm"])
        if k in fixed_unit_mass:
            tot_g = fixed_unit_mass[k] * qty
            basis = "市售标准采购件"
        else:
            rho = density.get(v["mat"], 1.20)
            tot_g = vol_cm3 * rho * qty
            basis = f"SW净体积×{rho:.2f}g/cm³"
        if k == "T18_Driver":
            basis = "尾板及插头预算"
        if k == "T12_Axis":
            basis = "含于机身重量"
        cad_mass_g += tot_g
        if v["mat"] == "PLA":
            pla_mass_g += tot_g
        elif v["mat"] in ("Al", "BlackAl", "Shade", "Door"):
            al_mass_g += tot_g
        title = {
            "T04_Table": "Ø190×5 台面（含0.6 mm定位凸台及M8沉孔）",
            "S10_Tnut": "M5 薄型槽母，名义 2×8.2×10（核槽型）",
            "S16_Nut": "M4 六角螺母 AF7×3.2",
            "S21_ShellInsert": "外罩和联锁座 M3 嵌件 L6 / Ø4.2 包络",
            "S17_Cap": "隔板走线罩 M3×8 头径≤5.5",
            "S18_SeatInsert": "托盘及双走线罩 M3 嵌件 L6",
            "S23_Floor": "底板连接块及底罩 M3×12",
        }.get(k, v["title"])
        bom_rows.append([k, title, qty, "件", v["mat"], size_str, round(tot_g, 1), basis])

    # Fasteners B01..B05 and shell attachments are explicit instance counts above.
    bom_rows.append(["T19_spare","T19 上内圈隔套备用",1,"件","PLA","15×15×2",0,"不装机"])
    aux_items = [
        ("B06","底板接缝压实黑铝箔胶带、挡光密封套、底脚垫固定胶",1,"批","密封辅件","-",28,"预算预留"),
        ("B07", "外罩内沿遮光压条、护角胶和门边加固辅材", 1, "批", "外罩五金", "-", 100.0, "预算预留"),
        ("B08", "门缝遮光压条、密封条与过线胶圈", 1, "批", "遮光密封", "-", 80.0, "预算预留"),
        ("B09", "硬接线门联锁回路、急停开关、手动复位与激光断电继电器", 1, "套", "安全电控", "-", 160.0, "预算预留"),
        ("B10", "双路5V激光常关MOS互斥驱动与熔断保护板", 1, "套", "激光电控", "-", 45.0, "预算预留"),
        ("B11", "机内线束、USB3弯头数据线、控制线、扎带及应力释放", 1, "批", "线束", "-", 165.0, "预算预留"),
        ("B12", "同步轮配套锁轴件、轴向调隙垫（T17另计）", 1, "批", "传动辅件", "-", 40.0, "预算预留"),
        ("B13", "外置通用电源适配器(规则不计入整机重量)", 1, "套", "外置电源", "-", 0.0, "规则除外"),
        ("B14", "外置Windows笔记本电脑与离线软件(规则不计入)", 1, "台", "外置上位机", "-", 0.0, "规则除外"),
        ("B15", "2020角码、端盖及螺纹胶辅材", 1, "批", "框架辅件", "-", 55.0, "预算预留"),
    ]
    aux_mass_g = sum(r[6] for r in aux_items)
    bom_rows.extend(aux_items)
    total_mass_kg = (cad_mass_g + aux_mass_g) / 1000.0

    bom_path = ROOT / "09_完整BOM采购清单" / "V35_BOM.csv"
    with bom_path.with_suffix(".pending").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["编号", "零件/采购项", "数量", "单位", "材质/类别", "SW模型外廓(mm)", "合计质量(g)", "质量口径","已打印复用数","需打印数","处置和尺寸提示"])
        retained={"P03_Fork2020_R":2,"P03_Fork2020_L":1,"P01_CamCage":1,"P02_LaserCollar":2,
                  "P02_LaserJaw":2,"T14_Tension":1,"T07_Retainer":1,"A03_Standoff":4,"A07_Splice":8}
        notes = {
            "T01_Bearing": "沿用 S6001-2Z 12×28×8，确认内圈接触带",
            "T02_Spindle": "沿用双端 M8 光轴，量有效牙深",
            "T05_Pulley": "沿用 Ø75×15 / 孔12；核对锁紧孔和挡边",
            "T13_Pin": "沿用 Ø20×15；实测轴孔与锁轴件",
            "T16_Belt": "沿用 384-3M-9；按厂家要求安装张紧",
            "T17_Collar": "沿用 SCCAW；核顶丝方向、实际中心高",
            "T11_Emm42": "42ZDT48A 机身48、轴伸22.5±0.5；尾板20为假设",
            "T12_Axis": "电机自带，不单独买",
            "T18_Driver": "与电机配套，勿重复采购。按90 g预算，量尾盖至前端面总长、后/右插头和线弯",
            "B01_Seat": "M5×35 低头，贯穿底板、T21、T06 共26。M5×25 不够长",
            "S12_Motor": "M3×10 头高≤1.4，直径≤5.5，配S19单片。实量后试滑",
            "S20_SlideShim": "外径≤8.5，试推相机并检查槽底余量",
            "T06_Seat": "与13厚T21成套，取消座内嵌件",
            "T21_Cap": "Ø6.4横孔沿X。先调好止动环，再装底板",
            "A02_Deck_RL": "轴端盲槽打印朝上，装机朝下",
            "A06_Brace_L": "16宽开口引出左激光尾线，先量实物弯曲半径",
            "G07_Interlock": "背装孔距待核，按实物定位",
            "G08_Key": "配套触发舌，待核行程和孔距",
            "E03_STM32": "板厚 / 孔距按实板复核",
            "A05_2020": "沿用466型材，端面有效攻牙深度核对",
            "S10_Tnut": "按槽宽及厚度核实，预装后再封顶",
            "S16_Nut": "M4 AF7×3.2，装机总数含法兰5颗",
        }
        for row in bom_rows:
            k=row[0]
            n=retained.get(k,0)
            todo=row[2]-n if row[4]=="PLA" else 0
            default="仅补缺数，参照已有22件补打清单" if todo else "复用" if n else "核库存及实物规格"
            w.writerow(list(row)+[n,todo,notes.get(k,default)])

    bom_path.with_suffix(".pending").replace(bom_path)
    print(f"  CAD modeled mass: {cad_mass_g/1000:.3f} kg (Stock Al/Sheet={al_mass_g/1000:.3f} kg, 3D-Print PLA+={pla_mass_g/1000:.3f} kg)")
    print(f"  Auxiliary budget: {aux_mass_g/1000:.3f} kg")
    print(f"  TOTAL V3.5 MASS : {total_mass_kg:.3f} kg (vs V3.2 6.687 kg -> saved {6.687 - total_mass_kg:.3f} kg; vs V2.2 8.743 kg -> saved {8.7425 - total_mass_kg:.3f} kg!)")

    def bbox(asm):
        dims = json.loads((ROOT/"evidence"/(asm+"_reopen.json")).read_text("utf8"))["bbox_mm"]
        assert max(dims)<=500 and total_mass_kg<=10
        return "×".join(f"{v:.1f}" for v in dims)

    dim_rows = [
        [
            "版本",
            "设计代号",
            "V3.5_X42S_42ZDT48A",
            "-",
            "光学布局不变，沿用三根466型材及22件已打印件",
        ],
        [
            "规则依据",
            "竞赛参考细则",
            "2026-11-17区赛细则",
            "-",
            "120×120×120mm最大外接，500mm/10kg/10min",
        ],
        ["整机尺寸", "封闭外形(长×宽×高)", bbox("full"), "mm", "SW 重开，含侧盖及顶盖螺钉和增高块"],
        [
            "整机尺寸",
            "内构外形(不含外罩)",
            bbox("internal"),
            "mm",
            "SolidWorks FX35_internal重开BBOX实测",
        ],
        [
            "整机重量",
            f"整机总预算(含{aux_mass_g:g}g辅件)",
            f"{total_mass_kg:.3f}",
            "kg",
            f"距10kg红线余量{10.0-total_mass_kg:.3f}kg，较V3.2再轻{6.687-total_mass_kg:.2f}kg",
        ],
        [
            "加工模式",
            "定制CNC金属件数量",
            "0",
            "件",
            "底板/隔板/顶板/载物盘/轴承座/电机桥板/隔柱/护角全PLA+打印",
        ],
        [
            "市售标准金属",
            "免CNC低成本标准件",
            "3×2020型材+6001轴承+Ø12光轴+3M轮+0.5铝片",
            "-",
            "按到货图核对实际牙深及轮毂锁紧结构",
        ],
        ["坐标系", "全局原点", "转盘上表面中心(0,0,0)", "mm", "+Y朝前门，+Z向上"],
        [
            "相机",
            "机身中心 / 俯角 / 姿态",
            "(0,-200,315) / 51.892° / 横装",
            "mm/°",
            "海康MV-CS016-10UC + 现有4mm镜头，焦距标定估计4.196mm",
        ],
        [
            "双激光",
            "100%镜像正交C+",
            "(±82.0244,-82.0244,326) / 66.438°",
            "mm/°",
            "R=116/116，圆孔99.05%/方槽96.19%/侧壁100%(+3.04°)",
        ],
        [
            "底板/隔板",
            "错缝搭接4块2×2 PLA+",
            "338×378×6.0 / 3.0",
            "mm",
            "前后X拼缝错开130mm无弱十字缝，中间一片移至底面",
        ],
        [
            "顶三角拉板",
            "两半对拼6mm PLA+",
            "A06_Brace_L/R + 2压片",
            "mm",
            "单片≤150×199mm，平台256×256",
        ],
        [
            "载物台/轴承座",
            "全PLA+打印加强设计",
            "Ø190×5盘 / Ø44筒含Ø74法兰总高62 + 高13底环",
            "mm",
            "保留46mm轴承跨距与Ø12标准钢光轴",
        ],
        ["内圈", "上 / 下隔套", "Ø15×12.3×2 / 8.8", "mm", "下套止动环端预留0.10，按窜动调节"],
        ["外圈", "T21压盖", "Ø74×23.6×13", "mm", "T21 承力底环直接支承旧 T07，与 T06 共用四颗 M5×35"],
        [
            "安装",
            "名义中心距 / 无带机械行程",
            f"{C:.5f} / ±4",
            "mm",
            "装带后按厂家张力停在行程内，勿强拉至极限",
        ],
        [
            "电机",
            "42ZDT48A / X42S",
            "42×42×48，31±0.1孔距",
            "mm",
            "1.8°，2 A，保持力矩0.55 N·m，机身364 g；驱动板外形需实测",
        ],
        [
            "电机",
            "D轴与盲槽",
            "Ø5×22.5±0.5 / 10×18×深1.5",
            "mm",
            "机面起算，扁位18±0.1；槽中心(0,-123.08421)，槽口向下",
        ],
        [
            "电机",
            "尾部总长 / 安装面至后中央螺头",
            "68 / 69.7",
            "mm",
            "从机身安装面算。尾板厚20是假设，须量带接头实物并留余量",
        ],
        ["电机", "S12 头径×高 / S19 垫高", "≤5.5×1.4 / 0.6", "mm", "下偏1时余0.5，M3×10旋入3.4"],
        ["法兰", "先锁再落隔板", "Ø57 / Ø60", "mm", "前者为保守量规，沿+X抽出薄扳手再落板"],
        [
            "右激光",
            "A06 右侧内引",
            "(89.74,-106.91)",
            "mm",
            "向后略偏左再下引。Ø6软线、R8时离顶盖约0.53，不可镜像照搬左线",
        ],
        [
            "左激光",
            "A06 左半开口槽",
            "16 / 根部(-88.5,-88.5)",
            "mm",
            "向(-X,-Y)敞开；线径和弯曲半径以实物为准",
        ],
        ["外罩", "消光铝片", "0.5mm 消光铝 + 16段PLA护角", "mm", "遮光与联锁待实测"],
    ]
    with (ROOT / "10_关键尺寸参数表" / "V35_dimensions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["分组", "项目", "V3.5标称值", "单位", "依据/验收状态"])
        w.writerows(dim_rows)

    return {
        "cad_mass_kg": round(cad_mass_g / 1000.0, 3),
        "aux_mass_kg": round(aux_mass_g / 1000.0, 3),
        "total_mass_kg": round(total_mass_kg, 3),
        "al_mass_kg": round(al_mass_g / 1000.0, 3),
        "pla_mass_kg": round(pla_mass_g / 1000.0, 3),
    }


def build_3mf_plates(mesh_cache: dict[str, np.ndarray]):
    print("\n=== 5. Generating Verified 01-14, 14B, optional 15 and 04B Bambu 256x256mm 3MF Print Plates (100% of V3.5 PLA Parts) ===")
    out_dir = ROOT / "08_打印排版3MF"
    out_dir.mkdir(exist_ok=True)

    def oriented_tris(k: str) -> np.ndarray:
        tris = mesh_cache[k].copy()
        if k == "P02_LaserCollar":
            tris = tris @ rotmat(90.0, 0).T
        elif k in ("P02_LaserJaw", "T04_Table"):
            # Flip T04_Table upside down so flat top face prints on textured PEI plate (review counterbore support)
            tris = tris @ rotmat(180.0, 0).T
        elif k == "T03_Hub":
            # Flip so wide Ø54 flange sits flat on bed; review clamp slot support
            tris = tris @ rotmat(180.0, 0).T
        elif k == "P11_Clip":
            # Broad back on the bed, open jaws up. Do not bridge between the feet.
            tris = tris @ rotmat(-90.0, 1).T
        elif k == "A02_Deck_RL":
            # Print shaft recess open upward. In service the pocket faces the motor.
            tris = tris @ rotmat(180.0, 0).T
        elif k in ("G05_Return", "A05_2020_PrintHalf"):
            # Lay long bars flat along X on build plate!
            tris = tris @ rotmat(90.0, 1).T
        bmin = tris.reshape(-1, 3).min(axis=0)
        bmax = tris.reshape(-1, 3).max(axis=0)
        cx, cy = 0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1])
        tris[:, :, 0] -= cx
        tris[:, :, 1] -= cy
        tris[:, :, 2] -= bmin[2]
        return tris

    # Total A07_Splice needed = 11 (base) + 10 (deck) + 2 (brace) = 23 pieces!
    # 8 reused, 8 + 4 + 3 via base and deck trays.
    plate_defs = {
        "01_V35_Optics_Mounts": [
            ("P03_Fork2020_R", 48, 52),
            ("P03_Fork2020_R", 128, 52),
            ("P03_Fork2020_L", 208, 52),
            ("P01_CamCage", 48, 145),
            ("P02_LaserCollar", 128, 145),
            ("P02_LaserCollar", 198, 145),
            ("P02_LaserJaw", 128, 210),
            ("P02_LaserJaw", 198, 210),
        ],
        "02_V35_Turntable_MatteBlack": [
            ("T04_Table", 128, 128),
        ],
        "03_V35_AntiPinch_Ring": [
            ("A04_Lip", 128, 128),
        ],
        "04_V35_Drive_Core_Pillars": [
            ("T06_Seat", 48, 52),
            ("T14_Tension", 132, 48),
            ("T03_Hub", 206, 37),
            ("T07_Retainer", 206, 85),
            ("T19_Shim", 152, 102),
            ("T19_Shim", 152, 128),
            ("T20_Sleeve", 128, 97),
            ("T21_Cap", 210, 142),
            ("T15_Pillar", 28, 122),
            ("T15_Pillar", 54, 122),
            ("T15_Pillar", 80, 122),
            ("T15_Pillar", 106, 122),
            ("A03_Standoff", 28, 154),
            ("A03_Standoff", 54, 154),
            ("A03_Standoff", 80, 154),
            ("A03_Standoff", 106, 154),
            ("A07_Splice", 34, 192),
            ("A07_Splice", 76, 192),
            ("A07_Splice", 118, 192),
            ("A07_Splice", 160, 192),
            ("A07_Splice", 34, 222),
            ("A07_Splice", 76, 222),
            ("A07_Splice", 118, 222),
            ("A07_Splice", 160, 222),
        ],
        "04B_V35_15mmAF_Patch": [
            ("T06_Seat", 60, 80),
            ("T03_Hub", 144, 144),
            ("T15_Pillar", 130, 56),
            ("T15_Pillar", 160, 56),
            ("T15_Pillar", 130, 90),
            ("T15_Pillar", 160, 90),
            ("T19_Shim", 195, 56),
            ("T19_Shim", 195, 90),
            ("T20_Sleeve", 195, 135),
            ("T21_Cap", 60, 180),
        ],
        "05_V35_Base_FR_Big": [
            ("A01_Base_FR", 128, 128),
        ],
        "06_V35_Base_RL_Big": [
            ("A01_Base_RL", 128, 96),
            ("A07_Splice", 34, 200),
            ("A07_Splice", 76, 200),
            ("A07_Splice", 118, 200),
            ("A07_Splice", 160, 200),
            ("A07_Splice", 34, 230),
            ("A07_Splice", 76, 230),
            ("A07_Splice", 118, 230),
            ("A07_Splice", 160, 230),
        ],
        "07_V35_Base_FL_RR_Pair": [
            ("A01_Base_FL", 68, 128),
            ("A01_Base_RR", 184, 108),
            ("A07_Splice", 164, 212),
            ("A07_Splice", 206, 212),
            ("A07_Splice", 164, 236),
            ("A07_Splice", 206, 236),
        ],
        "08_V35_Deck_FR_Big": [
            ("A02_Deck_FR", 128, 128),
        ],
        "09_V35_Deck_RL_Big": [
            ("A02_Deck_RL", 128, 96),
            ("A07_Splice", 34, 200),
            ("A07_Splice", 76, 200),
            ("A07_Splice", 118, 200),
        ],
        "10_V35_Deck_FL_RR_Pair": [
            ("A02_Deck_FL", 68, 128),
            ("A02_Deck_RR", 184, 128),
        ],
        "11_V35_Top_Brace_Left_Channels": [
            ("A06_Brace_L", 90, 90),
            ("G05_Return", 128, 186),
            ("G05_Return", 128, 208),
            ("G05_Return", 128, 230),
        ],
        "12_V35_Top_Brace_Right_Channels": [
            ("A06_Brace_R", 92, 110),
            ("G05_Return", 128, 224),
            ("G05_Return", 128, 242),
        ],
        "13_V35_Enclosure_Channels_11pcs": [("G05_Return", 128, 18 + 20 * i) for i in range(11)],
        "14_V35_Wiring_Safety_Specimens": [
            ("P10_Control", 72, 60),
            ("E05_Baffle", 174, 44),
            ("E06_Hood", 174, 98),
            ("P11_Clip", 26, 130),
            ("P11_Clip", 60, 130),
            ("P11_Clip", 94, 130),
            ("X02_HoleSlotGauge", 68, 200),
            ("X03_FreeformTest", 176, 198),
        ],
        "14B_V35_Shell_Hall": [
            ("G09_Support", 68, 54),
            ("T10_HallClip", 158, 54),
            *[("P12_Corner", x, y) for x in (28, 60, 92, 124, 156, 188, 220) for y in (100, 145)],
            *[("A08_Riser", x, 195) for x in (55, 98, 141, 184)],
            ("P12_Corner", 228, 45),
            ("P12_Corner", 228, 195),
        ],
        "15_V35_Optional_Printed_2020_HalfPosts": [
            ("A05_2020_PrintHalf", 128, 30 + 36 * i) for i in range(6)
        ],
    }

    # Production alternative: avoid printing the two large metrology test objects unnecessarily.
    plate_defs["14A_V35_Wiring_Only"] = [
        item for item in plate_defs["14_V35_Wiring_Safety_Specimens"] if not item[0].startswith("X")
    ]
    plate_defs=dict(sorted(plate_defs.items(),key=lambda row: (int(row[0][:2]),row[0][2]!="_",row[0])))
    # Verify every non-extra PLA part count matches assembly exactly!
    asm_pla = Counter(it["k"] for it in items if spec[it["k"]]["mat"] == "PLA")
    plated = Counter(k for pname, pl in plate_defs.items() if not pname.startswith(("15_", "04B_", "14A_")) for k, _, _ in pl if k not in ("X02_HoleSlotGauge", "X03_FreeformTest"))
    plated["T19_Shim"] -= 1  # spare, only one installed
    assert plated == asm_pla, (plated-asm_pla,asm_pla-plated)
    for k, need in asm_pla.items():
        assert plated[k] == need, f"3MF count mismatch for {k}: plated={plated[k]} vs needed={need}"
    print(f"  3MF Part-Count Audit PASSED: all {sum(asm_pla.values())} PLA assembly instances accounted for across 14 + 14B plates!")

    layout_rows = []
    for pname, placements in plate_defs.items():
        obj_xml = []
        build_xml = []
        source_id = {}
        bboxes = []
        for idx, (k, px, py) in enumerate(placements, 1):
            tris = oriented_tris(k)
            ext = tris.reshape(-1, 3).max(axis=0) - tris.reshape(-1, 3).min(axis=0)
            w, d, h = float(ext[0]), float(ext[1]), float(ext[2])
            x0, x1, y0, y1 = px - w / 2, px + w / 2, py - d / 2, py + d / 2
            assert x0 >= 5.0 and y0 >= 5.0 and x1 <= 251.0 and y1 <= 251.0, f"{pname}/{k} out of 256mm plate: {[round(x0,1),round(x1,1),round(y0,1),round(y1,1)]}"
            assert h <= 245.0, f"{pname}/{k} exceeds Z height: {h}"
            for ox0, ox1, oy0, oy1, ok in bboxes:
                gap_x = max(x0 - ox1, ox0 - x1)
                gap_y = max(y0 - oy1, oy0 - y1)
                assert max(gap_x, gap_y) >= 3.5, f"Overlap on {pname}: {k} vs {ok} (gaps {gap_x:.1f}, {gap_y:.1f})"
            bboxes.append((x0, x1, y0, y1, k))

            if k not in source_id:
                source_id[k] = idx
                verts, faces, _ = stl_to_indexed(tris)
                vs = "".join(f'<vertex x="{a:.4f}" y="{b:.4f}" z="{c:.4f}"/>' for a, b, c in verts)
                fs = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
                obj_xml.append(f'<object id="{idx}" type="model" name="FX35_{k}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>')
            build_xml.append(f'<item objectid="{source_id[k]}" transform="1 0 0 0 1 0 0 0 1 {px:.2f} {py:.2f} 0"/>')
            layout_rows.append([pname, idx, k, spec[k]["title"], px, py, round(w, 2), round(d, 2), round(h, 2)])

        model_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
            f'<resources>{"".join(obj_xml)}</resources><build>{"".join(build_xml)}</build></model>'
        )
        fn = out_dir / f"{pname}.3mf"
        if pname.startswith("01_") and fn.exists():
            continue  # frozen physical interfaces and immutable plate
        if fn.exists():
            with zipfile.ZipFile(fn) as previous:
                if previous.read("3D/3dmodel.model") == model_xml.encode():
                    continue
        with zipfile.ZipFile(fn, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2015/02/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
            zf.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
            zf.writestr("3D/3dmodel.model", model_xml)
        with zipfile.ZipFile(fn) as zf:
            root_el = ET.fromstring(zf.read("3D/3dmodel.model"))
            assert len(root_el.findall(".//{*}item")) == len(placements)
        print(f"  Generated & verified {fn.name}: {len(placements)} items, {fn.stat().st_size/1024:.1f} KB")

    with (out_dir / "V35_3MF_排版清单.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["打印盘", "序号", "图号", "名称", "中心X(mm)", "中心Y(mm)", "长(mm)", "宽(mm)", "高(mm)"])
        w.writerows(layout_rows)
    patch_rows=[r for r in layout_rows if not r[0].startswith(("01_","04_","14_","15_"))]
    retained = Counter(k for k,_,_ in plate_defs["01_V35_Optics_Mounts"])
    retained.update(T14_Tension=1,T07_Retainer=1,A03_Standoff=4,A07_Splice=8)
    assert sum(retained.values())==22 and len(patch_rows)==81
    assert Counter(row[2] for row in patch_rows)+retained == asm_pla+Counter(T19_Shim=1)
    with (out_dir / "V35_已有22件_补打清单.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["打印盘","序号","图号","名称","中心X(mm)","中心Y(mm)","长(mm)","宽(mm)","高(mm)","装机说明"])
        for row in patch_rows:
            w.writerow(row+["备用" if row[2]=="T19_Shim" and row[1]==7 else "装机"])
    return layout_rows


def main():
    stl_rep, step_rep, sight_rep, mesh_cache = run_stl_and_sightline_checks()
    mass_rep = build_bom_and_dimensions()
    plates_rep = build_3mf_plates(mesh_cache)

    full_sw = json.loads((ROOT / "evidence" / "full.json").read_text(encoding="utf-8"))
    check_sw = json.loads((ROOT / "evidence" / "check_R.json").read_text(encoding="utf-8"))
    full_reopen = json.loads((ROOT / "evidence" / "full_reopen.json").read_text(encoding="utf-8"))
    check_reopen = json.loads((ROOT / "evidence" / "check_R_reopen.json").read_text(encoding="utf-8"))

    from audit_print import audit
    audit()
    assert len(step_rep)==len(spec)+4
    assert len(stl_rep)==len(spec)
    assert all(r["watertight"] for r in stl_rep.values())
    assert not any(r["hits"] for r in sight_rep.values())
    for name in ("ROTOR_R", "internal", "full", "check_R"):
        rec = json.loads((ROOT/"evidence"/(name+".json")).read_text("utf-8"))
        assert not rec["interference"] and not rec["issues"], rec
        if name != "ROTOR_R":
            reopen = json.loads((ROOT/"evidence"/(name+"_reopen.json")).read_text("utf-8"))
            assert not reopen["errors"] and all(p["solve"] and not p.get("interference") for p in reopen["poses"])
    final_val = {
        "version": "V3.5_X42S_42ZDT48A",
        "solidworks_parts_verified": len(spec),
        "pla_unique_parts": sum(1 for v in spec.values() if v["mat"] == "PLA"),
        "cnc_custom_metal_parts": 0,
        "solidworks_full_interference_count": len(full_sw["interference"]),
        "solidworks_check_R_interference_count": len(check_sw["interference"]),
        "solidworks_full_bbox_mm": full_reopen.get("bbox_mm"),
        "solidworks_motion_poses_verified": len(check_reopen["poses"]),
        "solidworks_motion_max_angle_err_deg": round(
            max(
                abs(((p["readback_deg"] - p["command_deg"] + 180) % 360) - 180)
                for p in check_reopen["poses"]
            ),
            6,
        ),
        "stl_count": len(stl_rep),
        "stl_watertight_count": sum(1 for v in stl_rep.values() if v["watertight"]),
        "step_count": len(step_rep),
        "step_valid_count": sum(1 for v in step_rep.values() if v["valid"]),
        "sightlines": sight_rep,
        "mass_budget": mass_rep,
        "catalog_instances_including_alternatives": len(plates_rep),
        "print_kit_3mf_items": sum(
            1 for r in plates_rep if not r[0].startswith(("01_", "04_", "14_", "15_"))
        ),
        "installed_pla": sum(1 for a in items if spec[a["k"]]["mat"] == "PLA"),
        "reused_instances": 22,
    }
    (ROOT / "evidence" / "final_validation_v3.json").write_text(json.dumps(final_val, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== V3.5 FINAL VERIFICATION PASSED ===")
    print(json.dumps(final_val, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

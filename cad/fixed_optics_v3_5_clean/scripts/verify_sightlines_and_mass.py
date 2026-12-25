# -*- coding: utf-8 -*-
"""
V3.5 Zero-CNC 3D-Printed Verification & Packaging:
1. Pure-NumPy binary STL loader & watertight closed-volume check for all 80 V3.5 STLs.
2. Exact 3D ray-triangle sightline occlusion check (camera 600 rays, laser A 175 rays, laser B 175 rays).
3. STEP file readback structural integrity check.
4. Complete Zero-CNC BOM & exact mass budget (SolidWorks verified volumes x densities + full auxiliary budget).
5. Key Dimensions CSV.
6. Automated 14+1 and 04B Bambu 256x256mm 3MF print plates covering 100% of V3.5 PLA+ parts (+ backup printed 2020 posts!).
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
    print("\n=== 4. Exact Zero-CNC BOM, Mass Budget & Key Dimensions Tables ===")
    # PLA+ printed at 35% gyroid infill + 4 walls ~ 0.80 g/cm3 (structural tiles/cartridge conservative!)
    density = {
        "Al": 2.70, "BlackAl": 2.70, "Shade": 2.70, "Door": 2.70,
        "Steel": 7.85, "Brass": 8.40, "PLA": 0.80, "Magnet": 7.40,
        "Belt": 1.25, "Seal": 1.15, "Ins": 1.15,
    }
    fixed_unit_mass = {
        "T01_Bearing": 22.0,
        "T09_Hall": 4.0,
        "T11_Emm42": 390.0,
        "T12_Axis": 0.0,
        "T18_Driver": 90.0,
        "O01_Camera": 100.0,
        "O02_Lens4mm": 95.0,
        "O03_USB": 15.0,
        "O04_Laser": 22.0,
        "O05_Wire": 8.0,
        "E03_STM32": 85.0,
        "G07_Interlock": 48.0,
        "G10_Latch": 18.0,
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
        cad_mass_g += tot_g
        if v["mat"] == "PLA":
            pla_mass_g += tot_g
        elif v["mat"] in ("Al", "BlackAl", "Shade", "Door"):
            al_mass_g += tot_g
        title = v["title"] if k != "T04_Table" else "Ø190×5 台面（含0.6 mm定位凸台及M8沉孔）"
        bom_rows.append([k, title, qty, "件", v["mat"], size_str, round(tot_g, 1), basis])

    # In the simplified assembly T02 already includes one upper shim envelope.
    # One spare is printed but not carried on the machine.
    bom_rows.append(["T19_Shim",spec["T19_Shim"]["title"],2,"件","PLA","18.00×18.00×2.00",0.0,
                     "一用一备，装机质量已保守计入T02的钢质台阶包络"])
    aux_items = [
        ("B01", "M5×20 轴承座紧固螺钉、大垫圈与防松螺母", 4, "套", "标准紧固件", "-", 36.0, "预算预留"),
        ("B02", "M4×95 电机桥板贯穿钢拉杆与防松螺母", 4, "套", "标准紧固件", "-", 48.0, "预算预留"),
        ("B03", "M4×115 隔板支柱贯穿钢拉杆与防松螺母", 4, "套", "标准紧固件", "-", 54.0, "预算预留"),
        ("B04", "M4×14/M4×12 拼块压片紧固螺钉与螺母(23压片×2)", 46, "套", "标准紧固件", "-", 92.0, "预算预留"),
        ("B05", "M3 小头紧固件与螺母(防夹环/霍尔/STM32)", 10, "套", "标准紧固件", "-", 25.0, "预算预留"),
        ("B06", "M4 控制板托盘固定螺钉螺母", 4, "套", "标准紧固件", "-", 18.0, "预算预留"),
        ("B07", "遮光罩铆钉、角码与压扣五金", 1, "批", "外罩五金", "-", 100.0, "预算预留"),
        ("B08", "门缝遮光压条、密封条与过线胶圈", 1, "批", "遮光密封", "-", 80.0, "预算预留"),
        ("B09", "硬接线门联锁回路、急停开关、手动复位与激光断电继电器", 1, "套", "安全电控", "-", 160.0, "预算预留"),
        ("B10", "双路5V激光常关MOS互斥驱动与熔断保护板", 1, "套", "激光电控", "-", 45.0, "预算预留"),
        ("B11", "机内线束、USB3弯头数据线、控制线、扎带及应力释放", 1, "批", "线束", "-", 165.0, "预算预留"),
        ("B12", "同步轮顶丝/主轴止动环与垫片辅件", 1, "批", "传动辅件", "-", 40.0, "预算预留"),
        ("B13", "外置通用电源适配器(规则不计入整机重量)", 1, "套", "外置电源", "-", 0.0, "规则除外"),
        ("B14", "外置Windows笔记本电脑与离线软件(规则不计入)", 1, "台", "外置上位机", "-", 0.0, "规则除外"),
        ("B15", "2020角码、端盖及螺纹胶辅材", 1, "批", "框架辅件", "-", 55.0, "预算预留"),
    ]
    aux_mass_g = sum(r[6] for r in aux_items)
    bom_rows.extend(aux_items)
    total_mass_kg = (cad_mass_g + aux_mass_g) / 1000.0

    with (ROOT / "09_完整BOM采购清单" / "V35_BOM.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["编号", "零件/采购项", "数量", "单位", "材质/类别", "SW实测外廓(mm)", "合计质量(g)", "质量口径"])
        w.writerows(bom_rows)

    print(f"  CAD modeled mass: {cad_mass_g/1000:.3f} kg (Stock Al/Sheet={al_mass_g/1000:.3f} kg, 3D-Print PLA+={pla_mass_g/1000:.3f} kg)")
    print(f"  Auxiliary budget: {aux_mass_g/1000:.3f} kg")
    print(f"  TOTAL V3.5 MASS : {total_mass_kg:.3f} kg (vs V3.2 6.687 kg -> saved {6.687 - total_mass_kg:.3f} kg; vs V2.2 8.743 kg -> saved {8.7425 - total_mass_kg:.3f} kg!)")

    dim_rows = [
        ["版本", "设计代号", "V3.5_ZeroCNC_3DPrint", "-", "完全继承V3.2光学布局，0个CNC加工件，极限3D打印重构"],
        ["规则依据", "竞赛参考细则", "2026-11-17区赛细则", "-", "120×120×120mm最大外接，500mm/10kg/10min"],
        ["整机尺寸", "封闭外形(长×宽×高)", "339.0×379.0×484.5", "mm", "SolidWorks FX35_full重开BBOX实测(余量161/121/15.5mm)"],
        ["整机尺寸", "内构外形(不含外罩)", "338.0×378.0×483.7", "mm", "SolidWorks FX35_internal重开BBOX实测"],
        ["整机重量", "整机总预算(含918g辅件)", f"{total_mass_kg:.3f}", "kg", f"距10kg红线余量{10.0-total_mass_kg:.3f}kg，较V3.2再轻{6.687-total_mass_kg:.2f}kg"],
        ["加工模式", "定制CNC金属件数量", "0", "件", "底板/隔板/顶板/载物盘/轴承座/电机桥板/隔柱/护角全PLA+打印"],
        ["市售标准金属", "免CNC低成本标准件", "3×2020型材+6001轴承+Ø12光轴+3M轮+0.5铝片", "-", "淘宝直购免加工总价约¥150-220(含紧固件)"],
        ["坐标系", "全局原点", "转盘上表面中心(0,0,0)", "mm", "+Y朝前门，+Z向上(光学坐标与V3.2 100%完全一致!)"],
        ["相机", "机身中心 / 俯角 / 姿态", "(0,-200,315) / 51.89° / 横装", "mm/°", "海康MV-CS016-10UC + 现有4mm镜头，焦距标定估计4.196mm"],
        ["双激光", "100%镜像正交C+", "(±82.02,-82.02,326) / 66.44°", "mm/°", "R=116/116，圆孔99.05%/方槽96.19%/侧壁100%(+3.04°)"],
        ["底板/隔板", "错缝搭接4块2×2 PLA+", "338×378×6.0 / 3.0", "mm", "前后X拼缝错开130mm无弱十字缝，主轴电机间3片并排拉桥！"],
        ["顶三角拉板", "两半对拼6mm PLA+", "A06_Brace_L/R + 2压片", "mm", "单片≤150×199mm，轻松上256×256平台"],
        ["载物台/轴承座", "全PLA+打印加强设计", "Ø190×5盘 / Ø44×75双6001座", "mm", "保留46mm轴承跨距与Ø12标准钢光轴"],
        ["外罩", "激光安全剪板铝片", "0.5mm 消光铝 + 16段PLA护角", "mm", "遮光与联锁待实测"],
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
    print("\n=== 5. Generating Verified 14+1 and 04B Bambu 256x256mm 3MF Print Plates (100% of V3.5 PLA Parts) ===")
    out_dir = ROOT / "08_打印排版3MF"
    out_dir.mkdir(exist_ok=True)


    def oriented_tris(k: str) -> np.ndarray:
        tris = mesh_cache[k].copy()
        if k == "P02_LaserCollar":
            tris = tris @ rotmat(90.0, 0).T
        elif k in ("P02_LaserJaw", "T04_Table"):
            # Flip T04_Table upside down so flat top face prints on textured PEI plate (matte black + 0 support!)
            tris = tris @ rotmat(180.0, 0).T
        elif k == "T03_Hub":
            # Flip so wide Ø54 flange sits flat on bed (0 support!)
            tris = tris @ rotmat(180.0, 0).T
        elif k in ("P11_Clip", "G05_Return", "A05_2020_PrintHalf"):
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
    # Distributed cleanly across plates (8 + 8 + 7 = 23 pieces -> ONLY 13 main plates total!).
    plate_defs = {
        "01_V35_Optics_Mounts": [
            ("P03_Fork2020_R", 48, 52), ("P03_Fork2020_R", 128, 52), ("P03_Fork2020_L", 208, 52),
            ("P01_CamCage", 48, 145),
            ("P02_LaserCollar", 128, 145), ("P02_LaserCollar", 198, 145),
            ("P02_LaserJaw", 128, 210), ("P02_LaserJaw", 198, 210),
        ],
        "02_V35_Turntable_MatteBlack": [
            ("T04_Table", 128, 128),
        ],
        "03_V35_AntiPinch_Ring": [
            ("A04_Lip", 128, 128),
        ],
        "04_V35_Drive_Core_Pillars": [
            ("T06_Seat", 48, 52), ("T14_Tension", 132, 48), ("T03_Hub", 206, 48), ("T07_Retainer", 206, 102), ("T19_Shim", 152, 102), ("T19_Shim", 152, 128),
            ("T15_Pillar", 28, 122), ("T15_Pillar", 54, 122), ("T15_Pillar", 80, 122), ("T15_Pillar", 106, 122),
            ("A03_Standoff", 28, 154), ("A03_Standoff", 54, 154), ("A03_Standoff", 80, 154), ("A03_Standoff", 106, 154),
            ("A07_Splice", 34, 192), ("A07_Splice", 76, 192), ("A07_Splice", 118, 192), ("A07_Splice", 160, 192),
            ("A07_Splice", 34, 222), ("A07_Splice", 76, 222), ("A07_Splice", 118, 222), ("A07_Splice", 160, 222),
        ],
        "04B_V35_15mmAF_Patch": [
            ("T06_Seat", 60, 80), ("T03_Hub", 144, 144),
            ("T15_Pillar", 130, 56), ("T15_Pillar", 160, 56), ("T15_Pillar", 130, 90), ("T15_Pillar", 160, 90),
            ("T19_Shim", 195, 56), ("T19_Shim", 195, 90),
        ],
        "05_V35_Base_FR_Big": [
            ("A01_Base_FR", 128, 128),
        ],
        "06_V35_Base_RL_Big": [
            ("A01_Base_RL", 128, 96),
            ("A07_Splice", 34, 200), ("A07_Splice", 76, 200), ("A07_Splice", 118, 200), ("A07_Splice", 160, 200),
            ("A07_Splice", 34, 230), ("A07_Splice", 76, 230), ("A07_Splice", 118, 230), ("A07_Splice", 160, 230),
        ],
        "07_V35_Base_FL_RR_Pair": [
            ("A01_Base_FL", 68, 128), ("A01_Base_RR", 184, 108),
            ("A07_Splice", 164, 212), ("A07_Splice", 206, 212),
            ("A07_Splice", 164, 236), ("A07_Splice", 206, 236),
        ],
        "08_V35_Deck_FR_Big": [
            ("A02_Deck_FR", 128, 128),
        ],
        "09_V35_Deck_RL_Big": [
            ("A02_Deck_RL", 128, 96),
            ("A07_Splice", 34, 200), ("A07_Splice", 76, 200), ("A07_Splice", 118, 200),
        ],
        "10_V35_Deck_FL_RR_Pair": [
            ("A02_Deck_FL", 68, 128), ("A02_Deck_RR", 184, 128),
        ],
        "11_V35_Top_Brace_Left_Channels": [
            ("A06_Brace_L", 90, 90),
            ("G05_Return", 128, 186), ("G05_Return", 128, 208), ("G05_Return", 128, 230),
        ],
        "12_V35_Top_Brace_Right_Channels": [
            ("A06_Brace_R", 92, 110),
            ("G05_Return", 128, 224), ("G05_Return", 128, 242),
        ],
        "13_V35_Enclosure_Channels_11pcs": [
            ("G05_Return", 128, 18 + 20 * i) for i in range(11)
        ],
        "14_V35_Wiring_Safety_Specimens": [
            ("P10_Control", 72, 60), ("E05_Baffle", 174, 54), ("G09_Support", 224, 54), ("T10_HallClip", 174, 100),
            ("P11_Clip", 26, 130), ("P11_Clip", 60, 130), ("P11_Clip", 94, 130),
            ("P12_Corner", 130, 130), ("P12_Corner", 160, 130), ("P12_Corner", 190, 130), ("P12_Corner", 220, 130),
            ("X02_HoleSlotGauge", 68, 200), ("X03_FreeformTest", 176, 198),
        ],
        "15_V35_Optional_Printed_2020_HalfPosts": [
            ("A05_2020_PrintHalf", 128, 30 + 36 * i) for i in range(6)
        ],
    }

    # Verify every non-extra PLA part count matches assembly exactly!
    asm_pla = Counter(it["k"] for it in items if spec[it["k"]]["mat"] == "PLA")
    plated = Counter(k for pname, pl in plate_defs.items() if not pname.startswith(("15_", "04B_")) for k, _, _ in pl if k not in ("X02_HoleSlotGauge", "X03_FreeformTest", "T19_Shim"))
    for k, need in asm_pla.items():
        assert plated[k] == need, f"3MF count mismatch for {k}: plated={plated[k]} vs needed={need}"
    print(f"  3MF Part-Count Audit PASSED: all {sum(asm_pla.values())} PLA assembly instances accounted for across 14 main plates!")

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
    assert all(r["watertight"] for r in stl_rep.values())
    assert not any(r["hits"] for r in sight_rep.values())
    for name in ("ROTOR_R", "internal", "full", "check_R"):
        rec = json.loads((ROOT/"evidence"/(name+".json")).read_text("utf-8"))
        assert not rec["interference"] and not rec["issues"], rec
        if name != "ROTOR_R":
            reopen = json.loads((ROOT/"evidence"/(name+"_reopen.json")).read_text("utf-8"))
            assert not reopen["errors"] and all(p["solve"] and not p.get("interference") for p in reopen["poses"])
    final_val = {
        "version": "V3.5_ZeroCNC_3DPrint",
        "solidworks_parts_verified": len(spec),
        "pla_unique_parts": sum(1 for v in spec.values() if v["mat"] == "PLA"),
        "cnc_custom_metal_parts": 0,
        "solidworks_full_interference_count": len(full_sw["interference"]),
        "solidworks_check_R_interference_count": len(check_sw["interference"]),
        "solidworks_full_bbox_mm": full_reopen.get("bbox_mm"),
        "solidworks_motion_poses_verified": len(check_reopen["poses"]),
        "solidworks_motion_max_angle_err_deg": round(max(abs(((p["readback_deg"] - p["command_deg"] + 180) % 360) - 180) for p in check_reopen["poses"]), 6),
        "stl_count": len(stl_rep),
        "stl_watertight_count": sum(1 for v in stl_rep.values() if v["watertight"]),
        "step_count": len(step_rep),
        "step_valid_count": sum(1 for v in step_rep.values() if v["valid"]),
        "sightlines": sight_rep,
        "mass_budget": mass_rep,
        "plates_3mf_items": len(plates_rep),
    }
    (ROOT / "evidence" / "final_validation_v3.json").write_text(json.dumps(final_val, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== V3.5 FINAL VERIFICATION PASSED ===")
    print(json.dumps(final_val, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

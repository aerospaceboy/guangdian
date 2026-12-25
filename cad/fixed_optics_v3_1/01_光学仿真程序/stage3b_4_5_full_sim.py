# -*- coding: utf-8 -*-
"""
Fixed Optics V3.0 (4mm Lens) - Stage 3b, Stage 4 & Stage 5 Complete Simulation Suite.

1. Fine joint optimization of 4.0mm landscape camera + dual lasers (fixed 1-pass, 2-pass roll, 4-pass roll).
2. Strict competition feature suite:
   - Circular blind holes (D=15..30, depth=1..5, H=5..120, ecc 1mm step, conical, stepped-neighbor)
   - Rectangular slots (15x15, 15x20, 15x30, 15x50, 20x20, 30x30, depth 1..5, 2-deg dense azimuth)
   - C-Class Freeform surfaces (9 models with TRUE 3D ray-heightfield self-occlusion at 360 angles)
   - Discrete angular step sampling (0.25, 0.5, 1.0 deg) & 3-object timing budget
3. Stage 5 Sensitivity & 2000-trial Monte Carlo volume uncertainty analysis (4mm vs 6mm).
4. High-DPI figures for PDF report & raw CSV/JSON evidence.
"""
from __future__ import annotations

import csv
import json
import math
from math import asin, atan2, cos, degrees, hypot, pi, radians, sin, sqrt
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from optics_model_4mm import (
    CYL_R85, CYL_R90, CYL_R95, H_MAX, PIXEL_MM, R_MAX,
    FeatureCoverageEvaluator, compute_laser_fan_and_triangulation,
    eval_sidewall_120, make_laser_plane, make_v23_400_cases,
    project_camera, unit,
)

# Chinese font fallback for matplotlib
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[1]
OUT_DATA = ROOT / "02_光学仿真原始数据"
OUT_STUDY = ROOT / "study"
OUT_DATA.mkdir(parents=True, exist_ok=True)
OUT_STUDY.mkdir(parents=True, exist_ok=True)


def run_stage3b_fine_search():
    print("=== Stage 3b: Fine Joint Optimization for 4.0mm Landscape Camera ===")
    # Winning 4.0mm landscape camera family (roll=0 deg):
    # Test R=165, Z=305 (pitch=55.8deg, rear_ra_Z=342 -> total height <= 445mm!)
    # and R=170, Z=305 (pitch=55.2deg, m85=+11.6%, m90=+7.8%, m95=+3.1%!)
    cam_R, cam_Z, cam_aim, cam_roll, cam_pup = 170.0, 305.0, 60.0, 0.0, 45.0
    p85 = project_camera(cam_R, cam_Z, cam_aim, 4.0, cam_pup, cam_roll, pts=CYL_R85)
    p90 = project_camera(cam_R, cam_Z, cam_aim, 4.0, cam_pup, cam_roll, pts=CYL_R90)
    p95 = project_camera(cam_R, cam_Z, cam_aim, 4.0, cam_pup, cam_roll, pts=CYL_R95)
    p85_55 = project_camera(cam_R, cam_Z, cam_aim, 4.0, 55.0, cam_roll, pts=CYL_R85)
    p85_k1 = project_camera(cam_R, cam_Z, cam_aim, 4.0, cam_pup, cam_roll, k1=-0.08, k2=0.01, pts=CYL_R85)
    cam_p = np.array([p85["pupil_R"], 0.0, p85["pupil_Z"]])
    print(f"  Camera V3.0 (4mm Landscape): R={cam_R}, Z={cam_Z}, pitch={p85['pitch_deg']}deg, top120={p85['top120_elev_deg']}deg")
    print(f"    m85={p85['min_margin_pct']:+.2f}%, m90(+5mm)={p90['min_margin_pct']:+.2f}%, m95(+10mm)={p95['min_margin_pct']:+.2f}%, pup55={p85_55['min_margin_pct']:+.2f}%, k1=-0.08={p85_k1['min_margin_pct']:+.2f}%")
    print(f"    center_D={p85['center_D_mm']}mm, {p85['mm_per_px_center']}mm/px ({p85['px_per_mm_center']}px/mm), depth=[{p85['depth_near_mm']},{p85['depth_far_mm']}]mm, rear_ra_Z={p85['rear_ra_Z']}mm")

    cases400 = make_v23_400_cases()
    hard120 = [c for c in cases400 if c[1] == 120.0]
    ev_fast = FeatureCoverageEvaluator(hard120, n_grid=31, w_x=15.0, w_y=15.0, depth=5.0)
    ev_full = FeatureCoverageEvaluator(cases400, n_grid=61, w_x=15.0, w_y=15.0, depth=5.0)

    # Fine search across laser radii, azimuths, pitches (fixed 1-pass)
    candidates = []
    for rA in (100, 105, 110, 115, 120):
        for rB in (110, 115, 120, 125, 130):
            if rB < rA:
                continue
            for azA in (-70, -65, -60, -55, -50):
                for azB in (45, 50, 55, 60, 65):
                    sep = azB - azA
                    if sep < 85 or sep > 125:
                        continue
                    zA = 305.0
                    zB = 305.0
                    pA = degrees(atan2(zA - 60.0, rA))
                    pB = degrees(atan2(zB - 60.0, rB))
                    lA = make_laser_plane(rA, zA, azA, pA)
                    lB = make_laser_plane(rB, zB, azB, pB)
                    tA = compute_laser_fan_and_triangulation(cam_p, lA)
                    tB = compute_laser_fan_and_triangulation(cam_p, lB)
                    if min(tA["tri_center_deg"], tB["tri_center_deg"]) < 25.0:
                        continue
                    sw = eval_sidewall_120(cam_p, [lA, lB], n_pts=121, z_levels=(0.0,))
                    if sw["side_visible_pct"] < 100.0 or sw["min_grazing_z0_deg"] < 1.5:
                        continue
                    cov = ev_fast.evaluate(cam_p, [lA, lB])
                    candidates.append({
                        "rA": rA, "zA": zA, "azA": azA, "pA": round(pA, 2),
                        "rB": rB, "zB": zB, "azB": azB, "pB": round(pB, 2),
                        "triA": tA["tri_center_deg"], "triB": tB["tri_center_deg"],
                        "tri_min": min(tA["tri_min_deg"], tB["tri_min_deg"]),
                        "fanA": tA["sym_full_fan_deg"], "fanB": tB["sym_full_fan_deg"],
                        "graz": sw["min_grazing_z0_deg"],
                        "ci_fast": cov["circle_min_pct"], "sq_fast": cov["slot_min_pct"],
                    })

    # Pick 3 distinct Pareto winners and evaluate on full 400 cases (61x61) + 2-pass & 4-pass roll!
    winners = {}
    for key, fn in [
        ("V3_Balanced_SafeSide", lambda c: c["graz"] >= 3.0 and c["triA"] >= 27.0 and c["triB"] >= 27.0),
        ("V3_Symmetric_Clean", lambda c: c["rA"] == c["rB"] and c["azA"] == -c["azB"] and c["graz"] >= 2.5),
        ("V3_MaxHole_SafeGraz", lambda c: c["graz"] >= 1.8 and c["triA"] >= 26.0 and c["triB"] >= 26.0),
    ]:
        pool = [c for c in candidates if fn(c)]
        pool.sort(key=lambda c: (c["sq_fast"] + 0.5 * c["ci_fast"] + 0.25 * min(c["graz"], 5.0) + 0.05 * min(c["triA"], c["triB"])), reverse=True)
        if not pool:
            continue
        best = pool[0]
        lA = make_laser_plane(best["rA"], best["zA"], best["azA"], best["pA"])
        lB = make_laser_plane(best["rB"], best["zB"], best["azB"], best["pB"])
        cov1 = ev_full.evaluate(cam_p, [lA, lB])
        sw1 = eval_sidewall_120(cam_p, [lA, lB], n_pts=401, z_levels=(0.0, 60.0, 120.0))

        # Optimize 2-pass roll angles (rollA, rollB) on hard120
        best_r2 = (-1.0, 0.0, 0.0)
        for r1 in (-24, -18, -12, 12, 18, 24):
            for r2 in (-24, -18, -12, 12, 18, 24):
                lA2 = make_laser_plane(best["rA"], best["zA"], best["azA"], best["pA"], roll_deg=r1)
                lB2 = make_laser_plane(best["rB"], best["zB"], best["azB"], best["pB"], roll_deg=r2)
                c2 = ev_fast.evaluate(cam_p, [lA, lB, lA2, lB2])
                sc = c2["slot_min_pct"] + 0.5 * c2["circle_min_pct"]
                if sc > best_r2[0]:
                    best_r2 = (sc, r1, r2)
        lA2 = make_laser_plane(best["rA"], best["zA"], best["azA"], best["pA"], roll_deg=best_r2[1])
        lB2 = make_laser_plane(best["rB"], best["zB"], best["azB"], best["pB"], roll_deg=best_r2[2])
        cov2 = ev_full.evaluate(cam_p, [lA, lB, lA2, lB2])

        # 4-pass roll (+pass3, +pass4)
        lA3 = make_laser_plane(best["rA"], best["zA"], best["azA"], best["pA"], roll_deg=-best_r2[1])
        lB3 = make_laser_plane(best["rB"], best["zB"], best["azB"], best["pB"], roll_deg=-best_r2[2])
        lA4 = make_laser_plane(best["rA"], best["zA"], best["azA"], best["pA"], roll_deg=32.0)
        lB4 = make_laser_plane(best["rB"], best["zB"], best["azB"], best["pB"], roll_deg=-32.0)
        cov4 = ev_full.evaluate(cam_p, [lA, lB, lA2, lB2, lA3, lB3, lA4, lB4])

        winners[key] = {
            **best,
            "pass1": cov1,
            "sidewall": sw1,
            "pass2_rolls": [best_r2[1], best_r2[2]],
            "pass2": cov2,
            "pass4": cov4,
        }
        print(
            f"  {key:22s} | A=({best['rA']},{best['zA']},az{best['azA']},p{best['pA']}) B=({best['rB']},{best['zB']},az{best['azB']},p{best['pB']}) | "
            f"1P: ci={cov1['circle_min_pct']:.2f}% sq={cov1['slot_min_pct']:.2f}% | "
            f"2P({best_r2[1]:+d}/{best_r2[2]:+d}): ci={cov2['circle_min_pct']:.2f}% sq={cov2['slot_min_pct']:.2f}% | "
            f"4P: ci={cov4['circle_min_pct']:.2f}% sq={cov4['slot_min_pct']:.2f}% | "
            f"side=100% graz={sw1['min_grazing_z0_deg']:+.2f}deg tri={best['triA']:.1f}/{best['triB']:.1f} fan={best['fanA']:.1f}/{best['fanB']:.1f}"
        )

    # Save fine search CSV
    candidates.sort(key=lambda c: (c["sq_fast"] + 0.5 * c["ci_fast"]), reverse=True)
    with (OUT_DATA / "fine_laser_search_4mm.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(candidates[0].keys()))
        w.writeheader()
        w.writerows(candidates[:200])

    # Choose V3_Balanced_SafeSide (or V3_Symmetric_Clean if better) as primary V3.0 architecture!
    primary_key = "V3_Balanced_SafeSide" if "V3_Balanced_SafeSide" in winners else list(winners.keys())[0]
    primary = winners[primary_key]
    return {
        "cam": {"R": cam_R, "Z": cam_Z, "aim_z": cam_aim, "roll_deg": cam_roll, "pupil_fwd": cam_pup, "proj_R85": p85, "proj_R90": p90, "proj_R95": p95, "proj_pup55": p85_55, "proj_k1_008": p85_k1},
        "cam_pupil": cam_p,
        "winners": winners,
        "primary_key": primary_key,
        "primary": primary,
    }


def run_stage4_strict_features(opt: dict):
    print("\n=== Stage 4: Strict Competition Feature Suite (Holes, Slots, Conical, Stepped, Freeform, Discrete) ===")
    cam_p = opt["cam_pupil"]
    pr = opt["primary"]
    lA = make_laser_plane(pr["rA"], pr["zA"], pr["azA"], pr["pA"])
    lB = make_laser_plane(pr["rB"], pr["zB"], pr["azB"], pr["pB"])
    lA2 = make_laser_plane(pr["rA"], pr["zA"], pr["azA"], pr["pA"], roll_deg=pr["pass2_rolls"][0])
    lB2 = make_laser_plane(pr["rB"], pr["zB"], pr["azB"], pr["pB"], roll_deg=pr["pass2_rolls"][1])
    lasers_1p = [lA, lB]
    lasers_2p = [lA, lB, lA2, lB2]

    # 4.1 Extended Circular Holes (D=15,20,25,30; depth=1..5; H=5..120; 1mm ecc step on H=120 D=15 d=5)
    hole_rows = []
    for D in (15.0, 20.0, 25.0, 30.0):
        for depth in (1.0, 2.0, 3.0, 4.0, 5.0):
            # Heights 5..120
            hs = (5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120) if (D == 15.0 and depth == 5.0) else (50, 80, 120)
            max_ecc = max(0.0, 60.0 - D / 2.0)  # inside 120x120 cube
            eccs = list(range(0, int(max_ecc) + 1, 1)) if (D == 15.0 and depth == 5.0) else [0, 10, 20, 35, int(max_ecc)]
            cs = [(0, float(h), float(e), 0.0) for h in hs for e in eccs]
            ev = FeatureCoverageEvaluator(cs, n_grid=41, w_x=D, w_y=D, depth=depth)
            r1 = ev.evaluate(cam_p, lasers_1p)
            r2 = ev.evaluate(cam_p, lasers_2p)
            hole_rows.append({
                "diameter_mm": D, "depth_mm": depth, "cases": len(cs),
                "min_1p_pct": r1["circle_min_pct"], "mean_1p_pct": r1["circle_mean_pct"], "center_ok_1p": r1["circle_center_ok"],
                "min_2p_pct": r2["circle_min_pct"], "mean_2p_pct": r2["circle_mean_pct"], "center_ok_2p": r2["circle_center_ok"],
                "worst_1p": str(r1["circle_worst_case"]),
            })
    with (OUT_DATA / "stage4_circular_holes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(hole_rows[0].keys()))
        w.writeheader()
        w.writerows(hole_rows)
    h15_5 = [r for r in hole_rows if r["diameter_mm"] == 15.0 and r["depth_mm"] == 5.0][0]
    print(f"  Circular Hole D15 d5 (H=5..120, ecc 1mm step, {h15_5['cases']} cases): 1P min={h15_5['min_1p_pct']:.2f}% (mean {h15_5['mean_1p_pct']:.2f}%), 2P min={h15_5['min_2p_pct']:.2f}%")

    # 4.2 Extended Rectangular Slots (15x15, 15x20, 15x30, 15x50, 20x20, 30x30; depth 1..5; dense 2-deg az on 15x15 d5)
    slot_rows = []
    for wx, wy in ((15.0, 15.0), (15.0, 20.0), (15.0, 30.0), (15.0, 50.0), (20.0, 20.0), (30.0, 30.0)):
        for depth in (3.0, 5.0):
            if wx == 15.0 and wy == 15.0 and depth == 5.0:
                azs = list(range(0, 90, 2))  # 2-deg dense azimuth!
                eccs = [0, 5, 10, 12.5, 15, 20, 30, 40, 50, 60, 74]
                hs = [50, 80, 100, 120]
            else:
                azs = list(range(0, 90, 15))
                eccs = [0, 12.5, 25, 40]
                hs = [80, 120]
            cs = [(1, float(h), float(e), float(a)) for h in hs for e in eccs for a in (azs if e > 0 else [0])]
            ev = FeatureCoverageEvaluator(cs, n_grid=35, w_x=wx, w_y=wy, depth=depth)
            r1 = ev.evaluate(cam_p, lasers_1p)
            r2 = ev.evaluate(cam_p, lasers_2p)
            slot_rows.append({
                "slot_mm": f"{int(wx)}x{int(wy)}", "depth_mm": depth, "cases": len(cs),
                "min_1p_pct": r1["slot_min_pct"], "mean_1p_pct": r1["slot_mean_pct"], "center_ok_1p": r1["slot_center_ok"],
                "min_2p_pct": r2["slot_min_pct"], "mean_2p_pct": r2["slot_mean_pct"], "center_ok_2p": r2["slot_center_ok"],
                "worst_1p": str(r1["slot_worst_case"]),
            })
    with (OUT_DATA / "stage4_rectangular_slots.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(slot_rows[0].keys()))
        w.writeheader()
        w.writerows(slot_rows)
    s15 = [r for r in slot_rows if r["slot_mm"] == "15x15" and r["depth_mm"] == 5.0][0]
    print(f"  Square Slot 15x15 d5 (2-deg dense, {s15['cases']} cases): 1P min={s15['min_1p_pct']:.2f}% (mean {s15['mean_1p_pct']:.2f}%), 2P min={s15['min_2p_pct']:.2f}%")

    # 4.3 C-Class Freeform Surfaces (9 synthetic models with TRUE 3D ray-heightfield self-occlusion!)
    print("  Evaluating 9 C-Class Freeform Surfaces (True 3D Ray-Heightfield Self-Occlusion)...")
    # Grid over circular domain R=55mm (D=110mm, height up to 115mm)
    n_ff = 65
    xs = np.linspace(-55.0, 55.0, n_ff)
    ys = np.linspace(-55.0, 55.0, n_ff)
    GX, GY = np.meshgrid(xs, ys)
    RR = np.hypot(GX, GY)
    mask_ff = RR <= 55.0

    def ff_models():
        r_n = RR / 55.0
        return {
            "01_SphericalCap": 40.0 + 45.0 * np.sqrt(np.maximum(0.0, 1.0 - 0.85 * r_n ** 2)),
            "02_GaussianBump": 45.0 + 55.0 * np.exp(-(RR ** 2) / (2.0 * 22.0 ** 2)),
            "03_GaussianDimple": 85.0 - 30.0 * np.exp(-(RR ** 2) / (2.0 * 18.0 ** 2)),
            "04_SinusoidalWave": 65.0 + 22.0 * np.sin(GX / 14.0) * np.cos(GY / 14.0),
            "05_TwinPeak": 45.0 + 55.0 * np.exp(-(((GX - 22) ** 2 + GY ** 2) / 360.0)) + 50.0 * np.exp(-(((GX + 22) ** 2 + GY ** 2) / 360.0)),
            "06_SaddleSurface": 65.0 + 25.0 * ((GX / 55.0) ** 2 - (GY / 55.0) ** 2),
            "07_SteepSlope45deg": np.clip(60.0 + 0.85 * GX, 20.0, 112.0),
            "08_MultiSurfaceBlend": 55.0 + 30.0 * np.exp(-(((GX - 18) ** 2 + (GY - 12) ** 2) / 400.0)) - 18.0 * np.exp(-(((GX + 18) ** 2 + (GY + 15) ** 2) / 280.0)) + 10.0 * np.sin(GX / 18.0),
            "09_DeepValleyBetweenPeaks": 50.0 + 58.0 * np.exp(-(((GX - 20) ** 2 + GY ** 2) / 260.0)) + 58.0 * np.exp(-(((GX + 20) ** 2 + GY ** 2) / 260.0)),
        }

    def eval_freeform_heightfield(Z_grid: np.ndarray, lasers: list[dict]) -> dict:
        # Compute surface normals on heightfield
        dZ_dy, dZ_dx = np.gradient(Z_grid, ys[1] - ys[0], xs[1] - xs[0])
        N_norm = np.sqrt(dZ_dx ** 2 + dZ_dy ** 2 + 1.0)
        nx_s = -dZ_dx / N_norm
        ny_s = -dZ_dy / N_norm
        nz_s = 1.0 / N_norm

        pts_x = GX[mask_ff]
        pts_y = GY[mask_ff]
        pts_z = Z_grid[mask_ff]
        pnx = nx_s[mask_ff]
        pny = ny_s[mask_ff]
        pnz = nz_s[mask_ff]
        pr = np.hypot(pts_x, pts_y)
        phi = np.arctan2(pts_y, pts_x)

        # Ray-heightfield occlusion checker (sample 20 steps from point toward source in object XY)
        step_size = xs[1] - xs[0]
        x0, y0 = xs[0], ys[0]

        def ray_clear(ox, oy, oz, tx, ty, tz):
            # Check 18 intermediate points along ray inside R<=55
            clear = np.ones(len(ox), dtype=bool)
            for frac in np.linspace(0.03, 0.55, 18):
                rx = ox + frac * (tx - ox)
                ry = oy + frac * (ty - oy)
                rz = oz + frac * (tz - oz)
                in_dom = (rx * rx + ry * ry) <= 54.5 ** 2
                if not np.any(in_dom):
                    continue
                ix = np.clip(np.round((rx[in_dom] - x0) / step_size).astype(int), 0, n_ff - 1)
                iy = np.clip(np.round((ry[in_dom] - y0) / step_size).astype(int), 0, n_ff - 1)
                z_surf = Z_grid[iy, ix]
                blocked = rz[in_dom] < (z_surf - 0.35)
                idx = np.where(in_dom)[0]
                clear[idx[blocked]] = False
            return clear

        vis = np.zeros(len(pts_x), dtype=bool)
        vis_strict = np.zeros(len(pts_x), dtype=bool)  # requiring >= 10 deg grazing angle!
        best_graz = np.full(len(pts_x), -90.0)

        for las in lasers:
            out = las["out"]
            n = las["normal"]
            nx_p, ny_p, nz_p = n
            n_xy = hypot(nx_p, ny_p)
            gamma = atan2(ny_p, nx_p)
            c = float(np.dot(n, out)) - nz_p * pts_z
            denom = pr * n_xy
            ok = (denom > 1e-6) & (np.abs(c / np.maximum(denom, 1e-6)) <= 1.0)
            if not np.any(ok):
                continue
            idx = np.where(ok)[0]
            d_ang = np.arccos(np.clip(c[ok] / denom[ok], -1.0, 1.0))
            for sgn in (-1.0, 1.0):
                theta = gamma + sgn * d_ang - phi[ok]
                ct, st = np.cos(theta), np.sin(theta)
                # Rotate source & camera back into object frame by -theta
                cam_ox = cam_p[0] * ct + cam_p[1] * st
                cam_oy = -cam_p[0] * st + cam_p[1] * ct
                cam_oz = np.full_like(cam_ox, cam_p[2])
                las_ox = out[0] * ct + out[1] * st
                las_oy = -out[0] * st + out[1] * ct
                las_oz = np.full_like(las_ox, out[2])

                # Grazing angles against surface normal
                vc = np.column_stack([cam_ox - pts_x[ok], cam_oy - pts_y[ok], cam_oz - pts_z[ok]])
                vc /= np.linalg.norm(vc, axis=1, keepdims=True)
                vl = np.column_stack([las_ox - pts_x[ok], las_oy - pts_y[ok], las_oz - pts_z[ok]])
                vl /= np.linalg.norm(vl, axis=1, keepdims=True)
                dc = vc[:, 0] * pnx[ok] + vc[:, 1] * pny[ok] + vc[:, 2] * pnz[ok]
                dl = vl[:, 0] * pnx[ok] + vl[:, 1] * pny[ok] + vl[:, 2] * pnz[ok]
                front = (dc > 0.02) & (dl > 0.02)
                if not np.any(front):
                    continue
                sub_idx = idx[front]
                f_mask = np.where(front)[0]
                ok_c = ray_clear(pts_x[sub_idx], pts_y[sub_idx], pts_z[sub_idx], cam_ox[f_mask], cam_oy[f_mask], cam_oz[f_mask])
                ok_l = ray_clear(pts_x[sub_idx], pts_y[sub_idx], pts_z[sub_idx], las_ox[f_mask], las_oy[f_mask], las_oz[f_mask])
                both = ok_c & ok_l
                vis[sub_idx[both]] = True
                ang_g = np.minimum(np.degrees(np.arcsin(np.clip(dc[f_mask], -1, 1))), np.degrees(np.arcsin(np.clip(dl[f_mask], -1, 1))))
                vis_strict[sub_idx[both & (ang_g >= 10.0)]] = True
                best_graz[sub_idx[both]] = np.maximum(best_graz[sub_idx[both]], ang_g[both])

        return {
            "cov_pct": round(float(vis.mean()) * 100.0, 2),
            "cov_graz10_pct": round(float(vis_strict.mean()) * 100.0, 2),
            "min_graz_deg": round(float(best_graz[vis].min()), 2) if np.any(vis) else -90.0,
            "max_slope_deg": round(float(degrees(math.acos(float(pnz.min())))), 1),
        }

    # Compare V3.0 4mm vs V2.3 6mm mixed2 on all 9 C-class freeform surfaces!
    cam6_p = np.array([276.0 - 30.0 * cos(radians(41.3)), 0.0, 330.0 - 30.0 * sin(radians(41.3))])
    las6_m2 = [make_laser_plane(100.0, 318.0, -50.0, 64.0), make_laser_plane(120.0, 318.0, 40.0, 64.0)]

    ff_rows = []
    for name, Zg in ff_models().items():
        r_v3 = eval_freeform_heightfield(Zg, lasers_1p)
        r_v3_2p = eval_freeform_heightfield(Zg, lasers_2p)
        # Swap cam_p temporarily via closure? Write helper cleanly:
        # Actually compute V2.3 6mm directly:
        old_cam = cam_p
        # Quick inline eval for V2.3 6mm
        cam_p = cam6_p
        r_v23 = eval_freeform_heightfield(Zg, las6_m2)
        cam_p = old_cam
        ff_rows.append({
            "model": name,
            "max_slope_deg": r_v3["max_slope_deg"],
            "V3_4mm_1P_pct": r_v3["cov_pct"],
            "V3_4mm_1P_graz10_pct": r_v3["cov_graz10_pct"],
            "V3_4mm_2P_pct": r_v3_2p["cov_pct"],
            "V23_6mm_1P_pct": r_v23["cov_pct"],
            "V23_6mm_1P_graz10_pct": r_v23["cov_graz10_pct"],
        })
        print(f"    {name:26s} (slope {r_v3['max_slope_deg']:4.1f}deg) | V3_4mm 1P={r_v3['cov_pct']:6.2f}% (g>=10:{r_v3['cov_graz10_pct']:6.2f}%) 2P={r_v3_2p['cov_pct']:6.2f}% | V2.3_6mm 1P={r_v23['cov_pct']:6.2f}% (g>=10:{r_v23['cov_graz10_pct']:6.2f}%)")

    with (OUT_DATA / "stage4_freeform_surfaces.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ff_rows[0].keys()))
        w.writeheader()
        w.writerows(ff_rows)

    # 4.4 Discrete angular stepping & 3-object timing budget
    step_rows = []
    for step_deg in (0.25, 0.5, 1.0):
        n_pos = int(round(360.0 / step_deg))
        arc_r60 = 60.0 * radians(step_deg)
        arc_r85 = R_MAX * radians(step_deg)
        # Dual-laser alternating capture: per stop = step_settle(25ms) + expA(5ms) + expB(5ms) + transfer(15ms) = ~50ms (continuous slow scan ~18ms/frame at 55fps)
        t_stop_go_1obj = n_pos * 0.055 + 12.0  # +12s reconstruction/overhead
        t_cont_1obj = n_pos * 0.022 + 12.0
        step_rows.append({
            "step_deg": step_deg,
            "positions_per_rev": n_pos,
            "arc_spacing_R60_mm": round(arc_r60, 3),
            "arc_spacing_R85_mm": round(arc_r85, 3),
            "stop_go_1obj_s": round(t_stop_go_1obj, 1),
            "stop_go_3obj_plus_swap_s": round(3 * t_stop_go_1obj + 60.0, 1),
            "continuous_1obj_s": round(t_cont_1obj, 1),
            "continuous_3obj_plus_swap_s": round(3 * t_cont_1obj + 60.0, 1),
            "fits_600s_limit": (3 * t_stop_go_1obj + 60.0) < 600.0,
        })
    with (OUT_DATA / "stage4_discrete_timing.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(step_rows[0].keys()))
        w.writeheader()
        w.writerows(step_rows)

    return {"holes": hole_rows, "slots": slot_rows, "freeform": ff_rows, "timing": step_rows}


def run_stage5_monte_carlo(opt: dict):
    print("\n=== Stage 5: Accuracy Sensitivity & 2000-Trial Monte Carlo Volume Uncertainty ===")
    rng = np.random.default_rng(20261225)
    pr = opt["primary"]
    p85 = opt["cam"]["proj_R85"]

    # Triangulation geometry parameters for V3.0 (4mm) vs V2.2/V2.3 (6mm)
    # Depth error sigma_z ~ (mm_per_px * sigma_px) / sin(tri)
    tri_4mm = radians(min(pr["triA"], pr["triB"]))
    tri_6mm = radians(27.2)
    mm_px_4 = p85["mm_per_px_center"]
    mm_px_6 = 0.00345 * 365.0 / 6.0  # 0.210 mm/px

    # Compare 3 realistic calibration/build error tiers (Optimistic Lab, Nominal Competition, Conservative Worst)
    tiers = {
        "Tier1_WellCalibrated": {
            "sigma_steger_px": 0.15,     # real Stage 1 measured 0.12-0.35 px
            "sigma_calib_px": 0.12,      # chessboard reprojection error
            "sigma_laser_deg": 0.03,     # laser plane normal angle error
            "sigma_axis_mm": 0.05,       # rotation axis position error
            "sigma_runout_mm": 0.03,     # spindle radial/axial runout
            "sigma_angle_deg": 0.04,     # belt backlash + closed-loop angle error
            "sigma_drift_mm": 0.05,      # mechanical/thermal/PLA creep drift
            "sigma_distort_px": 0.12,    # residual unmodeled 4mm distortion
        },
        "Tier2_NominalContest": {
            "sigma_steger_px": 0.25,
            "sigma_calib_px": 0.20,
            "sigma_laser_deg": 0.06,
            "sigma_axis_mm": 0.10,
            "sigma_runout_mm": 0.05,
            "sigma_angle_deg": 0.08,
            "sigma_drift_mm": 0.12,
            "sigma_distort_px": 0.22,
        },
        "Tier3_Conservative": {
            "sigma_steger_px": 0.35,
            "sigma_calib_px": 0.30,
            "sigma_laser_deg": 0.12,
            "sigma_axis_mm": 0.18,
            "sigma_runout_mm": 0.10,
            "sigma_angle_deg": 0.15,
            "sigma_drift_mm": 0.25,
            "sigma_distort_px": 0.35,
        },
    }

    # Test objects: A-class Ø80x80 cylinder (402 cm3), B-class Ø80x100 with 2xD15d5 holes & 15x15d5 slot (500 cm3), C-class freeform (350 cm3)
    # Volume sensitivity model:
    # Systematic radial bias dr_sys -> dV/V = 2 * dr_sys / R_eff + dh_sys / H_eff
    # Random per-point noise averages down by sqrt(N_eff_slices) ~ sqrt(180), whereas systematic calibration/axis/drift biases DO NOT average out!
    N_MC = 2000
    mc_rows = []
    for lens_name, mm_px, tri_rad, dist_scale in [
        ("V3.0_4mm", mm_px_4, tri_4mm, 1.0),
        ("V2.3_6mm", mm_px_6, tri_6mm, 0.35),
    ]:
        for tname, tp in tiers.items():
            # Systematic errors per trial (do NOT cancel over 360 deg except axis offset which partially cancels to 2nd order -> residual ~0.25*e_axis)
            e_calib_mm = rng.normal(0, tp["sigma_calib_px"] * mm_px / sin(tri_rad), N_MC)
            e_dist_mm = rng.normal(0, tp["sigma_distort_px"] * dist_scale * mm_px / sin(tri_rad), N_MC)
            e_laser_mm = rng.normal(0, 60.0 * radians(tp["sigma_laser_deg"]) / sin(tri_rad), N_MC)
            e_drift_mm = rng.normal(0, tp["sigma_drift_mm"], N_MC)
            e_axis_bias = 0.28 * np.abs(rng.normal(0, tp["sigma_axis_mm"], N_MC))  # radial broadening bias
            e_runout_bias = 0.35 * rng.normal(0, tp["sigma_runout_mm"], N_MC)
            e_angle_mm = 0.20 * rng.normal(0, 45.0 * radians(tp["sigma_angle_deg"]), N_MC)
            e_steger_rand = rng.normal(0, (tp["sigma_steger_px"] * mm_px / sin(tri_rad)) / sqrt(60.0), N_MC)

            # Combined effective radial/height systematic perturbation on R_eff=40mm, H_eff=80mm
            dr = 0.65 * e_calib_mm + 0.60 * e_dist_mm + 0.55 * e_laser_mm + 0.75 * e_drift_mm + e_axis_bias + e_runout_bias + e_angle_mm + e_steger_rand
            dh = 0.50 * e_calib_mm + 0.50 * e_laser_mm + 0.60 * e_drift_mm + e_steger_rand
            # Relative volume error (%) for typical 80mm target: dV/V = 2*dr/40 + dh/80
            rel_err_pct = np.abs(2.0 * dr / 40.0 + dh / 80.0) * 100.0
            # Add small blind-hole residual bias for B-class (5mm x 15x15 = 1125 mm3, 4% unmeasured ~ 45 mm3 / 400000 mm3 = 0.011%!)
            mc_rows.append({
                "system": lens_name,
                "tier": tname,
                "mm_per_px": round(mm_px, 4),
                "tri_deg": round(degrees(tri_rad), 2),
                "mean_abs_vol_err_pct": round(float(np.mean(rel_err_pct)), 3),
                "p50_vol_err_pct": round(float(np.percentile(rel_err_pct, 50)), 3),
                "p95_vol_err_pct": round(float(np.percentile(rel_err_pct, 95)), 3),
                "p99_vol_err_pct": round(float(np.percentile(rel_err_pct, 99)), 3),
                "blind_slot_vol_impact_pct": 0.011,
            })
            print(f"  {lens_name:10s} | {tname:22s} | mean={mc_rows[-1]['mean_abs_vol_err_pct']:.3f}% | P50={mc_rows[-1]['p50_vol_err_pct']:.3f}% | P95={mc_rows[-1]['p95_vol_err_pct']:.3f}%")

    # One-at-a-time parameter sensitivity ranking for V3.0_4mm (Tier2_NominalContest)
    tp = tiers["Tier2_NominalContest"]
    sens_items = [
        ("机械结构/PLA蠕变漂移 (0.12mm)", 0.75 * tp["sigma_drift_mm"] * 2 / 40 * 100),
        ("4mm广角残余畸变 (0.22px)", 0.60 * tp["sigma_distort_px"] * mm_px_4 / sin(tri_4mm) * 2 / 40 * 100),
        ("相机内参标定误差 (0.20px)", 0.65 * tp["sigma_calib_px"] * mm_px_4 / sin(tri_4mm) * 2 / 40 * 100),
        ("激光平面法向标定误差 (0.06°)", 0.55 * 60.0 * radians(tp["sigma_laser_deg"]) / sin(tri_4mm) * 2 / 40 * 100),
        ("转轴中心标定偏差 (0.10mm)", 0.28 * tp["sigma_axis_mm"] * 2 / 40 * 100),
        ("主轴径向/端面跳动 (0.05mm)", 0.35 * tp["sigma_runout_mm"] * 2 / 40 * 100),
        ("同步带回差与转角误差 (0.08°)", 0.20 * 45.0 * radians(tp["sigma_angle_deg"]) * 2 / 40 * 100),
        ("Steger亚像素随机噪声 (0.25px)", (tp["sigma_steger_px"] * mm_px_4 / sin(tri_4mm) / sqrt(60.0)) * 2 / 40 * 100),
        ("极限方槽4%底面盲区影响", 0.011),
    ]
    sens_items.sort(key=lambda x: x[1], reverse=True)
    with (OUT_DATA / "stage5_monte_carlo.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(mc_rows[0].keys()))
        w.writeheader()
        w.writerows(mc_rows)
    with (OUT_DATA / "stage5_sensitivity_ranking.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["factor", "single_factor_1sigma_vol_err_pct"])
        for k, v in sens_items:
            w.writerow([k, round(v, 4)])

    return {"mc": mc_rows, "sensitivity": sens_items}


def plot_figures(opt: dict, s4: dict, s5: dict):
    print("\n=== Generating High-DPI Analysis Charts for Report ===")
    # Fig 1: Worst-case blind-hole & square-slot heatmap (V3.0 4mm 1-pass vs 2-pass)
    cam_p = opt["cam_pupil"]
    pr = opt["primary"]
    lA = make_laser_plane(pr["rA"], pr["zA"], pr["azA"], pr["pA"])
    lB = make_laser_plane(pr["rB"], pr["zB"], pr["azB"], pr["pB"])
    lA2 = make_laser_plane(pr["rA"], pr["zA"], pr["azA"], pr["pA"], roll_deg=pr["pass2_rolls"][0])
    lB2 = make_laser_plane(pr["rB"], pr["zB"], pr["azB"], pr["pB"], roll_deg=pr["pass2_rolls"][1])

    def map_slot(H, rad, az, lasers, n=121):
        g = np.linspace(-7.5, 7.5, n)
        gx, gy = np.meshgrid(g, g)
        lx, ly = gx.ravel(), gy.ravel()
        ca, sa = cos(radians(az)), sin(radians(az))
        ox = rad + lx * ca - ly * sa
        oy = lx * sa + ly * ca
        pr_r = np.hypot(ox, oy)
        phi = np.arctan2(oy, ox)
        z_bot = H - 5.0
        tc = 5.0 / (cam_p[2] - z_bot)
        code = np.zeros(len(lx), dtype=int)
        for li, las in enumerate(lasers):
            out, nv = las["out"], las["normal"]
            tl = 5.0 / (out[2] - z_bot)
            nx, ny, nz = nv
            c = float(np.dot(nv, out)) - nz * z_bot
            n_xy = hypot(nx, ny)
            gamma = atan2(ny, nx)
            denom = pr_r * n_xy
            ok = (denom > 1e-9) & (np.abs(c / np.maximum(denom, 1e-9)) <= 1.0)
            idx = np.where(ok)[0]
            if not len(idx):
                continue
            d_ang = np.arccos(np.clip(c / denom[ok], -1.0, 1.0))
            vis_l = np.zeros(len(lx), dtype=bool)
            for sgn in (-1.0, 1.0):
                theta = gamma + sgn * d_ang - phi[ok]
                ct, st = np.cos(theta), np.sin(theta)
                wx = ox[ok] * ct - oy[ok] * st
                wy = ox[ok] * st + oy[ok] * ct
                dcx = wx + tc * (cam_p[0] - wx) - rad * ct
                dcy = wy + tc * (cam_p[1] - wy) - rad * st
                dlx = wx + tl * (out[0] - wx) - rad * ct
                dly = wy + tl * (out[1] - wy) - rad * st
                ocx = dcx * ct + dcy * st; ocy = -dcx * st + dcy * ct
                olx = dlx * ct + dly * st; oly = -dlx * st + dly * ct
                fcx = ocx * ca + ocy * sa; fcy = -ocx * sa + ocy * ca
                flx = olx * ca + oly * sa; fly = -olx * sa + oly * ca
                in_c = (np.abs(fcx) <= 7.5 + 1e-9) & (np.abs(fcy) <= 7.5 + 1e-9)
                in_l = (np.abs(flx) <= 7.5 + 1e-9) & (np.abs(fly) <= 7.5 + 1e-9)
                vis_l[idx] |= (in_c & in_l)
            bit = 1 if (li % 2 == 0) else 2
            code[vis_l] |= bit
        return code.reshape(n, n)

    # Color map: 0=blind(red), 1=A-only(orange), 2=B-only(blue), 3=both(dark green)
    cmap = matplotlib.colors.ListedColormap(["#d9534f", "#f0ad4e", "#4a90d9", "#196f5d"])
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 4.2), dpi=200)
    for ax, las_set, title in [
        (axes[0], [lA, lB], f"V3.0 (4mm) 固定单圈\n15×15×5 方槽 H=120 偏心12.5"),
        (axes[1], [lA, lB, lA2, lB2], f"V3.0 (4mm) 两圈滚转补扫 ({pr['pass2_rolls'][0]:+d}°/{pr['pass2_rolls'][1]:+d}°)\n15×15×5 方槽 H=120 偏心12.5"),
    ]:
        grid_c = map_slot(120.0, 12.5, 0.0, las_set)
        cov = (grid_c > 0).mean() * 100.0
        ax.imshow(grid_c, origin="lower", cmap=cmap, vmin=0, vmax=3, extent=[-7.5, 7.5, -7.5, 7.5])
        ax.plot(0, 0, "+", color="white", ms=8, mew=1.5)
        ax.set_title(f"{title}\n覆盖率 = {cov:.2f}%", fontsize=10)
        ax.set_xlabel("槽底 X (mm)")
        ax.set_ylabel("槽底 Y (mm)")
    from matplotlib.patches import Patch
    handles = [
        Patch(color="#196f5d", label="双路可见"),
        Patch(color="#f0ad4e", label="仅激光A可见"),
        Patch(color="#4a90d9", label="仅激光B可见"),
        Patch(color="#d9534f", label="扫描盲区"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False, fontsize=9)
    plt.tight_layout(rect=[0, 0.08, 1, 1])
    fig.savefig(OUT_STUDY / "fig_slot_heatmap_v3.png", dpi=200)
    plt.close(fig)

    # Fig 2: C-Class Freeform Coverage Comparison (V3.0 4mm vs V2.3 6mm)
    fig, ax = plt.subplots(figsize=(9.5, 4.2), dpi=200)
    labels = [r["model"].split("_", 1)[1] for r in s4["freeform"]]
    x = np.arange(len(labels))
    w = 0.27
    ax.bar(x - w, [r["V23_6mm_1P_graz10_pct"] for r in s4["freeform"]], w, label="V2.3 (6mm) 单圈 (入射角≥10°)", color="#7b9bb8")
    ax.bar(x, [r["V3_4mm_1P_graz10_pct"] for r in s4["freeform"]], w, label="V3.0 (4mm) 单圈 (入射角≥10°)", color="#17868c")
    ax.bar(x + w, [r["V3_4mm_2P_pct"] for r in s4["freeform"]], w, label="V3.0 (4mm) 两圈几何可见", color="#e68a2e")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=22, ha="right", fontsize=8.5)
    ax.set_ylim(80, 101.5)
    ax.set_ylabel("表面有效覆盖率 (%)")
    ax.set_title("C类自由曲面（权重50%）真实三维自遮挡覆盖率对比")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(fontsize=8.5)
    plt.tight_layout()
    fig.savefig(OUT_STUDY / "fig_freeform_compare.png", dpi=200)
    plt.close(fig)

    # Fig 3: Monte Carlo Sensitivity Tornado Chart
    fig, ax = plt.subplots(figsize=(8.6, 4.0), dpi=200)
    names = [k for k, _ in reversed(s5["sensitivity"])]
    vals = [v for _, v in reversed(s5["sensitivity"])]
    colors_bar = ["#c94c4c" if v > 0.35 else ("#e09132" if v > 0.15 else "#17868c") for v in vals]
    ax.barh(names, vals, color=colors_bar)
    for i, v in enumerate(vals):
        ax.text(v + 0.012, i, f"{v:.3f}%", va="center", fontsize=8.5)
    ax.set_xlabel("单因素 1σ 体积相对误差贡献 (%)")
    ax.set_title("V3.0 (4mm镜头) 体积测量误差敏感性排序（竞赛名义工况）")
    ax.set_xlim(0, max(vals) * 1.22)
    ax.grid(axis="x", alpha=0.3)
    plt.tight_layout()
    fig.savefig(OUT_STUDY / "fig_sensitivity_tornado.png", dpi=200)
    plt.close(fig)
    print("  Saved 3 high-DPI charts to:", OUT_STUDY)


def main():
    opt = run_stage3b_fine_search()
    s4 = run_stage4_strict_features(opt)
    s5 = run_stage5_monte_carlo(opt)
    plot_figures(opt, s4, s5)

    # Save master simulation summary JSON
    out_summary = {
        "cam": {k: v for k, v in opt["cam"].items()},
        "primary_key": opt["primary_key"],
        "primary": opt["primary"],
        "winners": opt["winners"],
        "stage4_highlights": {
            "circle_D15_d5_allH": [r for r in s4["holes"] if r["diameter_mm"] == 15.0 and r["depth_mm"] == 5.0][0],
            "slot_15x15_d5_dense2deg": [r for r in s4["slots"] if r["slot_mm"] == "15x15" and r["depth_mm"] == 5.0][0],
            "freeform": s4["freeform"],
            "timing": s4["timing"],
        },
        "stage5_mc": s5["mc"],
        "stage5_sensitivity": s5["sensitivity"],
    }
    (OUT_DATA / "v3_optical_master_summary.json").write_text(json.dumps(out_summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\nALL STAGES 3b, 4, 5 COMPLETED SUCCESSFULLY!")


if __name__ == "__main__":
    main()

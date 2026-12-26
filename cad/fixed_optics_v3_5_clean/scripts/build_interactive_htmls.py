# -*- coding: utf-8 -*-
"""
Stage 9: Generate 100% offline, zero-CDN interactive HTML tools:
1. 03_交互式光学仿真HTML/V35_optical_sim.html
   - Real-time geometric simulation of V2.2 (6mm), V2.3 (6mm mixed2), and V3.5 (4mm Landscape)
   - Full interactive sliders: height, diameter/width, depth, eccentricity, slot angle, focal length,
     camera R/Z, laser R/Z, 2-pass roll angles, turntable angle, scan step
   - Real-time 2D blind-hole/slot heatmap + sidewall grazing plot + 3D frustum/laser-plane interactive canvas
2. 14_整机交互三维预览HTML/V35_3D_Viewer.html
   - Real-time offline interactive 3D viewer embedding actual decimated SolidWorks STL meshes from V3.5
   - Drag to orbit, wheel to zoom, turntable 0..360 deg slider, toggle cover / target / frustum / laser planes
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from layout import cfg, items, layout, rotmat, spec
from verify_sightlines_and_mass import load_stl_triangles, transform_tris


def current_metrics():
    val=json.loads((ROOT/"evidence"/"final_validation_v3.json").read_text(encoding="utf8"))
    return val["solidworks_full_bbox_mm"], val["mass_budget"]["total_mass_kg"]


def build_optical_sim_html():
    bounds, mass=current_metrics()
    master = json.loads((ROOT / "02_光学仿真原始数据" / "v3_optical_master_summary.json").read_text(encoding="utf-8"))
    pr=master["primary"]
    camera=master["cam"]
    preset=json.dumps(dict(f=camera["f_mm"],cR=camera["R"],cZ=camera["Z"],rA=round(pr["rA"],4),
                          rB=round(pr["rB"],4),zL=pr["zA"],azA=pr["azA"],azB=pr["azB"],
                          rollCam=camera["roll_deg"],pup=camera["pupil_fwd"],
                          r2A=pr["pass2_rolls"][0],r2B=pr["pass2_rolls"][1]))
    ff_json = json.dumps(master["stage4_highlights"]["freeform"], ensure_ascii=False)
    mc_json = json.dumps(master["stage5_mc"], ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>V3.5 (4mm镜头) 交互式光学仿真与遮挡分析</title>
<style>
  :root {{ --bg:#0f172a; --card:#1e293b; --line:#334155; --text:#f1f5f9; --muted:#94a3b8; --accent:#22d3ee; --green:#10b981; --orange:#f59e0b; --blue:#3b82f6; --red:#ef4444; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:"Microsoft YaHei","Segoe UI",sans-serif; background:var(--bg); color:var(--text); font-size:13px; }}
  header {{ padding:14px 22px; background:#0b1220; border-bottom:1px solid var(--line); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; }}
  header h1 {{ margin:0; font-size:18px; color:#fff; }}
  header .sub {{ color:var(--muted); font-size:12px; }}
  .nav a {{ color:var(--accent); text-decoration:none; border:1px solid var(--accent); padding:5px 11px; border-radius:6px; font-size:12px; }}
  .wrap {{ display:grid; grid-template-columns:340px 1fr; gap:14px; padding:14px 18px; max-width:1620px; margin:0 auto; }}
  .panel {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px; }}
  .panel h2 {{ margin:0 0 10px 0; font-size:14px; color:var(--accent); border-bottom:1px solid var(--line); padding-bottom:6px; }}
  .ctrl {{ margin-bottom:9px; }}
  .ctrl label {{ display:flex; justify-content:space-between; color:#cbd5e1; margin-bottom:2px; font-size:12px; }}
  .ctrl input[type=range] {{ width:100%; accent-color:var(--accent); }}
  .ctrl select {{ width:100%; background:#0f172a; color:#fff; border:1px solid var(--line); border-radius:5px; padding:5px; }}
  .presets {{ display:flex; gap:6px; flex-wrap:wrap; margin-bottom:10px; }}
  .presets button {{ flex:1; min-width:86px; background:#0f172a; color:#e2e8f0; border:1px solid var(--line); border-radius:6px; padding:6px 8px; cursor:pointer; font-size:12px; }}
  .presets button.active, .presets button:hover {{ border-color:var(--accent); color:var(--accent); background:#0c2334; }}
  .grid-main {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:14px; }}
  .kpi {{ background:#0f172a; border:1px solid var(--line); border-radius:8px; padding:10px 12px; }}
  .kpi .k {{ color:var(--muted); font-size:11px; }}
  .kpi .v {{ font-size:19px; font-weight:700; margin-top:3px; color:#fff; }}
  .kpi .v.ok {{ color:var(--green); }} .kpi .v.warn {{ color:var(--orange); }} .kpi .v.bad {{ color:var(--red); }}
  canvas {{ width:100%; background:#0b1220; border-radius:8px; border:1px solid var(--line); display:block; }}
  .legend {{ display:flex; gap:14px; flex-wrap:wrap; margin-top:8px; font-size:12px; color:#cbd5e1; }}
  .dot {{ display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:5px; vertical-align:middle; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; margin-top:6px; }}
  th, td {{ border-bottom:1px solid var(--line); padding:6px 8px; text-align:right; }}
  th:first-child, td:first-child {{ text-align:left; }}
  th {{ color:var(--muted); font-weight:600; }}
  .span2 {{ grid-column:1 / -1; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>全国大学生光电设计竞赛赛题二 · V3.5 (4mm镜头) 交互式光学仿真平台</h1>
    <div class="sub">完全离线实时几何求解 · 对照 V2.2 (6mm) / V2.3 (6mm mixed2) / V3.5 (4mm 横装对称双激光)</div>
  </div>
  <div class="nav"><a href="../14_整机交互三维预览HTML/V35_3D_Viewer.html">打开整机交互3D预览 →</a></div>
</header>

<div class="wrap">
  <div class="panel">
    <h2>方案预设与核心光学参数</h2>
    <div class="presets">
      <button id="btnV3" class="active" onclick="applyPreset('v3')">V3.5 (4mm)</button>
      <button id="btnV23" onclick="applyPreset('v23')">V2.3 (6mm mixed2)</button>
      <button id="btnV22" onclick="applyPreset('v22')">V2.2 (6mm 原版)</button>
    </div>
    <div class="ctrl"><label>特征类型</label>
      <select id="featType" onchange="recompute()">
        <option value="1">15×15 直壁方槽 (最严苛工况)</option>
        <option value="0">Ø15 圆形盲孔</option>
      </select>
    </div>
    <div class="ctrl"><label>扫描模式</label>
      <select id="passMode" onchange="recompute()">
        <option value="1">固定单圈扫描</option>
        <option value="2">双激光滚转两圈补扫</option>
      </select>
    </div>
    <div class="ctrl"><label>目标特征上沿高度 H <span id="vH">120 mm</span></label><input id="sH" type="range" min="10" max="120" step="2" value="120" oninput="recompute()"></div>
    <div class="ctrl"><label>孔径/槽宽 W <span id="vW">15 mm</span></label><input id="sW" type="range" min="15" max="30" step="1" value="15" oninput="recompute()"></div>
    <div class="ctrl"><label>孔深/槽深 d <span id="vD">5 mm</span></label><input id="sD" type="range" min="1" max="5" step="0.5" value="5" oninput="recompute()"></div>
    <div class="ctrl"><label>中心偏心距 r <span id="vEcc">12.5 mm</span></label><input id="sEcc" type="range" min="0" max="74" step="0.5" value="12.5" oninput="recompute()"></div>
    <div class="ctrl"><label>方槽方位角 φ <span id="vAz">0°</span></label><input id="sAz" type="range" min="0" max="90" step="1" value="0" oninput="recompute()"></div>

    <h2>相机与双激光器可调参数</h2>
    <div class="ctrl"><label>镜头焦距 f <span id="vF">4.0 mm</span></label><input id="sF" type="range" min="3.6" max="8.0" step="0.001" value="{camera['f_mm']}" oninput="recompute()"></div>
    <div class="ctrl"><label>相机水平距 R_cam <span id="vCR">200 mm</span></label><input id="sCR" type="range" min="120" max="300" step="2" value="200" oninput="recompute()"></div>
    <div class="ctrl"><label>相机高度 Z_cam <span id="vCZ">315 mm</span></label><input id="sCZ" type="range" min="200" max="350" step="2" value="315" oninput="recompute()"></div>
    <div class="ctrl"><label>激光A半径 R_A <span id="vRA">116 mm</span></label><input id="sRA" type="range" min="80" max="180" step="1" value="116" oninput="recompute()"></div>
    <div class="ctrl"><label>激光B半径 R_B <span id="vRB">116 mm</span></label><input id="sRB" type="range" min="80" max="180" step="1" value="116" oninput="recompute()"></div>
    <div class="ctrl"><label>激光高度 Z_L <span id="vZL">326 mm</span></label><input id="sZL" type="range" min="200" max="340" step="2" value="326" oninput="recompute()"></div>
    <div class="ctrl"><label>二圈激光A滚转 <span id="vRollA">+19°</span></label><input id="sRollA" type="range" min="-35" max="35" step="1" value="19" oninput="recompute()"></div>
    <div class="ctrl"><label>二圈激光B滚转 <span id="vRollB">-21°</span></label><input id="sRollB" type="range" min="-35" max="35" step="1" value="-21" oninput="recompute()"></div>
    <div class="ctrl"><label>三维视图转台角 θ <span id="vTheta">30°</span></label><input id="sTheta" type="range" min="0" max="360" step="1" value="30" oninput="recompute()"></div>
    <div class="ctrl"><label>离散采样步距</label>
      <select id="stepDeg" onchange="recompute()">
        <option value="0.5">0.5° (720位/圈 · 3件约2.4–3.6分钟)</option>
        <option value="0.25">0.25° (1440位/圈 · 3件约3.2–5.6分钟)</option>
        <option value="1.0">1.0° (360位/圈 · 3件约2.0–2.6分钟)</option>
      </select>
    </div>
  </div>

  <div>
    <div class="kpis">
      <div class="kpi"><div class="k">当前孔/槽底面实时覆盖率</div><div class="v ok" id="kCov">--</div></div>
      <div class="kpi"><div class="k">120³ 最大包络画幅余量</div><div class="v" id="kFov">--</div></div>
      <div class="kpi"><div class="k">120方件外侧壁覆盖 / 最小掠射角</div><div class="v" id="kSide">--</div></div>
      <div class="kpi"><div class="k">物方分辨率 / 三角测距角</div><div class="v" id="kRes">--</div></div>
    </div>

    <div class="grid-main">
      <div class="panel">
        <h2>实时孔底/槽底双路可见性热力图（实际几何求交）</h2>
        <canvas id="cvHeat" width="440" height="440"></canvas>
        <div class="legend">
          <span><i class="dot" style="background:#10b981"></i>双路可见</span>
          <span><i class="dot" style="background:#f59e0b"></i>仅激光A可见</span>
          <span><i class="dot" style="background:#3b82f6"></i>仅激光B可见</span>
          <span><i class="dot" style="background:#ef4444"></i>几何盲区</span>
        </div>
      </div>

      <div class="panel">
        <h2>三维光路、相机视锥、双激光平面与回转包络</h2>
        <canvas id="cv3d" width="440" height="440"></canvas>
        <div class="legend">
          <span><i class="dot" style="background:#38bdf8"></i>相机光轴与视锥</span>
          <span><i class="dot" style="background:#f97316"></i>激光A光平面</span>
          <span><i class="dot" style="background:#a855f7"></i>激光B光平面</span>
          <span><i class="dot" style="background:#94a3b8"></i>Ø169.7×120 回转包络</span>
        </div>
      </div>

      <div class="panel">
        <h2>120×120 方件外侧壁有效入射角分布</h2>
        <canvas id="cvSide" width="440" height="220"></canvas>
      </div>

      <div class="panel">
        <h2>方案综合对比（400标准工况 + 整机指标）</h2>
        <table>
          <thead><tr><th>方案</th><th>焦距</th><th>圆孔最低</th><th>方槽最低</th><th>侧壁掠射角</th><th>整机高/重</th></tr></thead>
          <tbody>
            <tr><td>V2.2 原版</td><td>6mm</td><td>94.93%</td><td>89.47%</td><td>+3.79°</td><td>497.5mm / 8.74kg</td></tr>
            <tr><td>V2.3 mixed2</td><td>6mm</td><td>99.08%</td><td>96.32%</td><td>+0.86°</td><td>497.5mm / ~8.9kg</td></tr>
            <tr style="color:#22d3ee;font-weight:700"><td>V3.5 零CNC全打印 单圈</td><td>4mm</td><td>99.05%</td><td>96.19%</td><td>+3.04°</td><td>{bounds[2]:g}mm / {mass:.3f}kg (预算)</td></tr>
            <tr style="color:#10b981;font-weight:700"><td>V3.5 零CNC全打印 两圈</td><td>4mm</td><td>99.20%</td><td>96.63%+</td><td>+3.04°</td><td>{bounds[2]:g}mm / {mass:.3f}kg (预算)</td></tr>
          </tbody>
        </table>
      </div>

      <div class="panel span2">
        <h2>C类自由曲面（权重50%）真实三维自遮挡覆盖率 & 蒙特卡洛体积误差</h2>
        <div style="display:grid;grid-template-columns:1.3fr 1fr;gap:16px;">
          <table id="tblFF"><thead><tr><th>C类自由曲面模型</th><th>最大坡角</th><th>V3.5 4mm 单圈</th><th>V3.5 (入射≥10°)</th><th>V2.3 6mm 单圈</th></tr></thead><tbody></tbody></table>
          <table id="tblMC"><thead><tr><th>系统</th><th>标定工况档位</th><th>均值体积误差</th><th>P50</th><th>P95</th></tr></thead><tbody></tbody></table>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const FF_DATA = {ff_json};
const MC_DATA = {mc_json};
const PRESETS = {{
  v3: {preset},
  v23: {{ f:6.0, cR:276, cZ:330, rA:100, rB:120, zL:318, azA:-50, azB:40, rollCam:90, pup:30, r2A:19,  r2B:-21 }},
  v22: {{ f:6.0, cR:276, cZ:330, rA:165, rB:120, zL:270, azA:-60, azB:40, rollCam:90, pup:30, r2A:6,   r2B:-24 }}
}};
let curPreset = 'v3';

function fillTables() {{
  const tb1 = document.querySelector('#tblFF tbody');
  FF_DATA.forEach(r => {{
    tb1.innerHTML += `<tr><td>${{r.model}}</td><td>${{r.max_slope_deg}}°</td><td>${{r.V3_4mm_1P_pct}}%</td><td>${{r.V3_4mm_1P_graz10_pct}}%</td><td>${{r.V23_6mm_1P_pct}}%</td></tr>`;
  }});
  const tb2 = document.querySelector('#tblMC tbody');
  MC_DATA.forEach(r => {{
    tb2.innerHTML += `<tr><td>${{r.system}}</td><td>${{r.tier}}</td><td>${{r.mean_abs_vol_err_pct}}%</td><td>${{r.p50_vol_err_pct}}%</td><td>${{r.p95_vol_err_pct}}%</td></tr>`;
  }});
}}

function applyPreset(id) {{
  curPreset = id;
  document.querySelectorAll('.presets button').forEach(b => b.classList.remove('active'));
  document.getElementById(id==='v3'?'btnV3':id==='v23'?'btnV23':'btnV22').classList.add('active');
  const p = PRESETS[id];
  document.getElementById('sF').value = p.f;
  document.getElementById('sCR').value = p.cR;
  document.getElementById('sCZ').value = p.cZ;
  document.getElementById('sRA').value = p.rA;
  document.getElementById('sRB').value = p.rB;
  document.getElementById('sZL').value = p.zL;
  document.getElementById('sRollA').value = p.r2A;
  document.getElementById('sRollB').value = p.r2B;
  recompute();
}}

function dot(a,b){{ return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]; }}
function cross(a,b){{ return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]; }}
function norm(a){{ const l=Math.hypot(a[0],a[1],a[2])||1; return [a[0]/l,a[1]/l,a[2]/l]; }}

function makeLaser(R, Z, azDeg, rollDeg) {{
  const a = azDeg*Math.PI/180, p = Math.atan2(Z-60, R);
  const pos = [R*Math.cos(a), R*Math.sin(a), Z];
  const hi = [-Math.cos(a), -Math.sin(a), 0];
  const fwd = norm([Math.cos(p)*hi[0], Math.cos(p)*hi[1], -Math.sin(p)]);
  const n0 = [-Math.sin(a), Math.cos(a), 0];
  const r = rollDeg*Math.PI/180, c=Math.cos(r), s=Math.sin(r), kn=cross(fwd,n0), d=dot(fwd,n0);
  const n = norm([n0[0]*c+kn[0]*s+fwd[0]*d*(1-c), n0[1]*c+kn[1]*s+fwd[1]*d*(1-c), n0[2]*c+kn[2]*s+fwd[2]*d*(1-c)]);
  const out = [pos[0]+20*fwd[0], pos[1]+20*fwd[1], pos[2]+20*fwd[2]];
  return {{pos, out, fwd, n}};
}}

function recompute() {{
  const P = PRESETS[curPreset];
  const typ = +document.getElementById('featType').value;
  const passMode = +document.getElementById('passMode').value;
  const H = +document.getElementById('sH').value;
  const W = +document.getElementById('sW').value;
  const D = +document.getElementById('sD').value;
  const ecc = +document.getElementById('sEcc').value;
  const az = +document.getElementById('sAz').value;
  const f = +document.getElementById('sF').value;
  const cR = +document.getElementById('sCR').value;
  const cZ = +document.getElementById('sCZ').value;
  const rA = +document.getElementById('sRA').value;
  const rB = +document.getElementById('sRB').value;
  const zL = +document.getElementById('sZL').value;
  const r2A = +document.getElementById('sRollA').value;
  const r2B = +document.getElementById('sRollB').value;
  const theta3d = +document.getElementById('sTheta').value;

  document.getElementById('vH').textContent = H + ' mm';
  document.getElementById('vW').textContent = W + ' mm';
  document.getElementById('vD').textContent = D + ' mm';
  document.getElementById('vEcc').textContent = ecc + ' mm';
  document.getElementById('vAz').textContent = az + '°';
  document.getElementById('vF').textContent = f.toFixed(3) + ' mm';
  document.getElementById('vCR').textContent = cR + ' mm';
  document.getElementById('vCZ').textContent = cZ + ' mm';
  document.getElementById('vRA').textContent = rA + ' mm';
  document.getElementById('vRB').textContent = rB + ' mm';
  document.getElementById('vZL').textContent = zL + ' mm';
  document.getElementById('vRollA').textContent = (r2A>=0?'+':'')+r2A+'°';
  document.getElementById('vRollB').textContent = (r2B>=0?'+':'')+r2B+'°';
  document.getElementById('vTheta').textContent = theta3d + '°';

  const camPos = [cR, 0, cZ];
  const camFwd = norm([-cR, 0, 60 - cZ]);
  const camP = [camPos[0]+P.pup*camFwd[0], camPos[1]+P.pup*camFwd[1], camPos[2]+P.pup*camFwd[2]];
  const lasers = [makeLaser(rA, zL, P.azA, 0), makeLaser(rB, zL, P.azB, 0)];
  if (passMode === 2) {{
    lasers.push(makeLaser(rA, zL, P.azA, r2A), makeLaser(rB, zL, P.azB, r2B));
  }}

  // 1. FOV margin for R=84.853, Z in [0,120]
  const right0 = norm(cross(camFwd, [0,0,1]));
  const down0 = norm(cross(camFwd, right0));
  const rr = P.rollCam*Math.PI/180;
  const right = [Math.cos(rr)*right0[0]+Math.sin(rr)*down0[0], Math.cos(rr)*right0[1]+Math.sin(rr)*down0[1], Math.cos(rr)*right0[2]+Math.sin(rr)*down0[2]];
  const down  = [-Math.sin(rr)*right0[0]+Math.cos(rr)*down0[0], -Math.sin(rr)*right0[1]+Math.cos(rr)*down0[1], -Math.sin(rr)*right0[2]+Math.cos(rr)*down0[2]];
  let maxU=0, maxV=0;
  for (let i=0;i<72;i++) {{
    const a=i*2*Math.PI/72;
    for (const z of [0,120]) {{
      const rel=[84.853*Math.cos(a)-camP[0], 84.853*Math.sin(a)-camP[1], z-camP[2]];
      const zc=dot(rel,camFwd);
      maxU=Math.max(maxU, Math.abs(f*dot(rel,right)/zc/0.00345)/720);
      maxV=Math.max(maxV, Math.abs(f*dot(rel,down)/zc/0.00345)/540);
    }}
  }}
  const fovMargin = (1 - Math.max(maxU, maxV))*100;
  const centerD = Math.hypot(camP[0], camP[1], camP[2]-60);
  const mmPx = 0.00345 * centerD / f;
  const vCent = norm([-camP[0], -camP[1], 60-camP[2]]);
  const triA = Math.asin(Math.min(1, Math.abs(dot(vCent, lasers[0].n))))*180/Math.PI;
  const triB = Math.asin(Math.min(1, Math.abs(dot(vCent, lasers[1].n))))*180/Math.PI;

  // 2. Heatmap 61x61 exact two-way visibility
  const N = 61, half = W/2, zBot = H - D;
  const ca = Math.cos(az*Math.PI/180), sa = Math.sin(az*Math.PI/180);
  const tc = D / (camP[2] - zBot);
  const cv = document.getElementById('cvHeat'), ctx = cv.getContext('2d');
  ctx.clearRect(0,0,cv.width,cv.height);
  const pad=24, size=cv.width-2*pad, cell=size/N;
  let totalPts=0, visPts=0;
  const cols = ['#ef4444','#f59e0b','#3b82f6','#10b981'];
  for (let iy=0; iy<N; iy++) {{
    const ly = -half + (iy+0.5)*W/N;
    for (let ix=0; ix<N; ix++) {{
      const lx = -half + (ix+0.5)*W/N;
      if (typ===0 && lx*lx+ly*ly > half*half+1e-6) continue;
      totalPts++;
      const ox = ecc + lx*ca - ly*sa, oy = lx*sa + ly*ca;
      const pr = Math.hypot(ox, oy), phi = Math.atan2(oy, ox);
      let bitmask = 0;
      for (let li=0; li<lasers.length; li++) {{
        const L = lasers[li], tl = D/(L.out[2]-zBot);
        if (tc<=0 || tl<=0) continue;
        const c = dot(L.n, L.out) - L.n[2]*zBot;
        const nxy = Math.hypot(L.n[0], L.n[1]), gam = Math.atan2(L.n[1], L.n[0]);
        let hit = false;
        if (pr*nxy > 1e-6) {{
          const rhs = c/(pr*nxy);
          if (Math.abs(rhs)<=1) {{
            const da = Math.acos(Math.max(-1,Math.min(1,rhs)));
            for (const sgn of [-1, 1]) {{
              const th = gam + sgn*da - phi, ct=Math.cos(th), st=Math.sin(th);
              const wx = ox*ct - oy*st, wy = ox*st + oy*ct;
              const dcx = wx + tc*(camP[0]-wx) - ecc*ct, dcy = wy + tc*(camP[1]-wy) - ecc*st;
              const dlx = wx + tl*(L.out[0]-wx) - ecc*ct, dly = wy + tl*(L.out[1]-wy) - ecc*st;
              const ocx = dcx*ct + dcy*st, ocy = -dcx*st + dcy*ct;
              const olx = dlx*ct + dly*st, oly = -dlx*st + dly*ct;
              const fcx = ocx*ca + ocy*sa, fcy = -ocx*sa + ocy*ca;
              const flx = olx*ca + oly*sa, fly = -olx*sa + oly*ca;
              const okC = typ===0 ? (fcx*fcx+fcy*fcy<=half*half) : (Math.abs(fcx)<=half && Math.abs(fcy)<=half);
              const okL = typ===0 ? (flx*flx+fly*fly<=half*half) : (Math.abs(flx)<=half && Math.abs(fly)<=half);
              if (okC && okL) {{ hit=true; break; }}
            }}
          }}
        }} else if (Math.abs(c)<1e-4) hit = true;
        if (hit) bitmask |= ((li%2===0)?1:2);
      }}
      if (bitmask>0) visPts++;
      ctx.fillStyle = cols[bitmask];
      ctx.fillRect(pad + ix*cell, pad + (N-1-iy)*cell, Math.ceil(cell), Math.ceil(cell));
    }}
  }}
  ctx.strokeStyle='#fff'; ctx.lineWidth=1.5;
  ctx.beginPath(); ctx.moveTo(cv.width/2-8,cv.height/2); ctx.lineTo(cv.width/2+8,cv.height/2);
  ctx.moveTo(cv.width/2,cv.height/2-8); ctx.lineTo(cv.width/2,cv.height/2+8); ctx.stroke();

  const covPct = visPts/totalPts*100;
  document.getElementById('kCov').textContent = covPct.toFixed(2) + '%';
  document.getElementById('kCov').className = 'v ' + (covPct>=98?'ok':covPct>=94?'warn':'bad');
  document.getElementById('kFov').textContent = (fovMargin>=0?'+':'')+fovMargin.toFixed(1)+'%';
  document.getElementById('kFov').className = 'v ' + (fovMargin>=5?'ok':fovMargin>=0?'warn':'bad');
  document.getElementById('kRes').textContent = `${{mmPx.toFixed(3)}} mm/px · ${{triA.toFixed(1)}}°/${{triB.toFixed(1)}}°`;

  // 3. Sidewall 120x120 grazing angle curve
  const nS = 121, sideAngs = [];
  let sVis = 0, minG = 90;
  for (let i=0;i<nS;i++) {{
    const y = -60 + 120*i/(nS-1), x = 60, pr = Math.hypot(x,y), phi = Math.atan2(y,x);
    let best = -90;
    for (let li=0;li<2;li++) {{
      const L = lasers[li], c = dot(L.n, L.out), nxy = Math.hypot(L.n[0],L.n[1]), gam = Math.atan2(L.n[1],L.n[0]);
      const rhs = c/(pr*nxy);
      if (Math.abs(rhs)>1) continue;
      const da = Math.acos(Math.max(-1,Math.min(1,rhs)));
      for (const sgn of [-1,1]) {{
        const th = gam + sgn*da - phi, ct=Math.cos(th), st=Math.sin(th);
        const wx = x*ct - y*st, wy = x*st + y*ct;
        const vl = norm([L.out[0]-wx, L.out[1]-wy, L.out[2]]), vc = norm([camP[0]-wx, camP[1]-wy, camP[2]]);
        const dl = vl[0]*ct + vl[1]*st, dc = vc[0]*ct + vc[1]*st;
        const a = Math.min(Math.asin(Math.max(-1,Math.min(1,dl))), Math.asin(Math.max(-1,Math.min(1,dc))))*180/Math.PI;
        if (a > best) best = a;
      }}
    }}
    sideAngs.push(best);
    if (best > 0) sVis++;
    if (best < minG) minG = best;
  }}
  const sPct = sVis/nS*100;
  document.getElementById('kSide').textContent = `${{sPct.toFixed(1)}}% / ${{minG>=0?'+':''}}${{minG.toFixed(2)}}°`;
  document.getElementById('kSide').className = 'v ' + (minG>=2.5?'ok':minG>0?'warn':'bad');

  // Draw sidewall plot
  const cs = document.getElementById('cvSide'), xs = cs.getContext('2d');
  xs.clearRect(0,0,cs.width,cs.height);
  const sp=34, sw=cs.width-sp-14, sh=cs.height-44;
  xs.strokeStyle='#334155'; xs.beginPath();
  for (const gv of [0,10,20,30]) {{
    const gy = 14 + sh*(1 - (gv+5)/40);
    xs.moveTo(sp,gy); xs.lineTo(sp+sw,gy);
    xs.fillStyle='#94a3b8'; xs.fillText(gv+'°', 6, gy+4);
  }}
  xs.stroke();
  xs.strokeStyle='#22d3ee'; xs.lineWidth=2; xs.beginPath();
  sideAngs.forEach((a,i) => {{
    const px = sp + sw*i/(nS-1), py = 14 + sh*(1 - (Math.max(-5,Math.min(35,a))+5)/40);
    if (i===0) xs.moveTo(px,py); else xs.lineTo(px,py);
  }});
  xs.stroke();

  // 4. Interactive 3D Isometric Geometry Plot
  draw3D(camPos, camP, lasers, theta3d);
}}

function draw3D(camPos, camP, lasers, thetaDeg) {{
  const cv = document.getElementById('cv3d'), ctx = cv.getContext('2d');
  ctx.clearRect(0,0,cv.width,cv.height);
  const yaw = (-35 + thetaDeg*0.25)*Math.PI/180, pitch = 28*Math.PI/180;
  const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch);
  function proj(pt) {{
    const x = pt[0]*cy - pt[1]*sy;
    const y = pt[0]*sy + pt[1]*cy;
    const z = pt[2] - 110;
    const yp = y*sp - z*cp;
    const sc = 0.88;
    return [cv.width/2 + x*sc, cv.height/2 + yp*sc];
  }}
  function seg(a,b,col,w=1.5,dash=[]) {{
    const p1=proj(a), p2=proj(b);
    ctx.save(); ctx.strokeStyle=col; ctx.lineWidth=w; ctx.setLineDash(dash);
    ctx.beginPath(); ctx.moveTo(p1[0],p1[1]); ctx.lineTo(p2[0],p2[1]); ctx.stroke(); ctx.restore();
  }}
  // Turntable circle R=95 and target cylinder R=84.853 H=120
  for (const [R,z,col] of [[95,0,'#475569'],[84.853,0,'#94a3b8'],[84.853,120,'#94a3b8']]) {{
    ctx.strokeStyle=col; ctx.lineWidth=1.2; ctx.beginPath();
    for (let i=0;i<=60;i++) {{
      const a=i*2*Math.PI/60, p=proj([R*Math.cos(a),R*Math.sin(a),z]);
      if(i===0) ctx.moveTo(p[0],p[1]); else ctx.lineTo(p[0],p[1]);
    }} ctx.stroke();
  }}
  // Rotating 120x120 cube
  const th = thetaDeg*Math.PI/180, ct=Math.cos(th), st=Math.sin(th);
  const corners = [[-60,-60],[60,-60],[60,60],[-60,60]].map(([x,y])=>[x*ct-y*st, x*st+y*ct]);
  for (let i=0;i<4;i++) {{
    const a=corners[i], b=corners[(i+1)%4];
    seg([a[0],a[1],0],[b[0],b[1],0],'#22d3ee',1.4);
    seg([a[0],a[1],120],[b[0],b[1],120],'#22d3ee',1.4);
    seg([a[0],a[1],0],[a[0],a[1],120],'#22d3ee',1.1);
  }}
  // Camera & frustum rays
  seg(camPos, [0,0,60], '#38bdf8', 2.2);
  for (const [rx,ry,rz] of [[85,0,0],[-85,0,0],[0,85,120],[0,-85,120]]) seg(camP, [rx,ry,rz], 'rgba(56,189,248,0.35)', 1, [4,4]);
  // Dual lasers & planes
  const lcols = ['#f97316','#a855f7'];
  for (let i=0;i<2;i++) {{
    const L = lasers[i];
    seg(L.pos, [0,0,60], lcols[i], 2.2);
    const e = norm(cross(L.n, [0,0,1]));
    for (const s of [-85, 85]) seg(L.out, [e[0]*s, e[1]*s, 0], lcols[i], 1, [3,3]);
  }}
  // Nodes
  for (const [pt,lbl,col] of [[camPos,'CAM','#38bdf8'],[lasers[0].pos,'Laser A','#f97316'],[lasers[1].pos,'Laser B','#a855f7']]) {{
    const p=proj(pt); ctx.fillStyle=col; ctx.beginPath(); ctx.arc(p[0],p[1],5,0,7); ctx.fill();
    ctx.fillStyle='#fff'; ctx.font='11px sans-serif'; ctx.fillText(lbl, p[0]+7, p[1]+4);
  }}
}}

fillTables();
applyPreset('v3');
</script>
</body>
</html>"""
    out_path = ROOT / "03_交互式光学仿真HTML" / "V35_optical_sim.html"
    out_path.write_text(html, encoding="utf-8")
    print("Generated offline interactive optical simulator:", out_path, f"({out_path.stat().st_size/1024:.1f} KB)")


def build_3d_viewer_html():
    """Build a 100% offline, zero-CDN interactive 3D CAD viewer using actual decimated SolidWorks V3.5 STL geometry."""
    # Select representative structural/optical/rotor/cover components for snappy real-time 60fps Canvas 3D rendering
    bounds,mass=current_metrics()
    key_colors = {
        "G01_Right": ("rgba(71,99,123,0.22)", "cover"),
        "G10_Knob": ("#d6a85c","cover"), "P12_Corner": ("#78bcca","cover"),
        "A08_Riser": ("#0d9488","frame"), "G06_Foot": ("#374151","frame"),
        "T17_Collar": ("#d97706","spin"), "T19_Shim": ("#d97706","spin"),
        "T20_Sleeve": ("#d97706","spin"), "T21_Cap": ("#199ccc","drive"),
        "T07_Retainer": ("#0d9488","drive"), "T01_Bearing": ("#94a3b8","drive"),
        "T13_Pin": ("#94a3b8","drive"), "E05_Baffle": ("#147e8c","frame"), "E06_Hood": ("#147e8c","frame"),
        "A01_Base_FL": ("#0f766e", "frame"), "A01_Base_FR": ("#0d9488", "frame"),
        "A01_Base_RL": ("#14b8a6", "frame"), "A01_Base_RR": ("#0f766e", "frame"),
        "A02_Deck_FL": ("#0d9488", "frame"), "A02_Deck_FR": ("#14b8a6", "frame"),
        "A02_Deck_RL": ("#0f766e", "frame"), "A02_Deck_RR": ("#0d9488", "frame"),
        "A07_Splice": ("#f59e0b", "frame"), "A05_2020": ("#94a3b8", "frame"),
        "A06_Brace_L": ("#0d9488", "frame"), "A06_Brace_R": ("#14b8a6", "frame"), "A03_Standoff": ("#0d9488", "frame"), "A04_Lip": ("#0f766e", "frame"),
        "T04_Table": ("#1e293b", "spin"), "T03_Hub": ("#0d9488", "spin"), "T05_Pulley": ("#94a3b8", "spin"),
        "S14_Axial": ("#94a3b8", "spin"), "S15_Pinch": ("#94a3b8", "spin"),
        "S16_Nut": ("#94a3b8", "spin"), "S09_Table": ("#94a3b8", "spin"),
        "T02_Spindle": ("#cbd5e1", "spin"), "T08_HomeMark": ("#f97316", "spin"),
        "T06_Seat": ("#0d9488", "drive"), "T11_Emm42": ("#334155", "drive"), "T18_Driver": ("#475569", "drive"),
        "T14_Tension": ("#0d9488", "drive"), "T15_Pillar": ("#14b8a6", "drive"), "T16_Belt": ("#1e293b", "drive"),
        "P03_Fork2020_R": ("#0d9488", "optic"), "P03_Fork2020_L": ("#0d9488", "optic"),
        "P01_CamCage": ("#14b8a6", "optic"), "P02_LaserCollar": ("#14b8a6", "optic"),
        "O01_Camera": ("#1e293b", "optic"), "O02_Lens4mm": ("#eab308", "optic"), "O03_USB": ("#334155", "optic"),
        "O04_Laser": ("#dc2626", "optic"), "E03_STM32": ("#15803d", "frame"), "P10_Control": ("#0d9488", "frame"),
        "G01_Side": ("rgba(71,99,123,0.22)", "cover"), "G02_Rear": ("rgba(71,99,123,0.22)", "cover"),
        "G03_Door": ("rgba(56,189,248,0.16)", "cover"), "G04_Roof": ("rgba(71,99,123,0.22)", "cover"),
        "G07_Interlock": ("#ef4444", "cover"),
        "X01_Sweep": ("rgba(251,146,60,0.18)", "envelope"),
    }

    # Build lightweight bounding-box + sampled real STL triangles so file stays ~350KB and renders at 60 FPS offline!
    tris_export = []
    stl_cache = {}
    for it in items:
        k = it["k"]
        if k not in key_colors:
            continue
        col, grp = key_colors[k]
        if k=="S16_Nut" and it["g"]!="spin":
            grp="frame"
        if k not in stl_cache:
            raw_t = load_stl_triangles(ROOT / "stl_all" / f"FX35_{k}.STL")
            # Subsample dense cylindrical STLs cleanly (keep max ~120 triangles per part, preserving large faces!)
            areas = 0.5 * np.linalg.norm(np.cross(raw_t[:, 1] - raw_t[:, 0], raw_t[:, 2] - raw_t[:, 0]), axis=1)
            if len(raw_t) > 90:
                idx = np.argsort(areas)[-90:]
                raw_t = raw_t[idx]
            stl_cache[k] = raw_t
        tw = transform_tris(stl_cache[k], it["pos"], it["rx"], it["ry"], it["rz"])
        # Round to 1 decimal for compact JSON
        for tri in tw:
            tris_export.append([
                grp, col,
                [round(float(tri[0, 0]), 1), round(float(tri[0, 1]), 1), round(float(tri[0, 2]), 1)],
                [round(float(tri[1, 0]), 1), round(float(tri[1, 1]), 1), round(float(tri[1, 2]), 1)],
                [round(float(tri[2, 0]), 1), round(float(tri[2, 1]), 1), round(float(tri[2, 2]), 1)],
            ])

    # Also embed X02_HoleSlotGauge sitting on turntable (toggleable!)
    raw_g = load_stl_triangles(ROOT / "stl_all" / "FX35_X02_HoleSlotGauge.STL")
    areas_g = 0.5 * np.linalg.norm(np.cross(raw_g[:, 1] - raw_g[:, 0], raw_g[:, 2] - raw_g[:, 0]), axis=1)
    if len(raw_g) > 140:
        raw_g = raw_g[np.argsort(areas_g)[-140:]]
    for tri in raw_g:
        tris_export.append([
            "gauge", "#2dd4bf",
            [round(float(tri[0, 0]), 1), round(float(tri[0, 1]), 1), round(float(tri[0, 2]), 1)],
            [round(float(tri[1, 0]), 1), round(float(tri[1, 1]), 1), round(float(tri[1, 2]), 1)],
            [round(float(tri[2, 0]), 1), round(float(tri[2, 1]), 1), round(float(tri[2, 2]), 1)],
        ])

    mesh_json = json.dumps(tris_export, separators=(",", ":"))
    cam_pos = cfg["camera"]
    lasA = cfg["A"]
    lasB = cfg["B"]

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>V3.5 (4mm镜头) 整机交互三维预览</title>
<style>
  body {{ margin:0; background:#0b1220; color:#f1f5f9; font-family:"Microsoft YaHei",sans-serif; overflow:hidden; }}
  #bar {{ position:fixed; top:12px; left:12px; z-index:10; background:rgba(15,23,42,0.92); border:1px solid #334155; border-radius:10px; padding:12px 14px; width:285px; font-size:12px; }}
  #bar h1 {{ margin:0 0 8px 0; font-size:15px; color:#22d3ee; }}
  #bar label {{ display:flex; justify-content:space-between; align-items:center; margin:6px 0; }}
  #bar input[type=range] {{ width:100%; accent-color:#22d3ee; }}
  .btns {{ display:flex; gap:6px; margin-top:8px; flex-wrap:wrap; }}
  .btns button {{ flex:1; background:#1e293b; color:#e2e8f0; border:1px solid #475569; border-radius:6px; padding:5px; cursor:pointer; font-size:11px; }}
  .btns button:hover {{ border-color:#22d3ee; color:#22d3ee; }}
  .link {{ display:block; text-align:center; margin-top:10px; padding:6px; border:1px solid #22d3ee; border-radius:6px; color:#22d3ee; text-decoration:none; }}
  .meta {{ color:#94a3b8; font-size:11px; margin-top:8px; line-height:1.5; }}
  canvas {{ display:block; width:100vw; height:100vh; cursor:grab; }}
</style>
</head>
<body>
<div id="bar">
  <h1>V3.5 光路与结构预览（简化网格）</h1>
  <div>左键拖动旋转 · 滚轮缩放 · 右键平移</div>
  <label>转盘角度 θ <span id="vAng">0°</span></label>
  <input id="sAng" type="range" min="0" max="360" step="1" value="0">
  <label><span>显示封闭遮光罩</span><input id="cCover" type="checkbox"></label>
  <label><span>显示 Ø169.7×120 包络</span><input id="cEnv" type="checkbox"></label>
  <label><span>显示极限孔槽试块 X02</span><input id="cGauge" type="checkbox" checked></label>
  <label><span>显示相机视锥与双激光面</span><input id="cOpt" type="checkbox" checked></label>
  <div class="btns">
    <button onclick="setView(-35,24)">轴测图</button>
    <button onclick="setView(0,5)">正视图</button>
    <button onclick="setView(90,8)">侧视图</button>
    <button onclick="setView(0,88)">俯视图</button>
    <button id="btnPlay" onclick="togglePlay()">自动旋转</button>
  </div>
  <div class="meta">
    封闭尺寸 <b>{bounds[0]:g} × {bounds[1]:g} × {bounds[2]:g} mm</b><br>
    整机质量预算 <b>{mass:.3f} kg</b> (0 CNC件 · SW 0干涉)<br>
    相机 (0, −200, 315)　俯角 51.892°　横装<br>
    对称正交 C+　R116/116　Z326　掠射角 +3.04°
  </div>
  <a class="link" href="V35_Assembly_Animation.html">查看装配工作台与完整网格</a>
  <a class="link" href="../03_交互式光学仿真HTML/V35_optical_sim.html">← 返回交互式光学遮挡仿真</a>
</div>
<canvas id="cv"></canvas>
<script>
const TRIS = {mesh_json};
const CAM = {json.dumps(cam_pos)};
const LASA = {json.dumps(lasA)};
const LASB = {json.dumps(lasB)};

const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
let W=0, H=0, yaw=-35*Math.PI/180, pitch=24*Math.PI/180, zoom=1.45, panX=0, panY=0;
let drag=false, rdrag=false, lx=0, ly=0, playing=false;

function resize(){{ W=cv.width=window.innerWidth; H=cv.height=window.innerHeight; render(); }}
window.addEventListener('resize', resize);
cv.addEventListener('contextmenu', e=>e.preventDefault());
cv.addEventListener('mousedown', e=>{{ drag=e.button===0; rdrag=e.button===2; lx=e.clientX; ly=e.clientY; }});
window.addEventListener('mouseup', ()=>{{ drag=false; rdrag=false; }});
window.addEventListener('mousemove', e=>{{
  if(!drag && !rdrag) return;
  const dx=e.clientX-lx, dy=e.clientY-ly; lx=e.clientX; ly=e.clientY;
  if(drag){{ yaw += dx*0.008; pitch = Math.max(-1.45, Math.min(1.52, pitch + dy*0.008)); }}
  else {{ panX += dx; panY += dy; }}
  render();
}});
cv.addEventListener('wheel', e=>{{ zoom = Math.max(0.4, Math.min(4.5, zoom*(e.deltaY>0?0.92:1.08))); render(); }});
['sAng','cCover','cEnv','cGauge','cOpt'].forEach(id=>document.getElementById(id).addEventListener('input', render));

function setView(yDeg, pDeg){{ yaw=yDeg*Math.PI/180; pitch=pDeg*Math.PI/180; panX=0; panY=0; render(); }}
function togglePlay(){{ playing=!playing; document.getElementById('btnPlay').textContent=playing?'暂停旋转':'自动旋转'; if(playing) tick(); }}
function tick(){{
  if(!playing) return;
  const s=document.getElementById('sAng');
  s.value = ((+s.value)+2)%360;
  render();
  requestAnimationFrame(tick);
}}

function render() {{
  const ang = +document.getElementById('sAng').value;
  document.getElementById('vAng').textContent = ang + '°';
  const showCover = document.getElementById('cCover').checked;
  const showEnv = document.getElementById('cEnv').checked;
  const showGauge = document.getElementById('cGauge').checked;
  const showOpt = document.getElementById('cOpt').checked;

  ctx.clearRect(0,0,W,H);
  const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch);
  const ct=Math.cos(ang*Math.PI/180), st=Math.sin(ang*Math.PI/180);
  const cx0 = W/2 + panX + 90, cy0 = H/2 + panY + 40;

  function xform(p, spin) {{
    let x=p[0], y=p[1], z=p[2]-95;
    if(spin){{ const rx=x*ct-y*st, ry=x*st+y*ct; x=rx; y=ry; }}
    const x1 = x*cy - y*sy;
    const y1 = x*sy + y*cy;
    const y2 = y1*cp - z*sp;
    const z2 = y1*sp + z*cp;
    const persp = 1400 / (1400 - y2);
    return [cx0 + x1*zoom*persp, cy0 - z2*zoom*persp, y2];
  }}

  const list = [];
  for (let i=0;i<TRIS.length;i++) {{
    const t = TRIS[i], g = t[0];
    if(g==='cover' && !showCover) continue;
    if(g==='envelope' && !showEnv) continue;
    if(g==='gauge' && !showGauge) continue;
    const isSpin = (g==='spin' || g==='gauge');
    const p0=xform(t[2],isSpin), p1=xform(t[3],isSpin), p2=xform(t[4],isSpin);
    const depth = (p0[2]+p1[2]+p2[2])/3;
    list.push([depth, t[1], p0, p1, p2, g]);
  }}
  list.sort((a,b)=>a[0]-b[0]);
  for (let i=0;i<list.length;i++) {{
    const [,col,p0,p1,p2,g] = list[i];
    ctx.beginPath(); ctx.moveTo(p0[0],p0[1]); ctx.lineTo(p1[0],p1[1]); ctx.lineTo(p2[0],p2[1]); ctx.closePath();
    ctx.fillStyle = col; ctx.fill();
    ctx.strokeStyle = (g==='cover'||g==='envelope') ? 'rgba(148,163,184,0.22)' : 'rgba(15,23,42,0.35)';
    ctx.lineWidth = 0.6; ctx.stroke();
  }}

  if (showOpt) {{
    function seg(a,b,col,w=2,dash=[]) {{
      const p1=xform(a,false), p2=xform(b,false);
      ctx.save(); ctx.strokeStyle=col; ctx.lineWidth=w; ctx.setLineDash(dash);
      ctx.beginPath(); ctx.moveTo(p1[0],p1[1]); ctx.lineTo(p2[0],p2[1]); ctx.stroke(); ctx.restore();
    }}
    seg(CAM, [0,0,60], '#38bdf8', 2.4);
    for (const q of [[-85,0,0],[85,0,0],[0,85,120],[0,-85,120]]) seg(CAM, q, 'rgba(56,189,248,0.45)', 1.2, [5,4]);
    seg(LASA, [0,0,60], '#f97316', 2.4);
    seg(LASB, [0,0,60], '#a855f7', 2.4);
  }}
}}
resize();
</script>
</body>
</html>"""
    out_path = ROOT / "14_整机交互三维预览HTML" / "V35_3D_Viewer.html"
    out_path.write_text(html, encoding="utf-8")
    print("Generated offline interactive 3D CAD viewer:", out_path, f"({out_path.stat().st_size/1024:.1f} KB)")


if __name__ == "__main__":
    build_optical_sim_html()
    build_3d_viewer_html()


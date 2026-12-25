# -*- coding: utf-8 -*-
"""
Generate a 100% offline, zero-CDN interactive 10-step 3D Assembly Animation HTML
using the actual SolidWorks V3.5 STL geometry & exact assembly transforms.
Output: 14_整机交互三维预览HTML/V35_Assembly_Animation.html
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from layout import items, spec
from verify_sightlines_and_mass import load_stl_triangles, transform_tris


def classify_step(it: dict) -> tuple[int, list[float], str]:
    """Return (step_id 1..10, fly_in_vector_mm [dx,dy,dz], display_color)."""
    k = it["k"]
    pos = it["pos"]
    z = pos[2]

    # Step 1: Front-Right Main Tile (Bearing Seat + Laser B + Hall) + 4 Feet
    if k == "A01_Base_FR":
        return 1, [0, 0, -60], "#0f766e"
    if k == "G06_Foot":
        return 1, [0, 0, -90], "#334155"

    # Step 2: Other 3 Big Base Tiles (FL, RL, RR slide in radially!)
    if k.startswith("A01_Base_"):
        fly_map = {"A01_Base_FL": [-110, 40, 0], "A01_Base_RL": [-60, -110, 0], "A01_Base_RR": [110, -110, 0]}
        return 2, fly_map.get(k, [0, -90, 0]), "#14b8a6"

    # Step 3: 15 Base Splice Straps (drop from above onto base seams!)
    if k == "A07_Splice" and z < -50:
        return 3, [0, 0, 85], "#f59e0b"

    if k in ("T03_Hub", "S09_Table", "S14_Axial", "S15_Pinch", "S16_Nut"):
        return 7, [0,0,135], "#0d9488" if k=="T03_Hub" else "#94a3b8"

    # Step 4: Dual-6001 Bearing Seat + Bearings + Spindle + 72T Pulley + Hub
    if k in ("T06_Seat", "T01_Bearing", "T07_Retainer", "T02_Spindle", "T17_Collar", "T05_Pulley", "T03_Hub"):
        col = {"T06_Seat": "#0d9488", "T03_Hub": "#14b8a6", "T07_Retainer": "#0d9488",
               "T02_Spindle": "#e2e8f0", "T05_Pulley": "#94a3b8", "T01_Bearing": "#cbd5e1", "T17_Collar": "#94a3b8"}[k]
        return 4, [0, 0, 120], col

    # Step 5: 4 Motor Pillars + 6mm Motor Bridge + Emm42 Motor + 16T Pinion + Belt + STM32 + Baffle
    if k in ("T15_Pillar", "T14_Tension", "T11_Emm42", "T18_Driver", "T12_Axis", "T13_Pin", "T16_Belt", "P10_Control", "E03_STM32", "E05_Baffle", "E04_Boot"):
        col = {"T15_Pillar": "#14b8a6", "T14_Tension": "#0d9488", "T11_Emm42": "#334155", "T18_Driver": "#475569",
               "T13_Pin": "#cbd5e1", "T16_Belt": "#1e293b", "P10_Control": "#0d9488", "E03_STM32": "#16a34a",
               "E05_Baffle": "#0f766e", "E04_Boot": "#1e293b", "T12_Axis": "#e2e8f0"}[k]
        return 5, [0, -80, 110], col

    # Step 6: 3x 2020x466 Al Extrusions + 4 Corner Deck Standoffs
    if k in ("A05_2020", "A03_Standoff"):
        col = "#94a3b8" if k == "A05_2020" else "#14b8a6"
        return 6, [0, 0, 180], col

    # Step 7: 7 Deck Tiles + 16 Underside Deck Splices + Hall + Anti-Pinch Lip + Matte-Black Turntable
    if k.startswith("A02_Deck_") or (k == "A07_Splice" and -50 <= z < 100) or k in ("T10_HallClip", "T09_Hall", "A04_Lip", "T04_Table", "T08_HomeMark"):
        if k == "A07_Splice":
            return 7, [0, 0, 95], "#f59e0b"
        if k == "T04_Table":
            return 7, [0, 0, 160], "#1e293b"
        if k == "A04_Lip":
            return 7, [0, 0, 140], "#0f766e"
        if k == "T08_HomeMark":
            return 7, [0, 0, 150], "#f97316"
        if k == "T09_Hall":
            return 7, [0, 0, 120], "#22c55e"
        return 7, [0, 0, 110], "#0d9488"

    # Step 8: Split Top Triangle Brace L/R + 2 Underside Splices
    if k in ("A06_Brace_L", "A06_Brace_R") or (k == "A07_Splice" and z >= 100):
        dx = -70 if k == "A06_Brace_L" else (70 if k == "A06_Brace_R" else 0)
        col = "#f59e0b" if k == "A07_Splice" else "#14b8a6"
        return 8, [dx, 0, 120], col

    # Step 9: 3x Optical Forks + Camera Cage/Camera/4mm Lens/USB + 2x Laser Collars/Jaws/Lasers + Clips
    if k in ("P03_Fork2020_R", "P03_Fork2020_L", "P01_CamCage", "O01_Camera", "O02_Lens4mm", "O03_USB",
             "P02_LaserCollar", "P02_LaserJaw", "O04_Laser", "O05_Wire", "P11_Clip"):
        col = {"O01_Camera": "#1e293b", "O02_Lens4mm": "#eab308", "O03_USB": "#334155",
               "O04_Laser": "#ef4444", "O05_Wire": "#475569"}.get(k, "#2dd4bf")
        return 9, [0, 70, 60], col

    # Step 10: 16 Split PLA Channels + 0.5mm Laser-Safe Al Enclosure + Interlock + Latches
    if k in ("G01_Side", "G02_Rear", "G03_Door", "G04_Roof", "G05_Return", "P12_Corner", "G07_Interlock", "G08_Key", "G09_Support", "G10_Latch"):
        if k == "G03_Door":
            return 10, [0, 140, 0], "rgba(56,189,248,0.20)"
        if k == "G04_Roof":
            return 10, [0, 0, 120], "rgba(71,99,123,0.25)"
        if k == "G01_Side":
            return 10, [110 if pos[0] > 0 else -110, 0, 0], "rgba(71,99,123,0.25)"
        if k == "G02_Rear":
            return 10, [0, -110, 0], "rgba(71,99,123,0.25)"
        if k == "G07_Interlock":
            return 10, [0, 80, 0], "#ef4444"
        return 10, [0, 0, 60], "#0d9488"

    return 0, [0, 0, 0], "#64748b"


STEPS_META = [
    (1, "第 1 步：放平右前主大块底板 A01_Base_FR", "取出 05 盘的 A01_Base_FR（227×209 mm 大整板，一体承载主轴轴承座与激光B立柱），底部贴好 4 个脚垫。", "05 盘 + 4×脚垫"),
    (2, "第 2 步：错缝拼齐其余 3 块大底板（整底盘仅 4 块！）", "把 06 盘的 RL（241×169 mm，一体承载4电机柱+STM32+相机立柱）和 07 盘的 FL/RR 拼齐，前后 X 拼缝错开 130 mm 无弱十字缝，四角脚垫 100% 实板落地！", "06 / 07 盘（整底盘仅 4 块）"),
    (3, "第 3 步：锁紧 11 片黄色底板压片（含 3 片抗皮带拉力桥）", "把 11 片 A07_Splice 跨放底板拼缝，用 22 套 M4×14 锁死；其中 3 片并排跨越主轴与电机之间的皮带拉力缝！", "压片 ×11 + M4×14 ×22"),
    (4, "第 4 步：安装双 6001 轴承座与转盘主轴", "把两颗 6001 轴承压入 04B 或新版 04 盘的 T06_Seat 上下孔位，穿入 Ø12 光轴、72T 同步轮、上隔套和下压环，用 4 颗 M5×20 锁在主砖中心。", "04 盘 + 6001×2 + 光轴 + 72T轮"),
    (5, "第 5 步：安装电机桥板、张大头电机与电控", "在左后大板 RL 上立起 4 根 Ø14×70.5 套筒（内穿 M4×95 钢拉杆），扣上 6 mm 电机桥板 T14_Tension，用 M3×10 装好张大头电机、16T 轮与 384-3M-9 同步带，并装好 STM32 托盘。", "04 / 14 盘 + M4×95拉杆×4 + 电机/皮带"),
    (6, "第 6 步：立起 3 根 2020×466 铝型材（M6 锁死）与 4 根隔板柱", "3 根 2020 铝型材（长 466 mm，端孔攻 M6 丝）坐到底板上表面，从底板下面拧入 3 颗 M6×20 锁死；四角立起 4 根隔板套筒（内穿 M4×115 钢拉杆）。", "2020×466 ×3 + M6×20 ×3 + M4×115拉杆×4"),
    (7, "第 7 步：拼装 4 块 2×2 隔板、防夹环与哑光黑载物盘", "把 08–10 盘的 4 块 3 mm 大隔板在底部用 10 片压片拼成整板（套过 3 根型材），用四角拉杆锁紧；装上霍尔开关、防夹环 A04_Lip，待隔板到位，预装法兰下方四颗六角螺母，侧锁 M4×16 抱紧，台面 M4×8 交叉锁紧，M8×10 超薄头螺钉端压。", "02/03/08–10 盘 + 压片 ×10"),
    (8, "第 8 步：扣装两半对拼 6 mm 顶部三角拉板（M6 锁死）", "把 11 盘左半与 12 盘右半顶三角板对拼，底部垫上 2 片压片用 M4 锁死，整体扣在 3 根 2020 立柱顶面，用 3 颗超薄 M6×16 锁死！", "11 / 12 盘 + 压片 ×2 + M6×16 ×3"),
    (9, "第 9 步：安装 3 套俯仰叉、4 mm 相机与对称双激光", "用 M5 T型螺母把 01 盘的 3 套俯仰叉挂到 2020 滑槽上：相机中心对高 315 mm（俯角 51.9° 横装），左右激光中心对高 326 mm（俯角 66.4°，一字线过转轴中心）。", "01 盘 + 海康相机/4mm镜头 + 双Ø12激光"),
    (10, "第 10 步：安装 16 段遮光护角、0.5 mm 铝外罩与门联锁", "装上 11–13 盘的 16 段 PLA 遮光护角条、4 面 0.5 mm 消光黑铝剪板、门联锁开关与前门压扣，验证开门断光即彻底完工！", "11–14 盘 + 0.5mm消光铝片 + 门联锁"),
]


def main():
    stl_cache: dict[str, np.ndarray] = {}
    parts_data = []  # list of [step, is_spin, col, [dx,dy,dz], tris_flat]

    # Budget triangles per part type so file stays ~750 KB & renders smoothly at 60 FPS!
    max_tris_map = {
        "A01_Base_Mid": 110, "A02_Deck_Mid": 100, "T04_Table": 100, "A04_Lip": 90,
        "T06_Seat": 90, "P03_Fork2020_R": 90, "P03_Fork2020_L": 90, "A05_2020": 70,
        "A06_Brace_L": 70, "A06_Brace_R": 70, "T05_Pulley": 70, "T16_Belt": 70,
        "P01_CamCage": 70, "P02_LaserCollar": 70, "O02_Lens4mm": 70, "T14_Tension": 70,
    }

    for it in items:
        k = it["k"]
        if it["g"] in ("bolt", "envelope"):
            continue
        step, fly, col = classify_step(it)
        if step == 0:
            continue
        if k not in stl_cache:
            raw_t = load_stl_triangles(ROOT / "stl_all" / f"FX35_{k}.STL")
            cap = max_tris_map.get(k, 42)
            if len(raw_t) > cap:
                areas = 0.5 * np.linalg.norm(np.cross(raw_t[:, 1] - raw_t[:, 0], raw_t[:, 2] - raw_t[:, 0]), axis=1)
                raw_t = raw_t[np.argsort(areas)[-cap:]]
            stl_cache[k] = raw_t
        tw = transform_tris(stl_cache[k], it["pos"], it["rx"], it["ry"], it["rz"])
        is_spin = 1 if it["g"] == "spin" else 0
        # Compact rounded coordinates
        flat = [
            [
                [round(float(t[0, 0]), 1), round(float(t[0, 1]), 1), round(float(t[0, 2]), 1)],
                [round(float(t[1, 0]), 1), round(float(t[1, 1]), 1), round(float(t[1, 2]), 1)],
                [round(float(t[2, 0]), 1), round(float(t[2, 1]), 1), round(float(t[2, 2]), 1)],
            ]
            for t in tw
        ]
        parts_data.append([step, is_spin, col, fly, flat])

    parts_json = json.dumps(parts_data, separators=(",", ":"))
    steps_json = json.dumps(STEPS_META, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>V3.5 零CNC全3D打印版 — 10步交互式三维拼装动画演示</title>
<style>
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:#090f1d; color:#f1f5f9; font-family:"Microsoft YaHei","Segoe UI",sans-serif; overflow:hidden; }}
  #left {{ position:fixed; top:12px; left:12px; bottom:12px; width:345px; z-index:10; background:rgba(15,23,42,0.94); border:1px solid #334155; border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:10px; overflow-y:auto; }}
  h1 {{ margin:0; font-size:16px; color:#22d3ee; }}
  .sub {{ font-size:11.5px; color:#94a3b8; line-height:1.4; }}
  .card {{ background:#0b1220; border:1px solid #1e293b; border-radius:9px; padding:10px 12px; }}
  .step-title {{ font-size:14px; font-weight:700; color:#fbbf24; margin-bottom:5px; }}
  .step-desc {{ font-size:12px; color:#e2e8f0; line-height:1.55; }}
  .step-parts {{ margin-top:7px; font-size:11.5px; color:#2dd4bf; background:#0c242b; padding:5px 8px; border-radius:6px; }}
  .controls {{ display:grid; grid-template-columns:1fr 1fr 1fr; gap:6px; }}
  button {{ background:#1e293b; color:#f8fafc; border:1px solid #475569; border-radius:7px; padding:7px 6px; cursor:pointer; font-size:12px; font-weight:600; }}
  button:hover {{ border-color:#22d3ee; color:#22d3ee; }}
  button.primary {{ background:#0d9488; border-color:#14b8a6; color:#fff; }}
  button.primary:hover {{ background:#0f766e; color:#fff; }}
  .sl-row {{ margin-top:4px; }}
  .sl-row label {{ display:flex; justify-content:space-between; font-size:11.5px; color:#cbd5e1; margin-bottom:2px; }}
  input[type=range] {{ width:100%; accent-color:#22d3ee; }}
  .step-list {{ display:flex; flex-direction:column; gap:4px; }}
  .sitem {{ font-size:11.5px; padding:5px 8px; border-radius:6px; cursor:pointer; border:1px solid transparent; color:#94a3b8; display:flex; justify-content:space-between; }}
  .sitem:hover {{ background:#1e293b; color:#fff; }}
  .sitem.done {{ color:#cbd5e1; }}
  .sitem.active {{ background:#0c2d36; border-color:#22d3ee; color:#22d3ee; font-weight:700; }}
  .views {{ display:grid; grid-template-columns:repeat(4,1fr); gap:5px; }}
  .views button {{ font-size:11px; padding:5px 3px; }}
  .links {{ display:flex; gap:6px; }}
  .links a {{ flex:1; text-align:center; font-size:11.5px; color:#22d3ee; text-decoration:none; border:1px solid #22d3ee; padding:5px; border-radius:6px; }}
  canvas {{ display:block; width:100vw; height:100vh; cursor:grab; }}
  #hud {{ position:fixed; top:14px; right:16px; background:rgba(15,23,42,0.85); border:1px solid #334155; border-radius:8px; padding:8px 12px; font-size:12px; color:#cbd5e1; pointer-events:none; }}
</style>
</head>
<body>
<div id="left">
  <div>
    <h1>V3.5 零 CNC 全打印 · 3D 拼装动画</h1>
    <div class="sub">左键旋转 · 滚轮缩放 · 右键平移 · 橙色高亮为当前步骤正在安装的零件</div>
  </div>

  <div class="card">
    <div class="step-title" id="stTitle">--</div>
    <div class="step-desc" id="stDesc">--</div>
    <div class="step-parts" id="stParts">--</div>
  </div>

  <div class="controls">
    <button onclick="prevStep()">◀ 上一步</button>
    <button class="primary" id="btnPlay" onclick="togglePlay()">▶ 播放动画</button>
    <button onclick="nextStep()">下一步 ▶</button>
  </div>

  <div class="card">
    <div class="sl-row">
      <label><span>总装进度（连贯演示）</span><span id="vProg">第 1 步</span></label>
      <input id="sProg" type="range" min="0" max="10" step="0.02" value="1" oninput="onSlideProg()">
    </div>
    <div class="sl-row">
      <label><span>全局爆炸分解视图</span><span id="vExp">0%</span></label>
      <input id="sExp" type="range" min="0" max="100" step="1" value="0" oninput="render()">
    </div>
    <div class="sl-row">
      <label><span>转盘 360° 试转</span><span id="vSpin">0°</span></label>
      <input id="sSpin" type="range" min="0" max="360" step="1" value="0" oninput="render()">
    </div>
    <div class="views" style="margin-top:8px;">
      <button onclick="setView(-35,28)">轴测</button>
      <button onclick="setView(0,75)">俯视拼板</button>
      <button onclick="setView(0,8)">正视</button>
      <button onclick="setView(-90,12)">侧视</button>
    </div>
  </div>

  <div class="step-list" id="stepList"></div>

  <div class="links">
    <a href="V35_3D_Viewer.html">整机3D预览</a>
    <a href="../03_交互式光学仿真HTML/V35_optical_sim.html">光学仿真</a>
  </div>
</div>

<div id="hud">提示：点击左侧 <b>▶ 播放动画</b> 即可观看 10 步完整飞入组装过程</div>
<canvas id="cv"></canvas>

<script>
const PARTS = {parts_json};
const STEPS = {steps_json};

const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
let W=0, H=0, yaw=-35*Math.PI/180, pitch=28*Math.PI/180, zoom=1.32, panX=0, panY=0;
let drag=false, rdrag=false, lx=0, ly=0;
let prog = 0.0, playing = true;

// Build clickable step list
const listEl = document.getElementById('stepList');
STEPS.forEach(([id, title]) => {{
  const d = document.createElement('div');
  d.className = 'sitem';
  d.id = 'si_' + id;
  d.innerHTML = `<span>${{title}}</span><span>→</span>`;
  d.onclick = () => {{ playing = false; updatePlayBtn(); prog = id; document.getElementById('sProg').value = prog; updateUI(); render(); }};
  listEl.appendChild(d);
}});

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
cv.addEventListener('wheel', e=>{{ zoom = Math.max(0.4, Math.min(4.2, zoom*(e.deltaY>0?0.92:1.08))); render(); }});

function setView(yDeg, pDeg){{ yaw=yDeg*Math.PI/180; pitch=pDeg*Math.PI/180; panX=0; panY=0; render(); }}
function updatePlayBtn(){{ document.getElementById('btnPlay').textContent = playing ? '⏸ 暂停演示' : '▶ 播放动画'; }}
function togglePlay(){{
  if(!playing && prog >= 9.98) prog = 0.0;
  playing = !playing;
  updatePlayBtn();
}}
function prevStep(){{ playing=false; updatePlayBtn(); prog = Math.max(1, Math.ceil(prog) - 1); document.getElementById('sProg').value = prog; updateUI(); render(); }}
function nextStep(){{ playing=false; updatePlayBtn(); prog = Math.min(10, Math.floor(prog) + 1); document.getElementById('sProg').value = prog; updateUI(); render(); }}
function onSlideProg(){{ playing=false; updatePlayBtn(); prog = +document.getElementById('sProg').value; updateUI(); render(); }}

function updateUI() {{
  const cur = Math.max(1, Math.min(10, Math.ceil(Math.max(0.01, prog))));
  const meta = STEPS[cur - 1];
  document.getElementById('stTitle').textContent = meta[1];
  document.getElementById('stDesc').textContent = meta[2];
  document.getElementById('stParts').textContent = '本步物料：' + meta[3];
  document.getElementById('vProg').textContent = `第 ${{cur}} / 10 步`;
  STEPS.forEach(([id]) => {{
    const el = document.getElementById('si_' + id);
    el.className = 'sitem' + (id === cur ? ' active' : (id < cur ? ' done' : ''));
  }});
}}

function easeOutCubic(t){{ return 1 - Math.pow(1 - t, 3); }}

function render() {{
  const expPct = (+document.getElementById('sExp').value) / 100.0;
  document.getElementById('vExp').textContent = Math.round(expPct*100) + '%';
  const spinDeg = +document.getElementById('sSpin').value;
  document.getElementById('vSpin').textContent = spinDeg + '°';

  ctx.clearRect(0, 0, W, H);
  const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch);
  const ct=Math.cos(spinDeg*Math.PI/180), st=Math.sin(spinDeg*Math.PI/180);
  const cx0 = W/2 + panX + 165, cy0 = H/2 + panY + 55;

  function xform(p, ox, oy, oz, isSpin) {{
    let x=p[0], y=p[1], z=p[2];
    if(isSpin){{ const rx=x*ct-y*st, ry=x*st+y*ct; x=rx; y=ry; }}
    x += ox; y += oy; z += oz - 85;
    const x1 = x*cy - y*sy;
    const y1 = x*sy + y*cy;
    const y2 = y1*cp - z*sp;
    const z2 = y1*sp + z*cp;
    const persp = 1500 / (1500 - y2);
    return [cx0 + x1*zoom*persp, cy0 - z2*zoom*persp, y2];
  }}

  const curStep = Math.max(1, Math.min(10, Math.ceil(Math.max(0.01, prog))));
  const drawList = [];

  for (let pi=0; pi<PARTS.length; pi++) {{
    const [step, isSpin, baseCol, fly, tris] = PARTS[pi];
    const localT = prog - (step - 1);
    if (localT <= 0.001) continue;
    const clamped = Math.min(1.0, localT);
    const animOff = 1.0 - easeOutCubic(clamped);
    const totalOff = animOff + expPct * 1.15;
    const ox = fly[0] * totalOff, oy = fly[1] * totalOff, oz = fly[2] * totalOff;

    // Highlight newly arriving step parts in warm amber/bright cyan during animation!
    const isCurrent = (step === curStep && clamped < 0.999);
    const isCover = (step === 10 && baseCol.startsWith('rgba'));
    const col = isCurrent && !isCover ? '#38bdf8' : baseCol;
    const edgeCol = isCurrent ? 'rgba(254,240,138,0.65)' : (isCover ? 'rgba(148,163,184,0.22)' : 'rgba(15,23,42,0.38)');

    for (let ti=0; ti<tris.length; ti++) {{
      const t = tris[ti];
      const p0=xform(t[0],ox,oy,oz,isSpin), p1=xform(t[1],ox,oy,oz,isSpin), p2=xform(t[2],ox,oy,oz,isSpin);
      const depth = (p0[2]+p1[2]+p2[2])/3;
      drawList.push([depth, col, edgeCol, p0, p1, p2]);
    }}
  }}

  drawList.sort((a,b)=>a[0]-b[0]);
  for (let i=0; i<drawList.length; i++) {{
    const [,col,edgeCol,p0,p1,p2] = drawList[i];
    ctx.beginPath(); ctx.moveTo(p0[0],p0[1]); ctx.lineTo(p1[0],p1[1]); ctx.lineTo(p2[0],p2[1]); ctx.closePath();
    ctx.fillStyle = col; ctx.fill();
    ctx.strokeStyle = edgeCol; ctx.lineWidth = 0.65; ctx.stroke();
  }}
}}

let lastTs = 0;
function loop(ts) {{
  if (lastTs === 0) lastTs = ts;
  const dt = Math.min(0.05, (ts - lastTs) / 1000.0);
  lastTs = ts;
  if (playing) {{
    // Gently rotate camera during auto-play so user sees all angles
    prog += dt * 0.42;
    if (prog >= 10.0) {{
      prog = 10.0;
      playing = false;
      updatePlayBtn();
    }}
    document.getElementById('sProg').value = prog;
    updateUI();
    render();
  }}
  requestAnimationFrame(loop);
}}

updatePlayBtn();
updateUI();
resize();
requestAnimationFrame(loop);
</script>
</body>
</html>"""

    out = ROOT / "14_整机交互三维预览HTML" / "V35_Assembly_Animation.html"
    out.write_text(html, encoding="utf-8")
    print(f"Generated 10-step 3D Assembly Animation: {out} ({out.stat().st_size/1024:.1f} KB, {len(parts_data)} animated components)")


if __name__ == "__main__":
    main()

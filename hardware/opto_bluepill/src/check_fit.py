"""Check component and plug envelopes against V3.5 assembly meshes, in mm."""

import json, sys
from pathlib import Path
import numpy as np
from design import C, ROOT, HOLES, BX, BY
from placement import rect, box

base = ROOT.parents[1] / "cad/fixed_optics_v3_5_clean"
sys.path.insert(0, str(base / "scripts"))
import layout as L
from sweep_clearance import part, clearance, transform, block

models = {k: part(k) for k in set(t["k"] for t in L.items)}
world = []
for it in L.items:
    if it["k"].startswith(("E03_", "X01_")):
        continue
    solid = models[it["k"]].transform(transform(it))
    world.append((it, solid, np.array(solid.bounding_box())))
mount = {(round(x - 150, 3), round(-136 - y, 3)) for x, y in HOLES}
assert mount == {tuple(it["pos"][:2]) for it in L.items if it["k"] == "S24_PCB"}
report = {
    "units": "mm",
    "mounts": sorted(mount),
    "scope": "V3.5 static STL only. Solid plugs include assumed mating height. Cable bends, manufacturing tolerances and strain relief require trial fitting.",
}
for key, x, y, w, h, z in [
    ("U1", 29.8, 23.7, 12, 9.5, 17.5),
    ("J2", 76.35, 5.1, 24, 9, 36),
    ("J1", 17, 6, 12, 12, 40),
    ("J3", 4.4, 31, 8, 16, 30),
    ("J4 J5", 4, 52.3, 7, 16, 30),
    ("J8", 95.8, 24.8, 7, 10, 30),
    ("J9", 95.8, 53.8, 7, 11, 30),
    ("BluePill", BX, BY, 54, 23, 25),
    ("SWD plug", BX + 42, BY, 30, 12, 10),
    ("J7", 60, 88, 18, 30, 10.2),
]:
    if key[0] == "J" and key in C:
        assert abs(x - C[key]["x"]) < 0.01
    floor = -96.4 if key != "J7" else -99.0
    if key == "SWD plug":
        floor += 6.0
    b = block(w, h, floor, floor + z, -150 + x, -136 - y)
    report[key] = {
        "box_xyz": [w, h, z],
        "base_z": floor,
        "all": clearance(key, [b], world, limit=120),
        "upper": clearance(key, [b], [r for r in world if r[2][2] > -96], limit=100),
    }
assert all(q["all"]["gap_mm"] >= 0.9 for q in report.values() if isinstance(q, dict))
profile = box(BX - 27, BY - 11.5, BX + 27, BY + 11.5)
assert {r for r, g in rect.items() if g.intersects(profile)} == {"H1", "H2"}
swd = box(BX + 27, BY - 6, BX + 57, BY + 6)
assert not [r for r, g in rect.items() if g.intersects(swd)]
report["BluePill"]["closest_PCB_body_mm"] = min(
    round(g.distance(profile), 5) for r, g in rect.items() if r not in ["H1", "H2"]
)
report["SWD plug"]["closest_PCB_body_mm"] = min(round(g.distance(swd), 5) for r, g in rect.items())
print(report["BluePill"], report["SWD plug"], report["J7"])
(ROOT / "reports/fit.json").write_text(json.dumps(report, indent=2), "utf8")

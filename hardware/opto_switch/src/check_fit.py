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
    ("U1", 38, 22.9, 12, 9.5, 17.5),
    ("J2", 76.35, 5.1, 24, 9, 36),
    ("J1", 18, 5.65, 11.2, 13.0, 11),
    ("DC plug", 18, -17.85, 14, 34, 14),
    ("K2", 54.9, 6.85, 18.7, 10.6, 15.8),
    ("J4", 18, 67.6, 7, 7, 30),
    ("J5", 27.3, 67.6, 7, 7, 30),
    ("BluePill", BX, BY, 54, 23, 25),
    ("SWD plug", BX + 42, BY, 30, 12, 10),
    ("USB plug", BX - 43, BY, 32, 16, 10),
]:
    if key in C:
        assert abs(x - C[key]["x"]) < 0.01
    floor = -96.4
    if key == "DC plug":
        floor -= 2
    if key in ("SWD plug", "USB plug"):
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
usb = box(BX - 59, BY - 8, BX - 27, BY + 8)
assert not [r for r, g in rect.items() if g.intersects(usb)], [
    (r, g.bounds) for r, g in rect.items() if g.intersects(usb)
]
report["USB plug"]["closest_PCB_body_mm"] = min(round(g.distance(usb), 5) for g in rect.values())
for k in ["BluePill", "USB plug", "SWD plug", "DC plug", "J1", "K2"]:
    print(k, report[k])

from switch_cap import export

# Body back at the solder row, 6.85 mm to the nose. 3 mm travel, G040 4 mm handle.
sx, sy = -150 + C["SW1"]["x"], -136 - C["SW1"]["y"]
top = -96.4
nose = sx - 6.85
tip = nose - 4
cz = top + 2.9
body = block(7.15, 13.2, top, top + 6.2, sx - 3.275, sy)
lever = block(4, 6, cz - 1.5, cz + 1.5, nose - 2, sy)
wall = next(o for o in world if o[0]["k"] == "G01_Side")
assert np.isclose(wall[2][3], -169) and np.isclose(wall[2][1], -253)
assert np.isclose(sy - wall[2][1], 94.5) and np.isclose(cz - wall[2][2], 21.5)
report["SW1"] = {
    "model": "SS-12F23-G040",
    "body": clearance("SW1 body", [body], world, limit=45),
    "travel_sweep": clearance("SW1 travel", [lever], world, limit=45),
    "tip_beyond_card_mm": round(-150 - tip, 2),
    "tip_to_uncut_left_wall_mm": round(tip - wall[2][3], 2),
    "travel_mm": 3,
    "nearest_component_mm": min(g.distance(rect["SW1"]) for r, g in rect.items() if r != "SW1"),
    "center_height_assumption_above_card_mm": 2.9,
}
# Trial opening exists only in this calculation. The original wall remains unmodified.
window = block(4, 12, cz - 4.5, cz + 4.5, -169.25, sy)
opened = wall[1] - window
obs = [o for o in world if o is not wall] + [(wall[0], opened, wall[2])]
# Conservative swept boxes over both stops. Face plate 2.4 mm and 20 mm stem.
base_x = -172.75
flange = block(2.4, 27, cz - 9, cz + 9, base_x + 1.2, sy)
stem = block(20, 9, cz - 3, cz + 3, base_x + 2.4 + 10, sy)
trial = clearance("optional slide cap", [flange, stem], obs, limit=8)
assert trial["gap_mm"] > 0.6
engage = base_x + 22.4 - tip
assert 2.75 < engage < 3.6
report["optional_cap"] = {
    **export(),
    "assumed_slot_yz_mm": [12, 9],
    "slot_center_xyz_mm": [-169.25, sy, cz],
    "with_slot": trial,
    "socket_engagement_mm": round(engage, 3),
    "slot_side_clearance_mm": 1.5,
    "restriction": "Only with an OPTIONAL sealed access opening. Nominal envelope only. Confirm shaft center and contact direction on the actual part. No physical light-tightness test.",
}
print(report["SW1"], report["optional_cap"])

(ROOT / "reports/fit.json").write_text(json.dumps(report, indent=2), "utf8")

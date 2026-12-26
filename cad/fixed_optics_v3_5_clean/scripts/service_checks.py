"""SolidWorks 2024 verification of operation-specific tool volumes and bare slide travel.

The motor is never driven. No belt is stretched between the end stops.
Gauge parts exist only in a private temporary directory. No user document is reused.
"""

from __future__ import annotations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np

from layout import (
    R,
    items,
    C,
    box,
    cy,
    ring,
    circle,
    layout,
    pos_local,
    beltlength,
    lip_bolts,
    hall_bolts,
    lip_relief,
    brace_splice_pts,
    post_anchors,
    motor_pillars_xy,
)
from assembly import SolidWorksSession, place_batch, sw_get, idcheck, PB
from generate import build_op, paint
from assembly import look


def probe(key, xyz, rx=0, ry=0, rz=0):
    return dict(k=key, pos=list(xyz), rx=rx, ry=ry, rz=rz, g="gauge")


def groups():
    def only(*names):
        return [a for a in items if a["k"] in names]

    def pref(*prefixes):
        return [a for a in items if a["k"].startswith(prefixes)]

    def axial(it, length, key="bit5"):
        rx, ry, rz = it["rx"], it["ry"], it["rz"]
        from layout import rotmat

        n = rotmat(rz, 2) @ rotmat(ry, 1) @ rotmat(rx, 0) @ np.array([0.0, 0.0, 1.0])
        return probe(key, np.asarray(it["pos"]) + length * n, rx, ry, rz)

    # Insertions pre-checked in groups. A component that is not installed yet is omitted.
    lower = only(
        "T06_Seat",
        "T07_Retainer",
        "T17_Collar",
        "T20_Sleeve",
        "T21_Cap",
        "T01_Bearing",
        "T02_Spindle",
    )
    yield "retainer_before_base", lower, [
        probe("bit5", (10.1, 0, -100.9), ry=90),
        probe("bit5", (-10.1, 0, -100.9), ry=-90),
    ]
    yield "seat_before_pulley", lower + pref("B01_", "A01_"), [
        probe("socket10", (x, y, -87.95)) for x, y in circle(28, 4, 45)
    ]
    yield "lip_hall_and_deck_before_hub", pref("A02_", "B04_M4x12", "A04_", "B05_", "T10_", "T09_"), [
        *[probe("bit5", (x, y, -7.45)) for x, y in lip_bolts],
        *[probe("bit5", (x, y, -9.15)) for x, y in hall_bolts],
        *[probe("bit5", (x, y, -10.05)) for x, y in lip_relief],
    ]
    # Lock the hub and remove the wrench BEFORE installing the assembled deck.
    hub = (
        lower
        + only("T03_Hub", "S15_Pinch", "T05_Pulley", "T19_Shim")
        + [a for a in only("S16_Nut") if a["g"] == "spin"]
    )
    yield "hub_before_table", hub, [
        probe("bit4", (22.45, 8.85, -9.1), rx=-90),
        probe("jaw7", (22.45, -7.6, -9.1)),
    ]
    for dx in (8, 35):
        yield f"withdraw_{dx}", hub, [probe("jaw7", (22.45 + dx, -7.6, -9.1))]
    deck = pref("A02_", "A04_", "B05_", "E05_", "T10_", "T09_", "B04_M4x12")
    deck += [a for a in pref("S16_", "A07_") if -25 <= a["pos"][2] <= -15]
    deck += [
        a
        for a in only("E04_Boot", "S17_Cap", "S18_SeatInsert")
        if a["pos"][1] == -195 and a["pos"][2] > -50
    ]
    yield "deck_over_locked_hub", deck, [probe("hub_path", (0, 0, -65))]
    # A 45 x 8 x 9.5 clearance prism aimed out through the new open slot.
    yield "left_laser_wire", pref("A06_", "G04_", "P03_", "P02_", "O04_", "A05_2020", "S13_"), [
        probe("wire_corridor", (-104, -104, 354), rz=45)
    ]
    # Right-hand cable must turn DOWN inside the triangle. The continuous
    # bend is checked independently against the recovered STL meshes.
    yield "right_laser_wire", pref(
        "A06_", "G04_", "P03_", "P02_", "O04_", "O05_", "A05_2020", "S13_", "S05_"
    ), [probe("wire_peak", (92.385, -98.704, 358.0)), probe("wire_drop", (89.743, -106.910, 297.0))]
    yield "table_axial", only("T04_Table", "S14_Axial", "S09_Table", "A04_Lip"), [
        probe("bit8", (0, 0, -0.2)),
        *[probe("bit5", (x, y, -0.2)) for x, y in circle(19, 4, 45)],
    ]
    yield "top_before_roof", pref("A06_", "S13_", "B04_M4x14", "O03_", "A05_2020"), [
        *[probe("bit5", (x, y, 363.25)) for x, y in brace_splice_pts],
        *[probe("bit8", (x, y, 363.55)) for x, y in post_anchors],
    ]
    # Install each empty fork before inserting the 50 mm cage or laser bracket.
    fork_tools = []
    for v, az, ph, sgn in layout.values():
        for dz in (-14, 14):
            origin = pos_local(v, az, sgn * 20.65, -21, v[2] + dz)
            fork_tools.append(probe("bit_short", origin, ry=-sgn * 90, rz=az))
    yield "empty_forks", pref("S04_", "S10_", "P03_", "S20_", "A05_2020"), fork_tools
    yield "camera_before_fork", only("P01_CamCage", "O01_Camera", "S01_Camera6"), [
        probe(
            "bit4",
            np.array(a["pos"])
            + np.array([0, -np.sin(np.deg2rad(a["rx"])), np.cos(np.deg2rad(a["rx"]))]) * 2.05,
            rx=a["rx"],
        )
        for a in only("S01_Camera6")
    ]
    # Add actual floor sheets, corner rods and feet when accessing underside screws.
    shell = [a for a in items if a["g"] == "cover"] + pref("A01_", "A08_", "G06_", "B04_M4x115")
    tools = [axial(a, 2.05) for a in shell if a["k"] in ("S22_Sheet", "S23_Floor")]
    yield "shell_external", shell, tools + [axial(a, 6.05, "finger") for a in only("G10_Knob")]
    # Critical intermediate insertion views. Approach horizontally through the front of
    # each fork, holding the installed pitch. Keep cables off and top brace removed.
    from layout import rotmat

    moving_optics = pref(
        "P01_", "P02_", "O01_", "O02_", "O04_", "O05_", "S01_", "S02_", "S03_", "S06_"
    )
    fixed_optics = pref("S04_", "S10_", "P03_", "S20_", "A05_2020")
    for name, (center, az, pitch, sign) in layout.items():
        group = [a for a in moving_optics if np.linalg.norm(np.array(a["pos"]) - center) < 50]
        shifted = [
            dict(a, pos=(np.asarray(a["pos"]) + rotmat(az, 2)[:, 1] * 8).tolist()) for a in group
        ]
        yield "approach_" + name + "_8mm", fixed_optics + shifted, []
        fixed_optics = fixed_optics + group
    # Back of switch can be tightened before fitting the right panel.
    cable = pref("E04_", "E05_", "E06_", "A01_Base_RR", "A02_Deck_RR") + [
        a for a in only("S17_Cap", "S23_Floor", "S18_SeatInsert") if a["pos"][1] == -195
    ]
    yield "gland_hoods", cable, [
        axial(a, 2.55) for a in only("S17_Cap", "S23_Floor") if a["pos"][1] == -195
    ]
    yield "switch_to_bracket", only("G09_Support", "G07_Interlock", "S27_Switch"), [
        axial(a, 2.05) for a in only("S27_Switch")
    ]
    yield "pcb_before_deck", only("P10_Control", "E03_STM32", "S24_PCB") + [
        a
        for a in only("S18_SeatInsert", "B04_M4x16", "S16_Nut")
        if -160 <= a["pos"][0] <= -40 and a["pos"][1] < -130
    ], [axial(a, 2.05) for a in only("S24_PCB")]
    yield "pivot_before_top", pref(
        "O0",
        "P01_",
        "P02_",
        "P03_",
        "A05_2020",
        "S01_",
        "S02_",
        "S03_",
        "S04_",
        "S05_",
        "S06_",
        "S08_",
        "S10_",
        "S20_",
        "S25_",
        "S26_",
        "P11_",
    ), [axial(a, 4.05, "bit4") for a in only("S05_Pivot", "S25_Clip")]
    yield "laser_clamps_on_bench", pref("S02_", "S03_", "O04_", "O05_", "P02_"), [
        axial(a, 3.05, "bit4") for a in only("S02_Clamp")
    ]
    # Deck nuts are tightened off the machine, before the shaft/hub or posts.
    deck_nuts = [a for a in only("S16_Nut") if abs(a["pos"][2] + 22.7) < 1.0e-6]
    deck_straps = [a for a in only("A07_Splice") if a["pos"][2] == -19.5]
    yield "deck_nuts_inverted", pref(
        "A02_", "B04_M4x12", "A04_", "B05_", "T10_", "T09_"
    ) + deck_nuts + deck_straps, [
        probe("socket9", (x, y, -19.55), rx=180) for x, y, z in [a["pos"] for a in deck_nuts]
    ]
    # Corner rods, lid removed. Install before closing the walls.
    from layout import corners

    yield "deck_corner_sockets", pref("A02_", "B04_M4x115", "A03_", "A05_2020") + [
        a for a in only("S16_Nut") if a["pos"][2] == -12.5
    ], [probe("socket9", (x, y, -12.45)) for x, y in corners]
    yield "motor_before_belt_pillars", only(
        "T11_Emm42",
        "T12_Axis",
        "T14_Tension",
        "T15_Pillar",
        "T18_Driver",
        "S12_Motor",
        "S19_MotorWasher",
        "B04_M4x95",
    ) + [a for a in only("S16_Nut") if a["pos"][2] == -32.5], [
        probe("socket9", (x, y, -32.45)) for x, y in motor_pillars_xy
    ]
    # Slim tool at all four motor fasteners, nominal belt body fitted.
    yield "belt_installed_adjustment", only(
        "T11_Emm42",
        "T12_Axis",
        "T13_Pin",
        "T14_Tension",
        "T15_Pillar",
        "T16_Belt",
        "T05_Pulley",
        "T18_Driver",
        "S12_Motor",
        "S19_MotorWasher",
        "B04_M4x95",
    ), [axial(a, 1.45, "bit32") for a in only("S12_Motor")]
    for dz in [-1, 1]:
        belt = only("T16_Belt")[0]
        shifted = dict(belt, pos=[0.0, 0.0, -29.0 + dz])
        yield f"belt_shift_{dz:+d}", only(
            "T05_Pulley",
            "T13_Pin",
            "T14_Tension",
            "S12_Motor",
            "S19_MotorWasher",
            "B04_M4x95",
            "A02_Deck_RL",
            "A02_Deck_FR",
        ) + [shifted], []
    # Full swept volumes, not a finite sequence of arm positions.
    yield "rotating_hub_and_magnet_envelopes", pref(
        "A04_", "T09_", "T10_", "B05_", "A02_", "B04_M4x12"
    ), [
        probe("magnet_annulus", (0, 0, -8)),
        probe("hub_envelope", (0, 0, -14)),
        probe("table_envelope", (0, 0, -5)),
    ]
    yield "belt_wheels_vertical_landing", only(
        "T14_Tension",
        "S19_MotorWasher",
        "S12_Motor",
        "T06_Seat",
        "T11_Emm42",
        "B04_M4x95",
        "T15_Pillar",
        "T02_Spindle",
        "T12_Axis",
    ), [probe("big_landing", (0, 0, -32)), probe("small_landing", (0, -C, -32))]

    movable = {"T11_Emm42", "T12_Axis", "T13_Pin", "T18_Driver", "S12_Motor", "S19_MotorWasher"}
    fixed = pref("T14_", "T15_", "A01_Base_RL", "A02_Deck_RL", "B04_M4x95", "P10_", "E03_")
    fixed += [
        a
        for a in pref("A07_", "B04_M4x14", "B04_M4x16", "S16_")
        if -165 <= a["pos"][1] <= -65 and abs(a["pos"][0]) < 65
    ]
    for offset in range(-4, 5):
        moving = []
        for a in only(*movable):
            x, y, z = a["pos"]
            moving.append(dict(a, pos=[x, y - offset, z]))
        bits = [
            probe("bit5", (a["pos"][0], a["pos"][1], -30.45)) for a in moving if a["k"] == "S12_Motor"
        ]
        # No deck during screwdriver use. Test the physical stop separately with the deck fitted.
        if offset in (-4, 0, 4):
            yield f"motor_tools_{offset:+d}", [
                a for a in fixed if a["k"] != "A02_Deck_RL"
            ] + moving, bits
        yield f"travel_{offset:+d}", fixed + moving, []
        if offset in (-4, 0, 4):
            yield f"shaft_max_{offset:+d}", fixed + [a for a in moving if a["k"] != "T12_Axis"], [
                probe("shaft_limit", (0, -C - offset, -38.5))
            ]


GAUGES = {
    "bit4": [cy(4, 50)],
    "bit32": [cy(3.2, 50)],
    "finger": [cy(24, 22)],
    "socket9": [ring(9.6, 8.4, 60)],
    "magnet_annulus": [ring(170, 158, 3)],
    "hub_envelope": [cy(57, 9)],
    "hub_path": [cy(57, 80)],
    "wire_peak": [cy(6, 6)],
    "wire_drop": [cy(6, 55.5)],
    "wire_corridor": [box(45, 8, 9.5)],
    "shaft_limit": [cy(5, 23)],
    "table_envelope": [cy(190, 5)],
    "big_landing": [ring(75, 12.01, 65)],
    "small_landing": [ring(20, 5.01, 65)],
    "bit5": [cy(5, 50)],
    "bit8": [cy(8, 50)],
    "bit_short": [cy(5, 36)],
    "socket10": [ring(10.5, 9.4, 70)],
    # Thin open-end wrench, across flats 7.2, over jaws 10.2, thickness 2.4.
    "jaw7": [
        box(1.8, 2.4, 10.2, -5.1, 5.3),
        box(8, 2.4, 1.5, 3.6, 0.5),
        box(8, 2.4, 1.5, -5.1, 0.5),
        box(48, 2.4, 5, -2.5, 30),
    ],
}


VIEWS = {
    "deck_over_locked_hub": (0.4, 0.8, 1.2),
    "retainer_before_base": (1.0, 0.48, -0.74),
    "hub_before_table": (0.73, 1.0, 0.62),
    "belt_installed_adjustment": (0.38, 0.96, 1.4),
    "gland_hoods": (0.72, -1.0, 0.4),
    "rotating_hub_and_magnet_envelopes": (0.5, 1.0, 0.72),
    "travel_-4": (1.0, 0.26, -0.19),
    "travel_+4": (1.0, 0.26, -0.19),
    "shell_external": (0.71, 0.96, 0.52),
}


# Use uncluttered views for the guide. Run clash detection FIRST with the
# complete stage (including the roof and deck). Only the illustration omits
# opaque panels, long columns and far-side optics.
DETAIL_VIEWS = {
    "left_laser_wire": (0.2, -0.4, 1.0),
    "right_laser_wire": (-0.5, -0.18, 1.0),
    "shaft_max_+4": (0.83, -0.64, 0.63),
    "belt_shift_-1": (1.0, -0.2, 0.27),
}


def stage_detail(sw, tools, stage, components, probes):
    if stage.endswith("laser_wire"):
        side = -1 if stage.startswith("left") else 1
        brace = "A06_Brace_L" if side == -1 else "A06_Brace_R"
        focus = [
            a
            for a in components
            if a["k"] == brace
            or (a["k"].startswith(("P02_", "O04_", "O05_")) and a["pos"][0] * side > 0)
        ]
    else:
        focus = [
            a
            for a in components
            if a["k"].startswith(("T05_", "T11_", "T13_", "T14_", "T16_", "T18_", "S12_", "S19_"))
        ]
    assert focus
    doc = sw.new_assembly()
    try:
        place_batch(doc, focus + probes, tools)
        doc.ForceRebuild3(False)
        assert not idcheck(doc) and not PB.check_feature_errors(doc)
        look(sw, doc, "SW_stage_" + stage, DETAIL_VIEWS[stage])
    finally:
        sw.close_document(doc)


def main():
    with SolidWorksSession() as sw, TemporaryDirectory(
        prefix="FX35_tools_", ignore_cleanup_errors=True
    ) as tmp:
        if sw_get(sw.app, "GetDocumentCount"):
            raise RuntimeError("Need empty SolidWorks session")
        out = {"revision": sw.get_info().revision_number, "fixtures_mm": GAUGES, "stages": {}}
        import sys

        chosen = set(sys.argv[1:])
        tools = {}
        for key, ops in GAUGES.items():
            if chosen and key not in {
                entry["k"] for stage, _, fixtures in groups() if stage in chosen for entry in fixtures
            }:
                continue
            doc = sw.new_part()
            try:
                builder = PB(sw, doc)
                for op in ops:
                    build_op(builder, op)
                builder.rebuild()
                rec = PB.verify_part_document(doc)
                assert rec.solid_body_count == 1 and not rec.feature_error_count, (key, rec)
                paint(doc, "f28a24")
                tools[key] = sw.save_document(doc, Path(tmp) / ("V35_probe_" + key + ".SLDPRT"))
            finally:
                sw.close_document(doc)
        for stage, components, probes in groups():
            if chosen and stage not in chosen:
                continue
            doc = sw.new_assembly()
            try:
                doc.ActiveView.EnableGraphicsUpdate = False
                place_batch(doc, components + probes, tools)
                doc.ForceRebuild3(False)
                conflicts = idcheck(doc)
                errors = PB.check_feature_errors(doc)
                from collections import Counter

                row = dict(
                    instances=len(components),
                    parts=dict(Counter(a["k"] for a in components)),
                    probes=probes,
                    interference=conflicts,
                    errors=errors,
                )
                if stage == "shell_external":
                    row["manual_knobs"] = 4
                if stage.startswith("travel"):
                    row["center_mm"] = C + int(stage.split("_")[1])
                    row["theoretical_path_mm"] = round(beltlength(row["center_mm"]), 4)
                if stage in VIEWS and stage not in DETAIL_VIEWS:
                    doc.ActiveView.EnableGraphicsUpdate = True
                    look(sw, doc, "SW_stage_" + stage, VIEWS[stage])
                out["stages"][stage] = row
                print(stage, len(components), len(probes), conflicts, errors, flush=True)
            finally:
                sw.close_document(doc)
            if stage in DETAIL_VIEWS:
                stage_detail(sw, tools, stage, components, probes)
        assert len(out["stages"]) == len(chosen or list(groups()))
        assert not any(row["interference"] or row["errors"] for row in out["stages"].values())
        if "hub_before_table" in out["stages"]:
            # A second close-up excludes the large deck but uses exactly the same fixtures.
            _, parts, probes = next(g for g in groups() if g[0] == "hub_before_table")
            focus = [
                a
                for a in parts
                if a["k"] in ("T03_Hub", "S15_Pinch") or (a["k"] == "S16_Nut" and a["g"] == "spin")
            ]
            doc = sw.new_assembly()
            try:
                place_batch(doc, focus + probes, tools)
                doc.ForceRebuild3(False)
                assert not idcheck(doc)
                look(sw, doc, "SW_stage_hub_detail", (0.28, -1.0, -0.82))
            finally:
                sw.close_document(doc)
        if chosen:
            assert chosen == set(out["stages"])
            return
        (R / "evidence" / "service_checks.json").write_text(
            json.dumps(out, indent=2, ensure_ascii=False) + "\n", "utf8"
        )


if __name__ == "__main__":
    main()

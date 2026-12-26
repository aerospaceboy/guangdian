"""Independent read-back of the delivered V3.5 kit. Can run from a clean clone."""

from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import zipfile
import xml.etree.ElementTree as ET

import numpy as np
from audit_print import plate, audit as audit_print
from layout import R, spec, items, cfg, rotmat, C, beltlength
from fasteners import JOINTS


def read(name):
    return json.loads((R / "evidence" / (name + ".json")).read_text("utf8"))


def positions(a):
    rot = rotmat(a["rz"], 2) @ rotmat(a["ry"], 1) @ rotmat(a["rx"], 0)
    return a["k"], tuple(np.r_[rot.T.ravel(), np.array(a["pos"]) / 1000, 1].round(8))


def baseline():
    src = read("baseline_c9825ef")
    assert all(cfg[k] == value for k, value in src["parameters"].items())
    for path, digest in src["hashes"].items():
        if Path(path).stem[5:] in src["installed"]:
            assert hashlib.sha256((R / path).read_bytes()).hexdigest() == digest, path
    for key in src["stock"]:
        if key != "T02_Spindle":
            path = next(x for x in src["hashes"] if Path(x).stem == "FX35_" + key)
            assert hashlib.sha256((R / path).read_bytes()).hexdigest() == src["hashes"][path]
    assert np.allclose(read("T02_Spindle")["size_xyz_mm"], [12, 12, 100])
    assert np.allclose(read("T17_Collar")["size_xyz_mm"], [20, 20, 8])

    def key(it):
        return json.dumps(it, sort_keys=True)

    # Central splice moved to underside. All purchased optical/drive datums
    # are locked, and every other splice remains in its original seat.
    old = Counter(key(a) for a in src["installation"])
    new = Counter(key(a) for a in items)
    delta = list((old - new).elements())
    assert (
        len(delta) == 1
        and json.loads(delta[0])["k"] == "A07_Splice"
        and json.loads(delta[0])["pos"] == [0, -84, -109]
    ), delta
    assert any(a["k"] == "A07_Splice" and a["pos"] == [0, -84, -119] for a in items)
    saved=read("placement")
    assert len(saved)==len(items)
    for x,y in zip(saved,items):
        assert all(x[k]==y[k] for k in ("k","g","rx","ry","rz"))
        # Matrix products differ by up to 1.5e-14 mm across the two NumPy builds.
        np.testing.assert_allclose(x["pos"],y["pos"],rtol=0,atol=1.e-10)
    assert np.isclose(beltlength(C), 384, atol=0.0001)
    original = read("print_audit")
    assert original["retained"] == dict(T14_Tension=1, T07_Retainer=1, A03_Standoff=4, A07_Splice=8)
    assert original["upper"] == original["lower"] and original["upper"]["edges"] >= 72
    assert 28 <= original["lower"]["inscribed_d_mm"] <= 28.12
    assert original["X02_HoleSlotGauge"]["abs_error_pct"] < 0.1
    return dict(
        unchanged_native_and_stl=18,
        retained_instances=22,
        retained_datums=sum(old.values()) - 1,
        changed="one A07 inverted station; straight shaft now separate from T19; collar shifted down 0.9 mm",
    )


def assembly():
    proof = {}
    for k in spec:
        rec = read(k)
        assert (
            rec["solid_body_count"] == 1 and not rec["feature_error_count"] and rec["volume_mm3"] > 0
        ), k
        assert rec["source"] == json.loads(json.dumps(spec[k])), k
    for name in ("ROTOR_R", "internal", "full", "check_R"):
        state = read(name)
        assert not state["issues"] and not state["interference"]
        proof[name] = {"top_level": state["count"]}
        if name == "ROTOR_R":
            assert state["count"] == sum(a["g"] == "spin" for a in items)
            continue
        reopened = read(name + "_reopen")
        expected = Counter(
            positions(a)
            for a in items
            if not (
                a["g"] == "envelope" and name != "check_R" or a["g"] == "cover" and name == "internal"
            )
        )
        actual = Counter(
            (a["key"], tuple(np.round(a["matrix"][:13], 8)))
            for a in reopened["frames"]
            if a["key"] != "ROTOR_R"
        )
        assert actual == expected, (name, expected - actual, actual - expected)
        assert reopened["instances"] == sum(actual.values()) + 1 and not reopened["errors"]
        assert reopened["instances"] == state["count"] + read("ROTOR_R")["count"]
        assert len(reopened["poses"]) == (1 if name == "internal" else 13)
        for pose in reopened["poses"]:
            assert pose["solve"] and not pose["interference"]
            assert abs((pose["command_deg"] - pose["readback_deg"] + 180) % 360 - 180) < 1e-4
            assert np.allclose(
                pose["magnet_mm"], rotmat(pose["command_deg"], 2) @ [0, 82, -8], atol=0.0001
            )
        proof[name].update(
            verified_part_transforms=sum(actual.values()),
            checked_poses=len(reopened["poses"]),
            bbox_mm=reopened["bbox_mm"],
        )
    assert np.allclose(proof["full"]["bbox_mm"], cfg["frame_xyz"])
    return proof


def plates():
    path = R / "08_打印排版3MF"
    kits = {}
    complete = Counter()
    cumulative = Counter()
    per_tray = {}
    for file in sorted(path.glob("*.3mf")):
        prefix = file.name.split("_")[0]
        assert prefix not in per_tray
        meshes, counts = plate(prefix)
        with zipfile.ZipFile(file) as z:
            assert z.testzip() is None
            doc = ET.fromstring(z.read("3D/3dmodel.model"))
        by_id = {x.get("id"): x.get("name")[5:] for x in doc.findall(".//{*}object")}
        boxes = []
        for part in doc.findall(".//{*}item"):
            tr = np.fromstring(part.get("transform"), sep=" ").reshape(4, 3)
            tri = meshes[by_id[part.get("objectid")]] @ tr[:3] + tr[3]
            lo, hi = tri.min((0, 1)), tri.max((0, 1))
            assert (
                lo[0] >= 5 and lo[1] >= 5 and abs(lo[2]) < 0.0001 and max(hi[:2]) <= 251 and hi[2] <= 245
            )
            for a, b in boxes:
                assert np.maximum(a[:2] - hi[:2], lo[:2] - b[:2]).max() >= 3.49, file
            boxes.append((lo, hi))
        per_tray[prefix] = dict(count=sum(counts.values()), contents=dict(counts))
        if prefix not in ("01", "04", "14", "15"):
            cumulative += counts
            kits[prefix] = sum(counts.values())
        if prefix not in ("04B", "14", "15"):
            complete += counts
    assert len(per_tray) == 18 and len(kits) == 14
    retained = Counter(per_tray["01"]["contents"]) + Counter(
        T14_Tension=1, T07_Retainer=1, A03_Standoff=4, A07_Splice=8
    )
    actual = Counter(i["k"] for i in items if spec[i["k"]]["mat"] == "PLA")
    assert cumulative + retained == complete == actual + Counter(T19_Shim=1)
    with next(path.glob("*22*.csv")).open(encoding="utf-8-sig") as stream:
        rows = list(csv.reader(stream))[1:]
    assert Counter(r[2] for r in rows) == cumulative and sum(r[-1] == "备用" for r in rows) == 1
    with next((R / "09_完整BOM采购清单").glob("*_BOM.csv")).open(encoding="utf-8-sig") as f:
        bom = list(csv.reader(f))[1:]
    assert sum(int(r[8]) for r in bom) == 22
    todo = Counter()
    for r in bom:
        todo[r[0].replace("T19_spare", "T19_Shim")] += int(r[9])
    assert +todo == cumulative
    return dict(
        kit=kits, print_count=sum(kits.values()), installed_pla=sum(actual.values()), trays=per_tray
    )


def main(check_only=False):
    assert audit_print(write=False)==read("print_audit")
    result = {"constraints": baseline(), "assemblies": assembly(), "printing": plates()}
    services = read("service_checks")["stages"]
    assert len(services) == 45 and all(
        not s["errors"] and not s["interference"] for s in services.values()
    )
    assert all(f"travel_{n:+d}" in services for n in range(-4, 5))
    assert {
        "gland_hoods",
        "shaft_max_-4",
        "shaft_max_+0",
        "shaft_max_+4",
        "belt_shift_-1",
        "belt_shift_+1",
        "right_laser_wire",
        "left_laser_wire",
        "withdraw_8",
        "withdraw_35",
        "deck_over_locked_hub",
        "retainer_before_base",
    } <= services.keys()
    assert not any(k.startswith("A02_") for k in services["hub_before_table"]["parts"])
    trials = read("a1_slice")["plates"]
    assert {k: r["count"] for k, r in trials.items()} == result["printing"]["kit"]
    for k, row in trials.items():
        fn = next((R / "08_打印排版3MF").glob(k + "_*.3mf"))
        assert row["file"] == fn.name and hashlib.sha256(fn.read_bytes()).hexdigest() == row["sha256"]
        assert row["walls"] == 4 and row["infill"] == "35%" and not row["warning"]
    assert trials["04B"]["heights_mm"] == [2, 2, 8.8, 9, 13, 62, 70.5, 70.5, 70.5, 70.5]
    assert trials["14B"]["heights_mm"].count(7.5) == 4
    assert trials["14A"]["first_layer_mm2"].count(337.512) == 3
    result["a1"] = dict(
        plates=len(trials),
        grams=round(sum(r["grams"] for r in trials.values()), 3),
        hours=round(sum(r["seconds"] for r in trials.values()) / 3600, 3),
    )
    result["operations"] = len(services)
    result["probe_instances"] = sum(len(s["probes"]) for s in services.values())
    result["fastener_stacks"] = len(JOINTS)
    result["screws"] = sum(a[2] for a in JOINTS)
    checks = read("sweep_clearance")
    assert all(v["gap_mm"] > 0.001 for v in checks.values() if isinstance(v, dict) and "gap_mm" in v)
    assert all(v["closest"]["gap_mm"] > 0.001 for v in checks["horizontal_insertion"].values())
    for name, limit in {
        "shaft_23": 1.49,
        "belt_offset_-1": 0.49,
        "driver_joint_head": 1.69,
        "left_laser_tail": 1.30,
        "right_laser_tail": 0.5,
        "deck_over_prelocked_hub": 1.35,
        "motor_body_driver_plug": 0.53,
        "wire_slot": 4.9,
    }.items():
        assert checks[name]["gap_mm"] >= limit, name
    assert checks["prelocked_hub_radius_mm"] < 28.5 and checks["seat_interface_mm2"] > 3500
    assert result["screws"] == 173
    result["fastener_limitations"] = (
        "Nominal thread envelopes. Check tapped depths, insert specifications and real tools before use."
    )
    native = read("native_audit")
    assert native["errors"] == native["unresolved"] == 0
    assert set(native["parts"]) == set(spec)
    assert native["assemblies"]["full"]["resolved_instances"] == len(items)
    assert not any(not obj["features"] or obj["bodies"] != 1 for obj in native["parts"].values())
    result["native"] = {
        "revision": native["revision"],
        "files": len(native["parts"]),
        "warnings": native["warning_count"],
        "errors": native["errors"],
    }
    if check_only:
        assert result == read("release_audit"), "Delivery files differ from the saved evidence"
    else:
        (R / "evidence" / "release_audit.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
    print(
        "V3.5 release checks passed",
        result["assemblies"],
        result["operations"],
        result["probe_instances"],
    )


if __name__ == "__main__":
    import sys

    main(check_only="--check-only" in sys.argv)

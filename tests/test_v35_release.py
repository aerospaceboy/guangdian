"""Portable checks on the shipped files only. No COM launch or hardware access."""

import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1] / "cad" / "fixed_optics_v3_5_clean"


def test_release_from_serialized_sources():
    subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts" / "release_audit.py"), "--check-only"],
        check=True,
        cwd=ROOT,
        env=dict(os.environ, PYTHONUTF8="1"),
    )


def test_frozen_and_spare_counts():
    with (ROOT / "09_完整BOM采购清单" / "V35_BOM.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    assert len({r["编号"] for r in rows}) == len(rows)
    assert sum(int(r["已打印复用数"]) for r in rows) == 22
    assert sum(int(r["需打印数"]) for r in rows) == 81
    assert (
        sum(int(r["数量"]) for r in rows if r["材质/类别"] == "PLA" and r["编号"] != "T19_spare") == 102
    )
    budget = json.loads((ROOT / "evidence/final_validation_v3.json").read_text("utf8"))["mass_budget"]
    assert abs(sum(float(r["合计质量(g)"]) for r in rows) - 1000 * budget["total_mass_kg"]) < 5
    assert budget["total_mass_kg"] <= 10
    quantities = {r["编号"]: int(r["数量"]) for r in rows}
    assert quantities["S18_SeatInsert"] + quantities["S21_ShellInsert"] == 54
    with next((ROOT / "09_完整BOM采购清单").glob("*逐处*.csv")).open(encoding="utf-8-sig") as f:
        joints = list(csv.DictReader(f))
    assert len(joints) == 33 and sum(int(row["数量"]) for row in joints) == 173
    seat = next(j for j in joints if j["BOM图号"] == "B01_Seat")
    assert [float(seat[k]) for k in ("数量", "头下长mm", "至首牙夹厚mm", "穿出螺母mm")] == [
        4,
        35,
        27,
        3,
    ]
    assert all(float(row["进入量mm"]) > 0 for row in joints)
    assert all(float(row["穿出螺母mm"]) > 0 for row in joints if row["穿出螺母mm"])


def test_patch_manifest_and_dxf_match():
    out = ROOT / "10_关键尺寸参数表" / "外罩开孔"
    with next(out.glob("*.csv")).open(encoding="utf-8-sig") as f:
        holes = list(csv.reader(f))[1:]
    assert len(holes) == 40 and len(list(out.glob("*.dxf"))) == 5
    for drawing in out.glob("*.dxf"):
        text = drawing.read_text(encoding="ascii")
        assert text.count("\nLINE\n") == 4
        centers = []
        for record in text.split("\nCIRCLE\n")[1:]:
            data = record.splitlines()
            assert data[2:7:2] == ["10", "20", "40"]
            centers.append((float(data[3]), float(data[5]), float(data[7])))
        expected = [
            (float(r[4]), float(r[5]), float(r[6]) / 2)
            for r in holes
            if r[0] == drawing.stem[:-3] and "待核" not in r[7]
        ]
        assert sorted(centers) == sorted(expected)
    proof = json.loads((ROOT / "evidence" / "sheet_holes.json").read_text("utf8"))
    assert sum(q["dxf_holes"] for q in proof) == 36
    assert sum(q["hold_for_hardware"] for q in proof) == 4
    # Binary records survive Git text normalization and include all selected trays.
    entries = (
        next((ROOT / "16_完整工程ZIP").glob("*补打包_SHA256SUMS.txt")).read_text("utf8").splitlines()
    )
    trays = [line.split("  ", 1) for line in entries if line.endswith(".3mf")]
    assert len(trays) == 14 and all(
        Path(name).name.split("_")[0] not in ("01", "04", "14", "15") for _, name in trays
    )
    for digest, name in trays:
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest


def test_x42s_limits_and_installation_order():
    def evidence(name):
        return json.loads((ROOT / "evidence" / (name + ".json")).read_text("utf8"))

    params = json.loads((ROOT / "parameters.json").read_text("utf8"))
    m = params["motor_drawing"]
    assert (m["model"], params["motor_L"], m["extension"] + m["extension_tol"]) == ("42ZDT48A", 48, 23)
    assert not m["driver_dims_verified"]
    sweep = evidence("sweep_clearance")
    assert [sweep[f"shaft_{l}"]["gap_mm"] for l in (22, 22.5, 23)] == [2.5, 2, 1.5]
    assert [sweep[f"belt_offset_{i:+d}"]["gap_mm"] for i in (-1, 0, 1)] == [0.5, 1.5, 2.5]
    assert sweep["driver_joint_head"]["gap_mm"] == 1.7
    assert sweep["tail_assumptions"]["diameter_mm"] == 6
    assert sweep["left_laser_tail"]["gap_mm"] > 1.3
    assert sweep["right_laser_tail"]["gap_mm"] >= 0.5
    assert sweep["right_tail_4mm_R9"]["gap_mm"] >= 0.8
    assert sweep["rejected_mirror_peak_segment_mm3"] > 1
    assert set(sweep["wire_centerlines_mm"]) == {"A", "B"}
    assert sweep["jaw_withdraw_40"]["gap_mm"] > 0
    stages = evidence("service_checks")["stages"]
    assert all(stages[f"shaft_max_{n:+d}"]["probes"][0]["k"] == "shaft_limit" for n in (-4, 0, 4))
    assert "S18_SeatInsert" not in stages["retainer_before_base"]["parts"]
    assert stages["deck_over_locked_hub"]["probes"][0]["k"] == "hub_path"
    # Inspect the payload that actually ships in the offline viewer.
    import base64
    import re
    import zlib

    viewer = next(ROOT.glob("14_*/*Assembly_Animation.html")).read_text("utf8")
    payload = re.search(r"[A-Za-z0-9+/=]{100000,}", viewer).group()
    _, parts = json.loads(zlib.decompress(base64.b64decode(payload)))
    assert len(parts) == 496
    assert {n for k, n, spin, *_ in parts if k in ("T03_Hub", "S15_Pinch", "S16_Nut") and spin} == {6}
    assert {n for k, n, *_ in parts if k.startswith("A02_")} == {7}
    assert {n for k, n, *_ in parts if k == "T04_Table"} == {8}


def test_kit_hashes_and_slice_settings():
    import zipfile

    package = next((ROOT / "16_完整工程ZIP").glob("*补打包.zip"))
    manifest = next(package.parent.glob("*补打包_SHA256SUMS.txt")).read_text("utf8")
    expected = dict(line.split("  ", 1)[::-1] for line in manifest.splitlines())
    with zipfile.ZipFile(package) as z:
        assert set(z.namelist()) == set(expected)
        for name, digest in expected.items():
            assert hashlib.sha256(z.read(name)).hexdigest() == digest, name
        assert any("A1_试切" in k for k in z.namelist())
    trials = json.loads((ROOT / "evidence/a1_slice.json").read_text("utf8"))["plates"]
    assert len(trials) == 14 and sum(t["count"] for t in trials.values()) == 81
    assert trials["04B"]["support_top_z_mm"] == {"T06_Seat": 15.8, "T21_Cap": 11.1, "T03_Hub": 6.1}
    assert {k for k, t in trials.items() if t["support"]} == {"02", "04B", "14A", "14B"}
    assert {k for k, t in trials.items() if t["layer_mm"] == 0.1} == {
        "02",
        "04B",
        "09",
        "11",
        "12",
        "14A",
        "14B",
    }
    assert all(t["first_layer_mm"] == 0.2 and not t["warning"] for t in trials.values())

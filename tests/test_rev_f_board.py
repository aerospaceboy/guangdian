"""Verify the files a fabricator receives, independently of the EDA session."""

from pathlib import Path
import csv
import hashlib
import itertools
import json
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1] / "hardware/RevF_精简版"
FAB = ROOT / "01_裸板下单/Gerber_Opto3D_RevF.zip"
ALL = ROOT / "02_备料与手焊"
SMT = ROOT / "03_仅贴片"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def parts(path):
    rows = read(path)
    entries = {key: row["编号"] for row in rows for key in row["Designator"].split(",")}
    assert len(entries) == sum(int(row["Quantity"]) for row in rows)
    return entries


def test_manifest_and_order_archive():
    for line in (ROOT / "SHA256SUMS.txt").read_text("utf8").splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
    with zipfile.ZipFile(FAB) as z:
        assert z.testzip() is None
        assert {".GTL", ".GBL", ".GKO", ".GTO", ".GBO", ".GTS", ".GBS", ".GTP"} <= {
            Path(f).suffix for f in z.namelist()
        }
        assert z.read("Drill_PTH_Through.DRL").count(b"G85") == 5
        assert b"C3.50000" in z.read("Drill_NPTH_Through.DRL")
    with zipfile.ZipFile(ROOT / "工程/Opto3D_Switch_F.epro2") as z:
        assert z.testzip() is None
        assert json.loads(z.read("project2.json"))["title"] == "Opto3D_Switch_F"


@pytest.fixture(scope="module")
def probe():
    with zipfile.ZipFile(FAB) as z:
        board = json.loads(z.read("FlyingProbeTesting.json"))
    assert board["lengthUnit"] == "mil"
    assert len({tuple(p[1:4]) for p in board["pins"]["rows"]}) == 154
    return board


def test_bom_and_coordinate_pairs(probe):
    all_parts = parts(ALL / "BOM_All_40.csv")
    surface = parts(SMT / "BOM_SMT_28.csv")
    manual = parts(ALL / "BOM_Hand_THT_12.csv")
    assert len(all_parts) == 40 and len(surface) == 28 and len(manual) == 12
    assert len(set(all_parts.values())) == 28
    assert not surface.keys() & manual.keys() and surface | manual == all_parts
    devices = {item[1]: item[2:] for item in probe["components"]["rows"]}
    assert set(devices) == set(all_parts)
    for accessory, code in {
        "C3": "C22392395",
        "C4": "C98190",
        "C8": "C15850",
        "U2": "C2149820",
        "RN1": "C11394",
        "U5": "C7661",
        "J2": "C42376907",
        "SW1": "C2848932",
    }.items():
        assert all_parts[accessory] == code
    for path, group in [(ALL / "CPL_All_40.csv", all_parts), (SMT / "CPL_SMT_28.csv", surface)]:
        coords = read(path)
        assert len(coords) == len(group) and {r["Designator"] for r in coords} == group.keys()
        for row in coords:
            side, x, y, rot = devices[row["Designator"]]
            assert side == "T" and row["Layer"] == "Top"
            assert int(row["Rotation"]) % 360 == rot % 360
            for axis, value in (("Mid X", x), ("Mid Y", y)):
                assert float(row[axis].removesuffix("mm")) == pytest.approx(
                    value * 0.0254, abs=0.002
                )


def test_power_and_connector_paths(probe):
    pins = {q[1]: q[6] for q in probe["pins"]["rows"]}
    assert [pins[k] for k in ("J1_4", "J1_2", "J1_3", "F1_1", "F1_2")] == [
        "BAT",
        "GND",
        "GND",
        "BAT",
        "FUSED",
    ]
    assert [pins[k] for k in ("K2_3", "F2_1", "U1_1", "C3_1")] == ["SW12"] * 4
    assert pins["U1_3"] == pins["C4_1"] == pins["F4_1"] == "V5"
    assert pins["H2_18"] == pins["C8_1"] == pins["D9_1"] == "BP_5V"
    assert [pins[f"J2_{i}"] for i in (1, 2, 7, 8)] == ["VM", "GND", "X_RX", "X_TX"]
    for i in range(3, 7):
        assert sum(n == pins[f"J2_{i}"] for n in pins.values()) == 1
    assert [pins[f"J{j}_{i}"] for j in (4, 5) for i in (1, 2)] == ["LAS_A", "GND", "LAS_B", "GND"]


def test_actual_125_and_ap2152_truth_table(probe):
    p = {q[1]: q[6] for q in probe["pins"]["rows"]}
    assert p["H2_3"] == p["U2_5"] == p["U2_8"] == "LAS_FLT_N"
    assert p["U2_2"] == p["F4_2"] == "L_SAFE"
    assert p["RN1_1"] == p["U2_1"] == p["U5_7"] == "GND"
    assert {p[f"RN1_{i}"] for i in range(2, 6)} == {"LA", "LB", "EN_A", "EN_B"}
    for a, b in itertools.product((0, 1), repeat=2):
        state = {p[f"RN1_{i}"]: 0 for i in range(2, 6)}
        state.update({p["H2_1"]: a, p["H2_2"]: b})
        for oe, x, y in ((10, 9, 8), (13, 12, 11)):
            if not state[p[f"U5_{oe}"]]:
                state[p[f"U5_{y}"]] = state[p[f"U5_{x}"]]
        state[p["U2_7"]] = state[p["U2_3"]]
        state[p["U2_6"]] = state[p["U2_4"]]
        assert (state[p["J4_1"]], state[p["J5_1"]]) == (a and not b, b and not a)

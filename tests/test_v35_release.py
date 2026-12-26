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
    assert abs(sum(float(r["合计质量(g)"]) for r in rows) - 6321) < 5
    with next((ROOT / "09_完整BOM采购清单").glob("*逐处*.csv")).open(encoding="utf-8-sig") as f:
        joints = list(csv.DictReader(f))
    assert len(joints) == 33 and sum(int(row["数量"]) for row in joints) == 177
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

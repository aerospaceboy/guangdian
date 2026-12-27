"""Physical file identity, snapshot isolation and compatibility with older scans."""

import csv
import io
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction.fusion import Profile
from opto3d.scanning import bundle
from opto3d.scanning.manifest import Scan, iter_profiles


def write_manifest(folder, *, archive=False):
    csv_path = folder / "scan.csv"
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    sources = ["npz_key"] if archive else ["on", "off"]
    writer.writerow(
        ["angle_deg", "laser_id", *sources, "off_frame", "on_frame", "exposure_us", "gain_db"]
    )
    for i in range(360):
        for j, laser in enumerate(("laser_a", "laser_b")):
            values = [bundle.keys(i)[j]] if archive else [f"{i}_{j}.png", f"{i}_off.png"]
            if not archive:
                for v in values:
                    (folder / v).write_bytes(b"placeholder")
            writer.writerow([i, laser, *values, i * 3, i * 3 + j + 1, 2000, 0])
    csv_path.write_bytes(text.getvalue().encode("utf-8-sig"))
    return csv_path


@pytest.mark.parametrize("mode", ["reuse", "path", "hardlink", "lit_as_dark"])
def test_recorded_dark_frame_cannot_be_shared_across_positions(tmp_path, mode):
    f = write_manifest(tmp_path)
    assert len(Scan.read(f).pairs) == 360
    p = tmp_path / "7_off.png"
    if mode == "hardlink":
        p.unlink()
        p.hardlink_to(tmp_path / "5_off.png")
    else:
        (tmp_path / "sub").mkdir()
        name = dict(reuse="5_off.png", path="sub/../5_off.png", lit_as_dark="sub/../7_0.png")[
            mode
        ]
        f.write_bytes(f.read_bytes().replace(b",7_off.png,", ("," + name + ",").encode()))
    with pytest.raises(ValueError, match="复用"):
        Scan.read(f)


def test_legacy_shared_background(tmp_path):
    f = write_manifest(tmp_path)
    rows = list(csv.reader(f.read_text("utf-8-sig").splitlines()))
    with f.open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(rows[0][:4])
        writer.writerows([*r[:3], "0_off.png"] for r in rows[1:])
    scan = Scan.read(f)
    assert scan.pairs[2].left.background == scan.pairs[357].right.background


def packed(folder, z):
    file = folder / "profiles.npz"
    with zipfile.ZipFile(file, "w") as out:
        for i in range(360):
            bundle.add_pair(
                out, i, [Profile(i, k, np.array([[i, j, z]], float)) for j, k in enumerate("ab")]
            )
    return file


@pytest.mark.parametrize("cache", [False, True])
def test_replaced_archive_cannot_bypass_original_integrity(tmp_path, monkeypatch, cache):
    if not cache:
        monkeypatch.setattr(bundle, "CACHE_BYTES", 0)
    f = write_manifest(tmp_path, archive=True)
    file = packed(tmp_path, 10)
    meta = dict(
        status="complete",
        mode="measure",
        format="npz",
        run_id="unit",
        synthetic=True,
        profiles_sha256=bundle.sha256_file(file),
        manifest_sha256=bundle.sha256_file(f),
        positions=360,
        completed=360,
        step_deg=1,
        exposure_us=2000,
        gain_db=0,
    )
    (tmp_path / "session.json").write_text(json.dumps(meta))
    scan = Scan.read(f)
    assert len(list(iter_profiles(scan))) == 720
    packed(tmp_path, 20)
    if cache:
        profiles = list(iter_profiles(scan))
        assert all(f.points_mm[0, 2] == 10 for f in profiles)
    else:
        with pytest.raises(ValueError, match="已改变"):
            next(iter_profiles(scan))
    with pytest.raises(ValueError, match="原记录"):
        Scan.read(f)

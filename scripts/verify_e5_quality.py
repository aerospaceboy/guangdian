"""Check detection, abstention and recovery on a frozen synthetic 720-position scan.

Disturbances are deliberately injected after triangulation. Optical measurements
and physical safety must be checked separately on the assembled instrument.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from benchmark_e4 import ROOT, digest_array, write

sys.path.insert(0, str(ROOT / "src"))
from opto3d import ALGORITHM_VERSION
from opto3d.reconstruction.fusion import Profile, rewind
from opto3d.scanning.calibrations import read_axis
from opto3d.scanning.manifest import Scan, iter_profiles
from opto3d.scanning.analysis import evaluate


def check(samples, out):
    (scan_path,) = samples.glob("01*/scan.csv")
    scan = Scan.read(scan_path)
    assert scan.meta["synthetic"] is True and scan.meta["case"] == "A_cylinder"
    axis = read_axis(scan_path.parent / "calibration/calib_axis.yaml")
    frames = list(iter_profiles(scan))
    truth = json.loads((scan_path.parent / "reference.json").read_text("utf8"))["truth_cm3"]
    assert len(frames) == 1440 and float(scan.step) == 0.5
    out.mkdir(parents=True, exist_ok=False)

    def changed(case):
        for frame in frames:
            xyz = frame.points_mm
            a = frame.angle_deg
            left = frame.laser_id == "laser_a"
            p = rewind(xyz, a, axis) @ axis.basis().T
            patch = np.hypot(p[:, 0] - 12, p[:, 1] - 6)
            if case in ("one_missing", "both_missing") and (case == "both_missing" or left):
                xyz = xyz[patch > 2.0]
            if case in ("dense_high", "dense_low", "both_halves") and left:
                if a < 180 or case == "both_halves":
                    sel = (p[:, 2] > 30) & (np.hypot(p[:, 0] - 14, p[:, 1] - 4) < 11.0)
                    delta = -15.0 if case == "dense_low" else 19.0
                    shifted = xyz[sel] + delta * axis.n + 0.04 * axis.basis()[0]
                    xyz = np.vstack((xyz, shifted))
            if case == "drift" and a >= 180:
                xyz = xyz.copy()
                xyz[(patch < 6) & (p[:, 2] > 30)] += 0.8 * axis.n
            yield Profile(a, frame.laser_id, xyz)

    cases = {}
    for case in (
        "clean",
        "one_missing",
        "both_missing",
        "dense_high",
        "dense_low",
        "both_halves",
        "drift",
    ):
        run = evaluate(
            changed(case),
            axis,
            source="projection test",
            step=scan.step,
            position_count=len(scan.pairs),
            synthetic=True,
            save_cloud=False,
            folder=out / case if case in ("both_missing", "drift", "both_halves") else None,
        )
        r = run.report
        assert not r["correction"]["applied"] and r["synthetic"]
        cases[case] = dict(
            errors_pct=[
                100 * (r[k] / (1000 * truth) - 1)
                for k in ("height_mm3", "slices_mm3", "mesh_mm3")
            ],
            missing_fraction=r["missing_fraction"],
            missing_bound_cm3=r["missing_bound_cm3"],
            height_sha256=digest_array(run.grid.values),
            volume_cm3=r["volume_cm3"],
            warnings=r["warnings"],
            points=r["points"],
            review=r["repeatability"],
            comparison=r.get("echo_sensitivity"),
            compute=r["compute"],
            spread_pct=r["spread_pct"],
        )
        print(case, r["warnings"], flush=True)
        if case == "both_missing":
            j = np.argmin(abs(run.grid.y - 6))
            k = np.argmin(abs(run.grid.x - 12))
            assert np.isnan(run.grid.values[j, k]) and r["review_map"]
            assert any("连续缺测" in s for s in r["warnings"])
            assert (
                r["missing_fraction"] < 0.002 and r["missing_bound_cm3"] < 0.005 * r["volume_cm3"]
            )
            loc = r["repeatability"]["interior_gaps"][0]["center_xy_mm"]
            assert np.linalg.norm(np.asarray(loc) - [12, 6]) < 0.5
        if case == "drift":
            assert any("半圈" in m for m in r["warnings"])
    assert not cases["clean"]["warnings"] and not cases["one_missing"]["warnings"]
    for case in ("dense_high", "dense_low"):
        assert cases[case]["height_sha256"] == cases["clean"]["height_sha256"]
        assert cases[case]["review"]["secondary_echo"]["laser_a"]["removed"] > 1000
    ambiguous = cases["both_halves"]["review"]["secondary_echo"]["laser_a"]
    assert ambiguous["removed"] == 0 and ambiguous["preserved"] > 1000
    if ALGORITHM_VERSION == "E6":
        for name, row in cases.items():
            if name != "both_halves":
                assert row["comparison"] is None
        comparison = cases["both_halves"]["comparison"]
        assert comparison["comparison_only"] and comparison["primary_unchanged"]
        assert comparison["excluded_candidates"] == ambiguous["preserved"]
        assert comparison["newly_missing_cells"] == 0 and comparison["changed_cells"] > 0
        assert (out / "both_halves" / "截面复核.html").is_file()
        assert cases["both_halves"]["warnings"] and comparison["delta_cm3"] < 0
    write(
        out / "quality.json",
        dict(
            algorithm=ALGORITHM_VERSION,
            physical_devices=False,
            synthetic=True,
            sample_sha256=scan.meta["profiles_sha256"],
            truth_cm3=truth,
            cases=cases,
        ),
    )


def check_images(out):
    """Repeat with an extra stripe in the pixels, before computing any 3D coordinates."""
    from verify_e4_echo_images import MODES, project, worker

    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="e5_image_") as temp:
        base = Path(temp)
        calib, details = project(base, out)
        worker(ROOT, base, calib, out)
    rows = json.loads((out / f"{ALGORITHM_VERSION}.json").read_text("utf8"))
    assert not rows["control"]["warnings"]
    assert all(rows[k]["input_digest"] == details[k]["digest"] for k in MODES)
    for key in ("high", "low"):
        row = rows[key]
        assert row["warnings"] and row["echoes"]["laser_a"]["removed"] > 0
        assert max(map(abs, row["errors_pct"])) < 0.3
    uncertain = rows["both_halves"]
    assert uncertain["warnings"] and uncertain["echoes"]["laser_a"]["removed"] == 0
    if ALGORITHM_VERSION == "E6":
        from opto3d.simulation import TRUTHS

        comparison = uncertain["comparison"]
        truth = TRUTHS["A_cylinder"] / 1000
        uncertain["comparison_errors_pct"] = [
            100 * (comparison[k] / truth - 1) for k in ("height_cm3", "slices_cm3", "mesh_cm3")
        ]
        assert comparison["comparison_only"] and comparison["primary_unchanged"]
        assert comparison["newly_missing_cells"] == comparison["newly_observed_cells"] == 0
        assert max(map(abs, uncertain["comparison_errors_pct"])) < 0.1
        assert abs(uncertain["errors_pct"][0]) > 0.5
        assert (out / "image_both_halves" / "截面复核.html").is_file()
    write(
        out / "image_echo.json",
        dict(
            physical_devices=False,
            synthetic=True,
            algorithm=ALGORITHM_VERSION,
            profiles=details,
            cases=rows,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=ROOT / "dist/E4/三件回放")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--images", action="store_true", help="Also test image-level echoes")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    check(args.samples.resolve(), args.out.resolve())
    if args.images:
        check_images(args.out.resolve() / "images")

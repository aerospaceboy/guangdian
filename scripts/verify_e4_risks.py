"""Detect local/common-mode disturbances missed by global agreement alone.

Perturb cloned E3 synthetic camera-coordinate profiles, never the originals.
Runs two isolated Python processes on byte-identical inputs. No live devices.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import json
import sys
import os
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from benchmark_e4 import ROOT, reference, write, digest_array

CASES = (
    "clean",
    "one_beam",
    "both_late",
    "whole_late",
    "view_dropout",
    "dark_both",
    "dense_high",
    "dense_low",
    "repeated_layer",
)


def worker(src, out):
    sys.path.insert(0, str(src / "src"))
    from opto3d import ALGORITHM_VERSION
    from opto3d.reconstruction.fusion import Profile, rewind
    from opto3d.scanning.analysis import evaluate
    from opto3d.scanning.manifest import Scan, iter_profiles
    from opto3d.scanning.calibrations import read_axis

    source = next((ROOT / "dist/E3/三件回放").glob("01*/scan.csv"))
    scan = Scan.read(source)
    assert (
        scan.meta["synthetic"] and scan.meta["case"] == "A_cylinder" and len(scan.pairs) == 720
    )
    axis = read_axis(source.parent / "calibration/calib_axis.yaml")
    profiles = list(iter_profiles(scan))
    truth = json.loads((source.parent / "reference.json").read_text("utf8"))["truth_cm3"]

    def changed(mode):
        for frame in profiles:
            xyz = frame.points_mm.copy()
            a = frame.angle_deg
            p = rewind(xyz, a, axis) @ axis.basis().T
            top = p[:, 2] > 30
            local = top & (np.hypot(p[:, 0] - 12, p[:, 1] - 6) < 6.0)
            left = frame.laser_id == "laser_a"
            if mode == "one_beam" and left:
                xyz[local] += 2.2 * axis.n
            elif mode == "both_late" and a >= 180.0:
                xyz[local] += 0.8 * axis.n
            elif mode == "whole_late" and a >= 180.0:
                xyz[top] += 0.24 * axis.n
            elif mode == "dark_both" or (mode == "view_dropout" and left):
                xyz = xyz[~local]
            elif mode in ("dense_high", "dense_low", "repeated_layer") and left:
                if mode == "repeated_layer" or a < 180.0:
                    area = top & (np.hypot(p[:, 0] - 14, p[:, 1] - 4) < 11.0)
                    shift = -15.0 if mode == "dense_low" else 19.0
                    echo = xyz[area] + shift * axis.n + 0.04 * axis.basis()[0]
                    xyz = np.vstack((xyz, echo))
            yield Profile(a, frame.laser_id, xyz)

    out.mkdir(parents=True, exist_ok=False)
    results = {}
    for mode in CASES:
        folder = (
            out / mode
            if ALGORITHM_VERSION == "E4"
            and mode in ("one_beam", "both_late", "whole_late", "dense_high", "repeated_layer")
            else None
        )
        result = evaluate(
            changed(mode),
            axis,
            source="模拟圆柱 · 复核测试",
            step=0.5,
            position_count=720,
            synthetic=True,
            folder=folder,
            truth=truth * 1000,
            save_cloud=False,
        )
        r = result.report
        assert not r["correction"]["applied"] and r["synthetic"]
        results[mode] = dict(
            volume_cm3=r["volume_cm3"],
            points=r["points"],
            spread_pct=r["spread_pct"],
            absolute_error_pct=r["errors_pct"][0],
            missing_fraction=r["missing_fraction"],
            warnings=r["warnings"],
            bias_mm=r["channel_agreement"]["bias_mm"],
            height_sha256=digest_array(result.grid.values),
            preview_sha256=digest_array(result.cloud),
            repeatability=r.get("repeatability"),
            review_map=r.get("review_map"),
        )
        print(ALGORITHM_VERSION, mode, r["warnings"], flush=True)
    write(out / "results.json", results)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    out = args.out.resolve()
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if args.source:
        return worker(args.source.resolve(), out)
    tests = {}
    with TemporaryDirectory(prefix="e4_optical_checks_") as d:
        for name, src in (("E3", reference(Path(d))), ("E4", ROOT)):
            dest = out / name
            env = dict(os.environ)
            env["PYTHONPATH"] = str(ROOT / "build/opto2-libs")
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    "--source",
                    str(src),
                    "--out",
                    str(dest),
                ],
                cwd=src,
                env=env,
                check=True,
                timeout=240,
            )
            tests[name] = json.loads((dest / "results.json").read_text("utf8"))
    a, b = tests["E3"], tests["E4"]
    for key in CASES[:6]:
        for metric in (
            "height_sha256",
            "preview_sha256",
            "points",
            "volume_cm3",
            "spread_pct",
            "missing_fraction",
        ):
            assert a[key][metric] == b[key][metric], (key, metric)
    for key in ("one_beam", "both_late", "whole_late"):
        assert not a[key]["warnings"] and b[key]["warnings"]
    assert all(not b[k]["warnings"] for k in ("clean", "view_dropout"))
    assert any("缺测" in w for w in b["dark_both"]["warnings"])
    site = b["one_beam"]["repeatability"]["channels"]["regions"][0]
    assert np.linalg.norm(np.array(site["center_xy_mm"]) - [12, 6]) < 0.25
    assert abs(site["median_mm"] - 2.2) < 0.02
    for key, target in (("both_late", 0.8), ("whole_late", 0.24)):
        for half in b[key]["repeatability"]["half_turns"].values():
            difference = (
                half["regions"][0]["median_mm"] if key == "both_late" else half["median_mm"]
            )
            assert abs(difference - target) < 0.01
    for case in ("dense_high", "dense_low"):
        assert b[case]["height_sha256"] == b["clean"]["height_sha256"]
        assert b[case]["points"] == b["clean"]["points"]
        assert b[case]["warnings"] and not a[case]["warnings"]
        assert b[case]["absolute_error_pct"] < a[case]["absolute_error_pct"]
    repeated = b["repeated_layer"]["repeatability"]["secondary_echo"]["laser_a"]
    assert repeated["removed"] == 0 and repeated["preserved"] > 1000
    write(
        out / "risks.json",
        dict(
            versions=tests,
            synthetic=True,
            original_six_outputs_unchanged=True,
            settings=dict(
                center=[12, 6],
                radius_mm=6,
                one_beam_mm=2.2,
                both_late_mm=0.8,
                whole_late_mm=0.24,
                duplicate_patch_center_mm=[14.0, 4.0],
                duplicate_patch_radius_mm=11.0,
                duplicate_high_mm=19.0,
                duplicate_low_mm=-15.0,
                duplicate_offset_camera_mm=0.04,
                notes="Input disturbances applied after triangulation. No hardware.",
            ),
        ),
    )


if __name__ == "__main__":
    main()

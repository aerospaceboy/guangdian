"""Alternate offline measurements of E3 and the fixed E2 software from this project.

Camera files and reference profiles are read-only. No hardware tests are used.
Times include foreground computation only, without file export or visualization.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter_ns
import zipfile

import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.utils.atomic import write_json
from opto3d.scanning.analysis import replay
from opto3d.station.scene import Simulator
from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import load_image
from opto3d.laser import extract_laser_centerline, extract_dual_centerlines, LaserExtractionConfig

E2_ARCHIVE = "4c097fc50c9fb89e8ae9813d7bc5d596dd8d40c214350ad2442ae493b62f55f7"


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def benchmark_one(data, rep):
    try:
        from opto3d.laser._native import backend

        label = backend()
    except ImportError:
        label = "E2"
    cfg = LaserExtractionConfig.from_dict(load_yaml_config("config/laser_stage1.yaml"))
    lens = {}

    def measure(key, fn):
        t = []
        for i in range(13):
            start = perf_counter_ns()
            results = fn()
            if i >= 2:
                t.append((perf_counter_ns() - start) * 1.0e-6)
        checks = []
        for r in results:
            checks.append(
                dict(
                    points=len(r.points_xy),
                    threshold=r.threshold_used,
                    digests={
                        n: digest(np.ascontiguousarray(getattr(r, n)).tobytes())
                        for n in ("diff_map", "mask", "points_xy", "intensities")
                    },
                )
            )
        lens[key] = dict(median_ms=float(np.median(t)), times_ms=t, checks=checks)

    for exposure in (1000, 2000, 5000, 10000, 20000):
        files = [
            data / f"data/raw/stage1_laser_{value}_{exposure}us.png" for value in ("on", "off")
        ]
        if not all(f.is_file() for f in files):
            continue
        on, off = map(load_image, files)
        measure(str(exposure), lambda: (extract_laser_centerline(on, off, cfg),))
    sim = Simulator()
    for i, case in enumerate(("A_cylinder", "B_pockets", "C_freeform")):
        dark, left, right = sim.triplet(27.0 + 78 * i, case)
        measure(case, lambda: extract_dual_centerlines(left, right, dark, cfg))
    records = []
    paths = sorted((data / "dist/E2/三件回放").glob("*/scan.csv"))
    for path in paths:
        # Read once before the measured pass to avoid cold-start disk asymmetry.
        f = path.parent / "profiles.npz"
        file_digest = digest(f.read_bytes())
        timings = []
        for _ in range(rep):
            start = perf_counter_ns()
            result = replay(path, path.parent / "calibration", save_cloud=False)
            elapsed = (perf_counter_ns() - start) / 1.0e9
            r = result.report
            timings.append(dict(seconds=elapsed, stages=r["timing_s"]))
            assert r["synthetic"] and r["replayed"] and not r["correction"]["applied"]
        records.append(
            dict(
                sample=path.parent.name,
                sha256=file_digest,
                median_s=float(np.median([q["seconds"] for q in timings])),
                timing=timings,
                volume_cm3=r["volume_cm3"],
                points=r["points"],
                warnings=r["warnings"],
                triad_mm3=[r[k] for k in ("height_mm3", "slices_mm3", "mesh_mm3")],
            )
        )
    return dict(backend=label, threads=cv2.getNumThreads(), sensor=lens, replay=records)


def compare(out, data, reference, reps):
    if digest(reference.read_bytes()) != E2_ARCHIVE:
        raise ValueError("Use the preserved E2 release ZIP from this project")
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="op3_perf_") as d:
        with zipfile.ZipFile(reference) as z:
            z.extractall(d)
        old = Path(d) / "Opto3D-E2/scripts" / Path(__file__).name
        shutil.copyfile(Path(__file__), old)
        samples = {"E2": [], "E3": []}
        for j in range(reps):
            for key in (["E2", "E3"] if j % 2 == 0 else ["E3", "E2"]):
                script = old if key == "E2" else Path(__file__).resolve()
                log = out / f"{key}_{j+1}.json"
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(script),
                        "--data",
                        str(data),
                        "--out",
                        str(log),
                        "--single",
                        "--reps",
                        "1",
                    ],
                    cwd=script.parents[1],
                    env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                    check=True,
                    timeout=200,
                )
                samples[key].append(json.loads(log.read_text("utf8")))
                print("finished", key, j + 1, flush=True)
        sensors = {}
        for name, ref in samples["E2"][0]["sensor"].items():
            row = {}
            for key, items in samples.items():
                checks = [s["sensor"][name] for s in items]
                if any(x["checks"] != ref["checks"] for x in checks):
                    raise AssertionError(f"Raw sensor output differs: {name}")
                row[key + "_median_ms"] = float(
                    np.median([x for m in checks for x in m["times_ms"]])
                )
            sensors[name] = dict(
                row,
                speedup=row["E2_median_ms"] / row["E3_median_ms"],
                points=[r["points"] for r in ref["checks"]],
                pixel_exact=True,
            )
        scans = []
        for i, ref in enumerate(samples["E2"][0]["replay"]):
            row = {}
            for key, items in samples.items():
                q = [c["replay"][i] for c in items]
                if any(v["sha256"] != ref["sha256"] for v in q):
                    raise ValueError("Changed replay input")
                row[key + "_s"] = float(np.median([v["median_s"] for v in q]))
                row[key + "_cm3"] = q[0]["volume_cm3"]
                row[key + "_points"] = q[0]["points"]
            scans.append(dict(row, sample=ref["sample"], speedup=row["E2_s"] / row["E3_s"]))
        report = dict(
            source_zip=E2_ARCHIVE,
            repetitions=reps,
            image_trials=11 * reps,
            hardware=False,
            sensors=sensors,
            replays=scans,
            measurements=samples,
        )
        write_json(out / "comparison.json", report)
        print("sensor gain", [(k, round(v["speedup"], 2)) for k, v in sensors.items()])
        print("replay gain", [(v["sample"], round(v["speedup"], 2)) for v in scans])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--reference", type=Path, default=ROOT / "dist/Opto3D_E2_source.zip")
    cli.add_argument("--data", type=Path, default=ROOT)
    cli.add_argument("--reps", type=int, default=3)
    cli.add_argument(
        "--single", action="store_true", help="Measure current code only and write one JSON file"
    )
    args = cli.parse_args()
    if args.reps < 1 or not __debug__:
        cli.error("Use at least one run with assertions enabled")
    if args.single:
        if args.out.exists():
            cli.error("Select a new result filename")
        write_json(args.out, benchmark_one(args.data, args.reps))
    else:
        compare(args.out.resolve(), args.data.resolve(), args.reference, args.reps)

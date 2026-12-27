"""Alternate frozen E3 source, E4 CPU and E4 CUDA on identical offline data.

Single stripe: five real exposure pairs. Dual stripe: stationary synthetic
triplets. Volume: archived full simulated revolutions. Disk export excluded.
"""

from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
E3_SOURCE = "36740a5847fd3f7b4613a4dcba2e8fec95e610362da48a48b713df4d0968eed1"
MODES = ("E3", "E4_CPU", "E4_CUDA")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def digest_array(a):
    return sha(np.ascontiguousarray(a).tobytes())


def worker(src, mode, out, *, samples=None):
    sys.path.insert(0, str(src / "src"))
    os.environ["OPTO3D_COMPUTE"] = "cuda" if mode.endswith("_CUDA") else "cpu"
    import cv2
    import opto3d
    from opto3d.laser import (
        _native,
        extract_dual_centerlines,
        extract_laser_centerline,
        LaserExtractionConfig,
    )
    from opto3d.scanning.analysis import replay
    from opto3d.station.scene import Simulator
    from opto3d.utils.config_loader import load_yaml_config
    from opto3d.utils.image_io import load_image

    assert Path(opto3d.__file__).resolve().is_relative_to(src)
    assert opto3d.ALGORITHM_VERSION == mode[:2] and _native.library() is not None
    settings = LaserExtractionConfig.from_dict(
        load_yaml_config(src / "config/laser_stage1.yaml")
    )
    speed = {}

    def time_image(key, fn):
        samples = []
        for i in range(13):
            start = perf_counter_ns()
            images = fn()
            elapsed = (perf_counter_ns() - start) * 1e-6
            if i >= 2:
                samples.append(elapsed)
        proofs = []
        for index, r in enumerate(images):
            proofs.append(
                dict(
                    n=len(r.points_xy),
                    threshold=r.threshold_used,
                    **{
                        k: digest_array(getattr(r, k))
                        for k in ("diff_map", "mask", "points_xy", "intensities")
                    },
                )
            )
            if key.isdigit():
                np.save(
                    out.with_name(out.stem + "_" + key + ".npy"),
                    r.points_xy,
                    allow_pickle=False,
                )
        speed[key] = dict(ms=samples, median_ms=statistics.median(samples), proofs=proofs)

    for exposure in (1000, 2000, 5000, 10000, 20000):
        a, b = [
            load_image(ROOT / f"data/raw/stage1_laser_{tag}_{exposure}us.png")
            for tag in ("on", "off")
        ]
        time_image(str(exposure), lambda: (extract_laser_centerline(a, b, settings),))
    sim = Simulator()
    for key, angle in zip(("A_cylinder", "B_pockets", "C_freeform"), (27.0, 105.0, 183.0)):
        dark, a, b = sim.triplet(angle, key)
        time_image(key, lambda: extract_dual_centerlines(a, b, dark, settings))
    init = None
    if mode.endswith("_CUDA"):
        from opto3d.utils.cuda_driver import get_driver

        t = perf_counter_ns()
        driver = get_driver()
        init = dict(name=driver.name, initialization_ms=(perf_counter_ns() - t) * 1e-6)

    full = []
    for path in sorted((samples or ROOT / "dist/E3/三件回放").glob("*/scan.csv")):
        archive_digest = sha((path.parent / "profiles.npz").read_bytes())
        t = perf_counter_ns()
        result = replay(path, path.parent / "calibration", save_cloud=False)
        seconds = (perf_counter_ns() - t) * 1.0e-9
        r = result.report
        assert r["synthetic"] and r["replayed"] and not r["correction"]["applied"]
        assert r["positions"] == 720 and not r["warnings"]
        if mode.endswith("_CUDA"):
            assert all(r["compute"][k] == "cuda" for k in ("echo", "neighbors", "surface")), r[
                "compute"
            ]
        if mode.endswith("_CPU"):
            assert all(r["compute"][k] == "cpu" for k in ("echo", "neighbors", "surface"))
        full.append(
            dict(
                name=path.parent.name,
                seconds=seconds,
                stages=r["timing_s"],
                compute=r.get("compute", {}),
                outputs=dict(
                    source=archive_digest,
                    points=r["points"],
                    triad_mm3=[r[k] for k in ("height_mm3", "slices_mm3", "mesh_mm3")],
                    missing=r["missing_fraction"],
                    warnings=r["warnings"],
                    quality=r["channel_agreement"],
                    xyz_preview_sha256=digest_array(result.cloud),
                    height_sha256=digest_array(result.grid.values),
                ),
            )
        )
    assert len(full) == 3
    capabilities = _native.verified_features() if mode != "E3" else None
    write(
        out,
        dict(
            mode=mode,
            images=speed,
            replays=full,
            initialization=init,
            verified_pixels=capabilities,
            cpu_library=_native.backend(),
            cv_threads=cv2.getNumThreads(),
            camera_io=False,
            motor_io=False,
        ),
    )


def reference(dest):
    archive = ROOT / "dist/Opto3D_E3_source.zip"
    if sha(archive.read_bytes()) != E3_SOURCE:
        raise ValueError("E3 source ZIP differs from the preserved release")
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)
    src = dest / "Opto3D-E3"
    subprocess.run(
        [sys.executable, "-B", str(src / "scripts/build_optics.py")], check=True, cwd=src
    )
    return src


def compare(out, cycles):
    out.mkdir(parents=True, exist_ok=False)
    rows = {k: [] for k in MODES}
    with TemporaryDirectory(prefix="op3d_e4_") as d:
        ref = reference(Path(d))
        for j in range(cycles):
            order = MODES[j % 3 :] + MODES[: j % 3]
            if j >= 3 and (j // 3) % 2:
                order = order[::-1]
            for m in order:
                src = ref if m == "E3" else ROOT
                path = out / f"{m}_{j+1}.json"
                env = dict(os.environ)
                for key in ("PYTHONPATH", "OPTO3D_DISABLE_NATIVE", "OPTO3D_DISABLE_CUDA"):
                    env.pop(key, None)
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(Path(__file__).resolve()),
                        "--source",
                        str(src),
                        "--mode",
                        m,
                        "--out",
                        str(path),
                    ],
                    check=True,
                    cwd=src,
                    timeout=200,
                    env=env,
                )
                row = json.loads(path.read_text("utf8"))
                rows[m].append(row)
                print(
                    m,
                    j + 1,
                    round(row["images"]["2000"]["median_ms"], 3),
                    round(sum(x["seconds"] for x in row["replays"]), 3),
                    flush=True,
                )
    first = rows["E3"][0]
    keys = list(first["images"])
    coord = {}
    all_images = {}
    for k in keys:
        checks = first["images"][k]["proofs"]
        for runs in rows.values():
            for row in runs:
                if row["images"][k]["proofs"] != checks:
                    raise AssertionError((row["mode"], k))
        if k.isdigit():
            expected = np.load(out / f"E3_1_{k}.npy", allow_pickle=False)
            coord[k] = max(
                float(np.max(np.abs(np.load(f, allow_pickle=False) - expected)))
                for f in out.glob("*_" + k + ".npy")
            )
        all_images[k] = dict(
            points=[item["n"] for item in checks],
            median_ms={
                m: statistics.median(t for r in runs for t in r["images"][k]["ms"])
                for m, runs in rows.items()
            },
        )
    for runs in rows.values():
        for row in runs:
            assert [x["outputs"] for x in row["replays"]] == [
                x["outputs"] for x in first["replays"]
            ]
    totals = {
        m: [sum(r["seconds"] for r in run["replays"]) for run in runs]
        for m, runs in rows.items()
    }
    stages = {
        m: {
            k: statistics.median(sum(r["stages"][k] for r in run["replays"]) for run in runs)
            for k in first["replays"][0]["stages"]
        }
        for m, runs in rows.items()
    }
    report = dict(
        cycles=cycles,
        reference_sha256=E3_SOURCE,
        device=rows["E4_CUDA"][0]["initialization"]["name"],
        verified_pixels=rows["E4_CPU"][0]["verified_pixels"],
        fresh_driver_ms=[r["initialization"]["initialization_ms"] for r in rows["E4_CUDA"]],
        image_warmups_per_cycle=2,
        timed_calls_per_cycle=11,
        all_images_exact=True,
        max_absolute_coordinate_delta_px=coord,
        images=all_images,
        replay_total_seconds=totals,
        median_total_seconds={m: statistics.median(v) for m, v in totals.items()},
        median_stage_seconds=stages,
        all_replay_outputs_exact=True,
        common_outputs=[x["outputs"] for x in first["replays"]],
    )
    write(out / "comparison.json", report)
    print(report["median_total_seconds"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cycles", type=int, default=3)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--mode", choices=MODES)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if not __debug__ or args.cycles <= 0:
        cli.error("Positive cycles and enabled assertions required")
    if args.mode:
        worker(args.source.resolve(), args.mode, args.out.resolve())
    else:
        compare(args.out.resolve(), args.cycles)

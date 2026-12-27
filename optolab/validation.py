"""Independent optical image generation for P1 experiments and reproducible demos."""

from __future__ import annotations
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import cv2
import numpy as np

from . import ROOT
from .precision import analyse, pair

sys.path.insert(0, str(ROOT / "scripts"))
from verify_generalization import Frames, OBJECTS
from verify_image_scan import run as prepare
from opto3d.scanning.calibrations import CalibrationStore, Rig
from opto3d.simulation import ALL_TARGETS
from opto3d.station.scene import Simulator
from opto3d.utils.atomic import write_json

NAMES = {
    "ellipse": "椭圆起伏面",
    "disc": "偏心圆盘",
    "annulus": "偏心通孔",
    "block": "旋转方体",
    "recesses": "旋转孔槽件",
}


def simulation_rig():
    # A private synthetic calibration, never installed into either application.
    with TemporaryDirectory(prefix="lab_optics_") as folder:
        base = Path(folder)
        prepare(base, prepare_only=True)
        return Rig.load(CalibrationStore(base / "synthetic-only").current)


def simulation(
    case="ellipse",
    *,
    rig=None,
    phase=0.0,
    seed=61125,
    step=0.5,
    workers=3,
    progress=lambda *_: None,
    check=lambda: None,
    illumination=1.0,
):
    """Use full-resolution images. Compare to analytical volume only AFTER both estimates."""
    if (
        case not in set(OBJECTS) | set(ALL_TARGETS)
        or step not in (0.25, 0.5)
        or not 1 <= workers <= 4
    ):
        raise ValueError("未知工件或测试条件")
    start = perf_counter()
    progress("准备模拟光路", 0, 0)
    if rig is None:
        rig = simulation_rig()
    check()
    n = round(360 / step)
    scene = Frames(seed, phase) if case in OBJECTS else Simulator()

    def at(i):
        theta = float(i * step)
        if case in OBJECTS:
            dark = scene.dark
            a, b = (scene.lit(case, theta, k) for k in (0, 1))
        else:
            dark, a, b = scene.triplet(theta, case)
        if illumination != 1.0:
            for img in (a, b):
                value = img[:, :, 2].astype(np.float32) - dark[:, :, 2]
                img[:, :, 2] = np.rint(
                    np.clip(dark[:, :, 2] + value * illumination, 0, 255)
                ).astype("u1")
        return pair(theta, dark, a, b, rig)

    def projected():
        with ThreadPoolExecutor(workers, thread_name_prefix="photons") as pool:
            queue = deque()
            k = 0
            try:
                for i in range(n):
                    check()
                    while len(queue) < workers and k < n:
                        queue.append(pool.submit(at, k))
                        k += 1
                    yield from queue.popleft().result()
                    progress("合成与提取光条", i + 1, n)
            finally:
                for t in queue:
                    t.cancel()

    result = analyse(
        projected(),
        rig.axis,
        step=step,
        synthetic=True,
        started=start,
        progress=progress,
        check=check,
    )
    truth = float(OBJECTS[case][0] if case in OBJECTS else ALL_TARGETS[case]) / 1000.0
    return result, truth


def evaluate_case(case, rig, phase, seed, step, illumination, workers):
    r, truth = simulation(
        case, rig=rig, phase=phase, seed=seed, step=step, workers=workers, illumination=illumination
    )

    def pct(v):
        return 100.0 * (v / truth - 1.0)

    keys = ("height_mm3", "slices_mm3", "mesh_mm3")
    return dict(
        case=case,
        phase=phase,
        seed=seed,
        step=step,
        illumination=illumination,
        truth_cm3=truth,
        base_cm3=r.base.report["volume_cm3"],
        selected_cm3=r.candidate_cm3,
        base_pct=pct(r.base.report["volume_cm3"]),
        selected_pct=pct(r.candidate_cm3),
        base_triad_pct=[pct(r.base.report[k] / 1000) for k in keys],
        optical_triad_pct=[pct(r.optical.report[k] / 1000) for k in keys],
        radial_cm3=r.polar.value_cm3,
        radial_status=r.polar.status,
        gap_pct=r.polar.boundary_gap_pct,
        channel_difference_pct=r.polar.channel_difference_pct,
        method=r.selected,
        reason=r.reason,
        warnings=r.notes,
        seconds=r.elapsed,
        changed_endpoints=r.shifts,
        changed_profiles=r.adjusted_frames,
        baseline_missing=r.base.report["missing_fraction"],
        optical_missing=r.optical.report["missing_fraction"],
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    cli.add_argument(
        "--group", choices=("reference", "independent", "reserved", "all"), default="all"
    )
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    rig = simulation_rig()
    names = tuple(OBJECTS)
    groups = {
        "reference": [(k, 0.0, 61125, 0.5, 1.0) for k in ALL_TARGETS],
        "independent": [
            (k, phase, seed, step, 1.0)
            for phase, seed, step in [
                (0.0, 61125, 0.5),
                (17.75, 78003, 0.5),
                (48.125, 120527, 0.5),
                (93.375, 271828, 0.5),
                (93.375, 271828, 0.25),
            ]
            for k in names
        ],
        # New poses, independent random textures and non-unit illumination.
        "reserved": [
            (k, phase, seed, 0.5, gain)
            for phase, seed, gain in [
                (25.625, 785551, 0.86),
                (127.375, 132669, 1.1),
                (211.0625, 518910, 0.93),
            ]
            for k in names
        ],
    }
    for group, cases in groups.items():
        if args.group not in ("all", group):
            continue
        rows = []
        for i, opts in enumerate(cases, 1):
            k, phase, seed, step, factor = opts
            row = evaluate_case(k, rig, phase, seed, step, factor, args.workers)
            rows.append(row)
            write_json(args.out / f"{group}_{i:02d}.json", row)
            print(
                group,
                i,
                k,
                round(row["base_pct"], 5),
                "->",
                round(row["selected_pct"], 5),
                row["method"],
                row["reason"],
                flush=True,
            )
        old = np.abs([q["base_pct"] for q in rows])
        new = np.abs([q["selected_pct"] for q in rows])
        write_json(
            args.out / f"{group}.json",
            dict(
                synthetic=True,
                hardware=False,
                group=group,
                runs=rows,
                mean_abs_pct=[float(old.mean()), float(new.mean())],
                max_abs_pct=[float(old.max()), float(new.max())],
                improved=int((new + 1.0e-9 < old).sum()),
                unchanged=int((abs(new - old) <= 1.0e-9).sum()),
                worsened=int((new > old + 1.0e-9).sum()),
            ),
        )


if __name__ == "__main__":
    main()

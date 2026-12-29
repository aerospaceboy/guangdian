"""Offline geometry benchmark. Optical simulation and extraction are untimed."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import cv2

from . import VERSION, precision, validation

CASES = {
    "block": ("block", 0.0, 61125, 0.5),
    "ellipse": ("ellipse", 0.0, 61125, 0.5),
    "annulus": ("annulus", 0.0, 61125, 0.5),
    "slot": ("recesses", 48.125, 61125, 0.5),
    "disc": ("disc", 73.77, 65438, 0.5),
    "dense": ("ellipse", 25.123, 63765, 0.25),
}


def benchmark(name, rig, repeats):
    case, phase, seed, step = CASES[name]
    elapsed = []
    radial = []

    def replay(stream, axis, **kwargs):
        # Materialize once. Never time disk I/O, simulation or image processing.
        pairs = list(stream)
        for attempt in range(repeats + 1):
            stages = {}

            def tick(stage, *_):
                stages[stage] = perf_counter()

            start = perf_counter()
            result = precision.analyse(pairs, axis, step=step, synthetic=True, progress=tick)
            stop = perf_counter()
            signature = (
                result.selected,
                result.candidate_cm3,
                result.notes,
                hashlib.sha256(result.base.grid.values.tobytes()).hexdigest(),
                hashlib.sha256(result.optical.grid.values.tobytes()).hexdigest(),
            )
            if not attempt:
                reference = signature
                continue
            if signature != reference:
                raise RuntimeError(f"重复运行结果不一致：{name}")
            elapsed.append(round(1000 * (stop - start), 3))
            if "径向截面复核" in stages:
                end = stages.get("测量轮廓边界", stop)
                radial.append(round(1000 * (end - stages["径向截面复核"]), 3))
        return result

    # The validation generator computes analytical truth only after replay.
    with patch.object(validation, "analyse", replay):
        result, truth = validation.simulation(
            case, rig=rig, workers=4, phase=phase, seed=seed, step=step
        )
    return dict(
        shape=case,
        phase_deg=phase,
        seed=seed,
        step_deg=step,
        points=result.optical.report["points"],
        method=result.selected,
        warnings=result.notes,
        radial_status=result.polar.status,
        compute=result.optical.report["compute"],
        truth_cm3=truth,
        result_cm3=result.candidate_cm3,
        error_pct=abs(result.candidate_cm3 / truth - 1) * 100,
        elapsed_ms=elapsed,
        radial_ms=radial,
        median_ms=median(elapsed),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--case", choices=CASES, action="append")
    cli.add_argument("--repeats", type=int, default=5)
    args = cli.parse_args()
    if args.repeats < 1 or args.out.exists():
        cli.error("需要正整数重复次数和新输出文件")
    cv2.setNumThreads(1)
    rig = validation.simulation_rig()
    samples = {}
    for name in dict.fromkeys(args.case or CASES):
        row = samples[name] = benchmark(name, rig, args.repeats)
        print(name, row["median_ms"], "ms", row["method"], flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as f:
        json.dump(
            dict(version=VERSION, hardware=False, samples=samples),
            f,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )


if __name__ == "__main__":
    main()

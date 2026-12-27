"""Compare with the frozen repository baseline on untouched local RAW pairs."""

import json
from pathlib import Path
import subprocess
import sys
import time
import types

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.laser import extractor
from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import load_image


def benchmark(baseline="948cb81"):
    if baseline not in ("948cb81", "d808ba6"):
        raise ValueError("Unknown frozen baseline")
    ref = f"{baseline}:src/opto3d/laser/extractor.py"
    code = subprocess.check_output(["git", "show", ref], cwd=ROOT)
    old = types.ModuleType("frozen_extractor")
    sys.modules[old.__name__] = old
    exec(compile(code, ref, "exec"), old.__dict__)
    cfg = extractor.LaserExtractionConfig.from_dict(
        load_yaml_config("config/laser_stage1.yaml")
    )
    report = {}
    for exposure in [1000, 2000, 5000, 10000, 20000]:
        pair = [
            load_image(ROOT / f"data/raw/stage1_laser_{s}_{exposure}us.png")
            for s in ("on", "off")
        ]
        times = {"baseline": [], "new": []}
        models = {"baseline": old, "new": extractor}
        results = {}
        warmup = 3 if baseline == "d808ba6" else 1
        error = 0.0
        for i in range(warmup + 11):
            for name in list(models)[:: (-1 if i % 2 else 1)]:
                start = time.perf_counter_ns()
                result = models[name].extract_laser_centerline(*pair, cfg)
                elapsed = (time.perf_counter_ns() - start) * 1e-6
                if i >= warmup:
                    times[name].append(round(elapsed, 4))
                results[name] = result
            a, b = (results[k].points_xy for k in ("baseline", "new"))
            assert len(a) == len(b) > 0, (exposure, len(a), len(b))
            error = max(error, float(np.linalg.norm(a - b, axis=1).max()))
            assert error < 1e-3, (exposure, error)
            if baseline == "d808ba6":
                for field in (
                    "points_xy",
                    "mask",
                    "diff_map",
                    "threshold_used",
                    "intensities",
                ):
                    assert np.array_equal(
                        getattr(results["baseline"], field),
                        getattr(results["new"], field),
                    ), field
        orig, current = (float(np.median(t)) for t in times.values())
        row = dict(
            points=len(a),
            max_delta_px=float(error),
            old_ms=orig,
            median_ms=current,
            speedup=orig / current,
        )
        print(exposure, row, flush=True)
        report[exposure] = {**row, "samples_ms": times}
    if baseline == "948cb81":
        assert all(r["median_ms"] < 40 and r["speedup"] >= 4 for r in report.values())
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--baseline", choices=["948cb81", "d808ba6"], default="948cb81")
    args = parser.parse_args()
    out = args.output
    text = json.dumps(benchmark(args.baseline), indent=2) + "\n"
    if out:
        out.write_text(text, "utf8")
    else:
        print(text)

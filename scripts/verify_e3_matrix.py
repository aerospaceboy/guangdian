"""Run the E3 regression matrix against the active algorithms. Virtual inputs only."""

from __future__ import annotations
import argparse
from pathlib import Path
import sys
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.laser._native import backend
from opto3d import ALGORITHM_VERSION
from opto3d.scanning.capture import storage_bytes
from opto3d.station.specimens import GAUGE, TWIN
from opto3d.utils.atomic import write_json
from verify_station_loop import test_session as verify

# Label, model, direction, angular spacing, format and disturbance.
RUNS = [
    ("offset", "A_cylinder", 1, 0.5, "npz", "offset"),
    ("free", "C_freeform", 1, 0.5, "npz", "none"),
    ("through", "B_through", 1, 0.5, "npz", "none"),
    ("gauge", GAUGE, 1, 0.5, "npz", "none"),
    ("overhang", TWIN, -1, 0.5, "npz", "none"),
    ("cube", "A_cube", -1, 0.5, "npz", "none"),
    ("disc", "A_cylinder", 1, 0.5, "npz", "none"),
    ("cone", "A_cone", 1, 0.5, "npz", "none"),
    ("pockets", "B_pockets", -1, 0.5, "npz", "none"),
    ("noise", "C_freeform", -1, 0.5, "npz", "noise"),
    ("glare", "B_pockets", 1, 0.5, "npz", "glare"),
    ("shadow", "A_cylinder", 1, 0.5, "npz", "dark_patch"),
    ("csv", "B_pockets", -1, 0.5, "csv", "none"),
    ("preview", "A_cone", -1, 1.0, "png", "none"),
    ("dense", "B_pockets", 1, 0.25, "npz", "none"),
    ("dense_free", "C_freeform", -1, 0.25, "npz", "none"),
    ("bmp", "B_through", -1, 0.5, "bmp", "none"),
]


def audit(row):
    report = row["live"]
    assert report["synthetic"] and not row["physical_devices"] and row["replay_identical"]
    assert report["acquisition"]["completed"] == round(360 / row["step"])
    assert row["total_pulses"] == 14400 and row["frames"] == 3 * round(360 / row["step"])
    assert report["algorithm"] == ALGORITHM_VERSION and not report["correction"]["applied"]
    assert report["acquisition"]["acquisition_algorithm"] == ALGORITHM_VERSION
    if row["case"] == TWIN:
        assert any("倒扣" in w for w in report["warnings"])
        assert any("缺测" in w for w in report["warnings"])
    elif row["case"] == GAUGE:
        assert max(map(abs, row["errors_pct"])) < 0.5 and not report["warnings"]
    elif row["step"] == 1:
        assert len(report["warnings"]) == 1 and "预览" in report["warnings"][0]
    if row["case"] == "A_cone":
        assert report["channel_agreement"]["paired_tangent_cells"] > 1000
        assert abs(report["channel_agreement"]["bias_mm"]) < 0.1


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="New evidence directory")
    cli.add_argument(
        "--include-bmp",
        action="store_true",
        help="Additionally write and replay 10.08 GB of temporary BMPs",
    )
    cli.add_argument("--only", nargs="+", choices=[item[0] for item in RUNS])
    cli.add_argument("--scratch", type=Path, default=None, help="Directory for temporary captures")
    opts = cli.parse_args()
    opts.out.mkdir(parents=True, exist_ok=False)
    if opts.scratch:
        opts.scratch.mkdir(parents=True, exist_ok=True)
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    successes = []
    rejected = []
    for name, shape, sign, step, fmt, stress in RUNS:
        if opts.only and name not in opts.only:
            continue
        if name == "bmp" and not (opts.include_bmp or opts.only):
            continue
        try:
            with tempfile.TemporaryDirectory(prefix="e3_scan_", dir=opts.scratch) as f:
                if shutil.disk_usage(f).free < storage_bytes(step, fmt=fmt) + 900_000_000:
                    raise OSError(f"Insufficient free space for {name}")
                row = verify(Path(f), step, shape, sign, fmt, stress=stress)
                audit(row)
            row.update(run=name, pixel_backend=backend())
            write_json(opts.out / (name + ".json"), row)
            successes.append(name)
            print(
                "PASS",
                name,
                [round(x, 5) for x in row["errors_pct"]],
                row["live"]["warnings"],
                flush=True,
            )
        except Exception as exc:
            import traceback

            traceback.print_exc()
            rejected.append({"name": name, "error": repr(exc)})
            print("FAIL", name, repr(exc), flush=True)
    write_json(opts.out / "status.json", dict(passed=successes, failed=rejected, hardware=False))
    if not successes or rejected:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

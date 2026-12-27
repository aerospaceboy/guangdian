"""Offline scan replay, synthetic benchmark and measured-axis fitting. No hardware I/O."""

import argparse
import json
from pathlib import Path
import sys
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.calibration.axis_calib import calibrate_axis
from opto3d.scanning.calibrations import Rig, check_axis
from opto3d.scanning.manifest import Scan, iter_profiles
from opto3d.scanning.analysis import replay, simulate
from opto3d.simulation import ALL_TARGETS
from opto3d.utils.atomic import write_json


def _configuration(manifest, override=None):
    snapshot = Path(manifest).parent / "calibration"
    return Path(override) if override else (snapshot if snapshot.is_dir() else ROOT / "config")


def read_profiles(manifest, configuration=None, workers=2):
    """Compatibility entry point for raw or metric full-circle manifests."""
    scan = Scan.read(manifest)
    rig = (
        Rig.load(_configuration(manifest, configuration), need_axis=False) if scan.images else None
    )
    yield from iter_profiles(scan, rig, workers=workers)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument(
        "--fit-axis", type=Path, help="NPZ with angles_deg, tracks_mm and platform_mm"
    )
    inputs.add_argument("--manifest", type=Path)
    inputs.add_argument("--synthetic", choices=tuple(ALL_TARGETS))
    parser.add_argument(
        "--axis", type=Path, help="Override the axis YAML or set the axis fit destination"
    )
    parser.add_argument(
        "--calibration-dir", type=Path, help="Override scan-local calibration directory"
    )
    parser.add_argument("--output", type=Path, help="Result JSON (also printed to stdout)")
    parser.add_argument(
        "--artifacts", type=Path, help="Create a NEW directory with report, PLY and height map"
    )
    parser.add_argument("--radius", type=float, default=90, help="Measurement radius in mm")
    parser.add_argument("--pitch", type=float, default=0.2)
    parser.add_argument(
        "--support",
        type=float,
        help="Set fixed support in mm (default 0.26 with angular spacing compensation)",
    )
    parser.add_argument(
        "--step",
        type=float,
        choices=(0.25, 0.5, 1),
        default=0.25,
        help="Synthetic scan step in degrees",
    )
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args(argv)
    try:
        if args.fit_axis:
            with np.load(args.fit_axis, allow_pickle=False) as a:
                # Preserve the desktop's simulation boundary when using the
                # command line. Older unmarked external three-array archives
                # remain readable, subject to the same geometric validation.
                origin = {}
                if "origin_json" in a.files:
                    origin = json.loads(a["origin_json"].item())
                elif (args.fit_axis.parent / "session.json").is_file():
                    origin = json.loads(
                        (args.fit_axis.parent / "session.json").read_text("utf-8-sig")
                    )
                if not isinstance(origin, dict):
                    raise ValueError("无效的转轴数据来源")
                if origin.get("synthetic") or origin.get("serial") in (
                    "SIM-E2",
                    "SIMULATOR",
                    "SIMULATED-OPTICS",
                ):
                    if not args.axis or args.axis.resolve().is_relative_to(
                        (ROOT / "config").resolve()
                    ):
                        raise ValueError("模拟转轴禁止写入实机配置，请用 --axis 指定独立的离线文件")
                axis = calibrate_axis(
                    a["angles_deg"], a["tracks_mm"], a["platform_mm"], toward_camera=True
                )
            check_axis(axis)
            destination = args.axis or ROOT / "config/calib_axis.yaml"
            axis.save(destination)
            print(destination.read_text("utf8"))
            return 0
        options = dict(
            folder=args.artifacts,
            pitch=args.pitch,
            support=0.26 if args.support is None else args.support,
            adapt=args.support is None,
        )
        if args.synthetic:
            result = simulate(args.synthetic, args.step, **options)
        else:
            result = replay(
                args.manifest,
                _configuration(args.manifest, args.calibration_dir),
                axis_path=args.axis,
                radius=args.radius,
                workers=args.workers,
                **options,
            )
        if args.output:
            write_json(args.output, result.report)
        print(json.dumps(result.report, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
        print(f"无法完成测量 · {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

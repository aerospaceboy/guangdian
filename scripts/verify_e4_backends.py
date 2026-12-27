"""Offline CPU/CUDA parity check for ordered, full-size, double-precision point clouds.

The additional integration check uses independent CPU and CUDA copies of the
input, including deliberately missing samples. No live acquisition or exports.
"""

from __future__ import annotations
import argparse
from contextlib import contextmanager
from pathlib import Path
import sys
import os

import numpy as np
from benchmark_e4 import ROOT, digest_array, write

sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction.fusion import fuse
from opto3d.scanning.manifest import Scan, iter_profiles
from opto3d.scanning.calibrations import read_axis
from opto3d.volume.pipeline import measure
from opto3d.simulation import scan as simulate


@contextmanager
def mode(name):
    initial = os.environ.get("OPTO3D_COMPUTE")
    os.environ["OPTO3D_COMPUTE"] = name
    try:
        yield
    finally:
        if initial is None:
            os.environ.pop("OPTO3D_COMPUTE", None)
        else:
            os.environ["OPTO3D_COMPUTE"] = initial


def one(frames, axis, step, radius, cut=False):
    trace = dict(echo="cpu", neighbors="cpu", surface="cpu")
    agreement, review = {}, {}
    margin = max(0.26, float(np.hypot(0.16, 90 * np.sin(np.deg2rad(step / 2)))))
    points = fuse(
        frames,
        axis,
        radius=radius + margin,
        require_both=True,
        on_agreement=agreement.update,
        compute=trace,
        review=review,
    )
    if cut:
        # Remove the same XY patch from both channels. Unknown samples
        # must remain NaN, including at the looser angular support.
        points = points[np.hypot(points[:, 0] - 9.0, points[:, 1] + 12.0) > 4.25]
    saved = []
    result = measure(
        points,
        step_deg=step,
        bounds=(-radius, radius, -radius, radius),
        radius=radius,
        base_tol=float(np.clip(3 * axis.platform_rmse_mm, 0.05, 0.4)),
        compute=trace,
        on_grid=saved.append,
    )
    grid = saved[0]
    if cut:
        j = np.argmin(abs(grid.y + 12))
        k = np.argmin(abs(grid.x - 9))
        assert np.isnan(grid.values[j, k]) and result.missing_bound_mm3 > 1000.0
    return dict(
        trace=trace,
        evidence=dict(
            count=len(points),
            ordered_xyz_float64=digest_array(points.astype("<f8", copy=False)),
            height_float64=digest_array(grid.values),
            missing_mask=digest_array(np.isnan(grid.values)),
            missing_fraction=result.missing_fraction,
            volumes_mm3=[result.height_mm3, result.slices_mm3, result.mesh_mm3],
            agreement=agreement,
            review=review,
        ),
    )


def check(name, frames, axis, step, radius, cut=False):
    with mode("cpu"):
        cpu = one(frames, axis, step, radius, cut)
    with mode("cuda"):
        cuda = one(frames, axis, step, radius, cut)
    assert all(
        cuda["trace"][k] == "cuda" and cpu["trace"][k] == "cpu"
        for k in ("echo", "neighbors", "surface")
    ), cuda["trace"]
    for k, value in cpu["evidence"].items():
        if value != cuda["evidence"][k]:
            raise ValueError(f"{name}: mismatch in {k}")
    print("PASS", name, cuda["evidence"]["count"], flush=True)
    return dict(
        name=name,
        step=step,
        cut=cut,
        exact=True,
        cpu=cpu["trace"],
        cuda=cuda["trace"],
        common=cpu["evidence"],
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--samples", type=Path, default=ROOT / "dist/E4/三件回放")
    args = cli.parse_args()
    if not __debug__ or args.out.exists():
        cli.error("Use assertions and a new report name")
    records = []
    paths = sorted(args.samples.resolve().glob("*/scan.csv"))
    if len(paths) != 3:
        raise ValueError("Use the packaged E4 synthetic replay set")
    for path in paths:
        scan = Scan.read(path)
        assert scan.meta["synthetic"] is True and scan.meta["format"] == "npz"
        axis = read_axis(path.parent / "calibration/calib_axis.yaml")
        records.append(
            check(scan.meta["case"], list(iter_profiles(scan)), axis, scan.step, 90.0)
        )
    for key, step in [("B_through", 0.25), ("B_pockets", 0.5), ("C_freeform", 1.0)]:
        frames, axis = simulate(key, step)
        records.append(check(key + "_unknown", frames, axis, step, 60.0, cut=True))
    write(args.out, dict(synthetic=True, physical_io=False, checks=records))


if __name__ == "__main__":
    main()

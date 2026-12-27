"""Repeat the 80-frame saturation case with shared calibration and hash every input.

E3 and E4 reconstruct separately from the same virtual camera definition. The
operator-set trajectory, calibration files and all 2160 frames must match.
"""

from __future__ import annotations
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import subprocess
import sys
import numpy as np

from benchmark_e4 import ROOT, reference, digest_array, write


def worker(src, calibration, out):
    src = src.resolve(strict=True)
    sys.path[:0] = [str(src / "src"), str(src / "scripts")]
    from opto3d import ALGORITHM_VERSION
    from opto3d.scanning import analysis
    from opto3d.scanning.manifest import reconstruct
    from opto3d.scanning.calibrations import Rig
    from opto3d.station.correction import fingerprint
    from verify_station_loop import VirtualCamera

    assert Path(analysis.__file__).resolve().is_relative_to(src)
    cam = VirtualCamera(0.5, "B_pockets", 1, stress="glare")
    rig = Rig.load(calibration)
    before = fingerprint(calibration)
    source = hashlib.sha256()
    profiles = hashlib.sha256()
    result = {
        "version": ALGORITHM_VERSION,
        "calibration": before,
        "synthetic": True,
        "hardware": False,
    }

    def stream():
        for i in range(720):
            dark, a, b = (cam.frame().image_bgr for _ in range(3))
            for im in (dark, a, b):
                source.update(memoryview(im))
            for profile in reconstruct(i * 0.5, a, b, dark, rig):
                xyz = np.ascontiguousarray(profile.points_mm)
                profiles.update(len(xyz).to_bytes(4, "little"))
                profiles.update(memoryview(xyz))
                yield profile

    # Observe the full fusion result once, without resampling or mutating it.
    original = analysis.fuse

    def traced(*args, **kwargs):
        p = original(*args, **kwargs)
        result["full_cloud_sha256"] = digest_array(p)
        return p

    analysis.fuse = traced
    try:
        run = analysis.evaluate(
            stream(), rig.axis, source="glare", step=0.5, position_count=720, synthetic=True
        )
    finally:
        analysis.fuse = original
    r = run.report
    assert cam.count == 2160 and before == fingerprint(calibration)
    assert r["signal_quality"]["laser_a"]["clipped_frames"] == 80
    assert any("饱和" in msg for msg in r["warnings"])
    result.update(
        source_sha256=source.hexdigest(),
        profiles_sha256=profiles.hexdigest(),
        grid_sha256=digest_array(run.grid.values),
        frames=cam.count,
        volumes_mm3=[r[k] for k in ("height_mm3", "slices_mm3", "mesh_mm3")],
        points=r["points"],
        warnings=r["warnings"],
        compute=r.get("compute", {}),
    )
    write(out / (ALGORITHM_VERSION + ".json"), result)
    print(ALGORITHM_VERSION, r["volume_cm3"], r["warnings"], flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--source", type=Path)
    p.add_argument("--calibration", type=Path)
    args = p.parse_args()
    out = args.out.resolve()
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if args.source:
        return worker(args.source, args.calibration, out)
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
    from opto3d.scanning.calibrations import CalibrationStore
    from verify_image_scan import run

    out.mkdir(exist_ok=False, parents=True)
    with TemporaryDirectory(prefix="op3_verify_optical_") as d:
        base = Path(d)
        calib = run(base, prepare_only=True)
        folder = CalibrationStore(base / "synthetic-only").current
        for src in (reference(base), ROOT):
            env = dict(os.environ, OPTO3D_COMPUTE="cuda" if src == ROOT else "cpu")
            env.pop("PYTHONPATH", None)
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    "--out",
                    str(out),
                    "--source",
                    str(src),
                    "--calibration",
                    str(folder),
                ],
                env=env,
                cwd=src,
                timeout=240,
                check=True,
            )
        runs = [json.loads((out / f"{v}.json").read_text("utf8")) for v in ("E3", "E4")]
        for k in (
            "calibration",
            "source_sha256",
            "profiles_sha256",
            "full_cloud_sha256",
            "grid_sha256",
            "points",
            "warnings",
            "volumes_mm3",
        ):
            assert runs[0][k] == runs[1][k], k
        assert all(runs[1]["compute"][k] == "cuda" for k in ("echo", "neighbors", "surface"))
        write(out / "fixed_glare.json", dict(identical=True, calibration=calib, runs=runs))


if __name__ == "__main__":
    main()

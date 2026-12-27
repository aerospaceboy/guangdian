"""Paired wall-clock test on the sealed E3 package and checked E4 Win64 release.

Every run uses its own disposable workspace, virtual instrument, and a clean
Windows PATH. The timed interval is the workstation's three-item clock.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory
import zipfile

from benchmark_desktop_e3 import E3, W, call, clean
from package_e2 import sha
from verify_portable import inspect_zip
from opto3d.utils.atomic import write_json


def measure(app, archive, output):
    e3 = W / "dist/Opto3D_E3_Win64.zip"
    if sha(e3) != E3 or output.exists():
        raise ValueError("Use original E3 package and a new JSON path")
    evidence = dict(
        archive_sha256=dict(E3=E3, E4=sha(archive)),
        method="ABBA post-calibration clock, desktop --contest-test, 720 angles per specimen, NPZ",
        synthetic=True,
        hardware=False,
        step_deg=0.5,
        exposure_us=2000,
        runs=[],
    )
    env = clean()
    with TemporaryDirectory(prefix="opt_compare_") as d:
        root = Path(d)
        with zipfile.ZipFile(e3) as z:
            z.extractall(root / "E3")
        e4, _ = inspect_zip(archive, root / "E4", app)
        exe = {"E3": root / "E3/Opto3D/Opto3D.exe", "E4": e4 / "Opto3D.exe"}
        for k, prog in exe.items():
            warm, _ = call(prog, "--self-test", root / f"warm_{k}", env, d)
            assert warm["report"]["algorithm"] == k
        baseline = None
        for trial, version in enumerate(("E3", "E4", "E4", "E3"), 1):
            with TemporaryDirectory(prefix=version + "_", dir=d) as folder:
                current, elapsed = call(exe[version], "--contest-test", Path(folder), env, d)
                cc = current["competition"]
                assert (
                    current["mode"] == "contest"
                    and cc["status"] == "complete"
                    and cc["synthetic"]
                )
                assert cc["settings"]["step"] == 0.5 and cc["settings"]["exposure"] == 2000
                assert cc["settings"]["format"] == "npz"
                tests = current["scans"]
                assert all(
                    t["replay_identical"] and t["acquisition"]["completed"] == 720
                    for t in tests
                )
                assert tuple(t["case"] for t in tests) == (
                    "A_cylinder",
                    "B_pockets",
                    "C_freeform",
                )
                if version == "E4":
                    assert all(
                        current["report"]["compute"][k] == "cuda"
                        for k in ("echo", "neighbors", "surface")
                    )
                values = [q["raw_cm3"] for q in cc["items"]]
                if baseline is None:
                    baseline = values
                assert values == baseline, (version, values, baseline)
                record = dict(
                    trial=trial,
                    version=version,
                    seconds=cc["elapsed_s"],
                    process_s=elapsed,
                    primary_cm3=values,
                    frames=6480,
                    jobs_s=[x["duration_s"] for x in cc["items"]],
                    registration=[p["errors_pct"] for p in tests],
                    frames_s=[p["acquisition"]["frame_time_s"] for p in tests],
                    processing_and_save_s=[
                        p["acquisition"]["write_and_queue_s"] for p in tests
                    ],
                    replay_s=[p["replay_s"] for p in tests],
                    replay_identical=True,
                    last_replay_compute=current["report"].get("compute", {}),
                )
                evidence["runs"].append(record)
                print(
                    "completed", trial, version, round(cc["elapsed_s"], 2), values, flush=True
                )
                write_json(output, evidence)
    means = {
        key: statistics.mean(r["seconds"] for r in evidence["runs"] if r["version"] == key)
        for key in exe
    }
    evidence.update(mean_s=means, reduction_pct=(1 - means["E4"] / means["E3"]) * 100)
    write_json(output, evidence)
    print(means, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--app", type=Path, default=W / "dist/E4/Opto3D")
    cli.add_argument("--archive", type=Path, default=W / "dist/Opto3D_E4_Win64.zip")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if os.name != "nt" or not __debug__:
        cli.error("Windows and enabled assertions required")
    measure(args.app.resolve(), args.archive.resolve(), args.out.resolve())

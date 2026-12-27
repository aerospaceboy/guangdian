"""Paired workstation replay timing (E4/E5 or E5/E6), with no connected instruments.

Use the previous version's frozen source archive and its three synthetic NPZ scans. Time the
same complete processing path in a fresh interpreter for each version/backend.
The five saved exposure pairs are only a pixel regression, not a volume test.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import os
import statistics
import subprocess
import sys
import json
import tempfile
import zipfile

from benchmark_e4 import ROOT, sha, worker, write

E4_SOURCE = "e6d64cd3f9ea361e871ec6db9d05dce8fbee991b2c02903ebbfac3b80c2da7e5"


E5_SOURCE = "6fee17e349d4a4fb3f63201dfce5b3857c6e8b2e6704d17a9530c9b44ca050b3"
VERSIONS = {"E5": ("E4", E4_SOURCE), "E6": ("E5", E5_SOURCE)}


def reference(path, directory, cuda, version="E5"):
    previous, digest = VERSIONS[version]
    if sha(path.read_bytes()) != digest:
        raise ValueError(f"Use the unmodified {previous} source archive")
    with zipfile.ZipFile(path) as z:
        z.extractall(directory)
    source = Path(directory) / f"Opto3D-{previous}"
    for target in ["optics"] + (["cuda"] if cuda else []):
        subprocess.run(
            [sys.executable, "-B", f"scripts/build_{target}.py"],
            cwd=source,
            check=True,
            timeout=150,
        )
    return source


def compare(output, cycles, inputs, archive, cuda, version="E5"):
    previous, digest = VERSIONS[version]
    output.mkdir(parents=True, exist_ok=False)
    modes = [f"{previous}_CPU", f"{version}_CPU"]
    if cuda:
        modes += [f"{previous}_CUDA", f"{version}_CUDA"]
    results = {m: [] for m in modes}
    with tempfile.TemporaryDirectory(prefix="op3_src_") as temp:
        baseline = reference(archive, temp, cuda, version)
        for i in range(cycles):
            order = modes[i % len(modes) :] + modes[: i % len(modes)]
            for m in order:
                cwd = baseline if m.startswith(previous) else ROOT
                raw = output / f"{m}_{i+1}.json"
                env = {k: v for k, v in os.environ.items() if not k.startswith("OPTO3D_")}
                env.pop("PYTHONPATH", None)
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(Path(__file__).resolve()),
                        "--worker",
                        m,
                        "--source",
                        str(cwd),
                        "--samples",
                        str(inputs),
                        "--out",
                        str(raw),
                    ],
                    cwd=cwd,
                    env=env,
                    timeout=240,
                    check=True,
                )
                item = json.loads(raw.read_text("utf8"))
                if m.startswith(version):
                    for r in item["replays"]:
                        assert r["compute"]["mesh"] == "streamed"
                        if version == "E6":
                            assert r["compute"]["surface_grid"] == "implicit"
                results[m].append(item)
                print(i + 1, m, round(sum(r["seconds"] for r in item["replays"]), 4), flush=True)

    ref = results[previous + "_CPU"][0]
    maximum = 0.0
    for group in results.values():
        for trial in group:
            for key, row in ref["images"].items():
                assert row["proofs"] == trial["images"][key]["proofs"], key
            for a, b in zip(ref["replays"], trial["replays"], strict=True):
                assert a["name"] == b["name"]
                old, new = a["outputs"], b["outputs"]
                for key in old.keys() - {"triad_mm3"}:
                    assert old[key] == new[key], (key, a["name"])
                assert old["triad_mm3"][:2] == new["triad_mm3"][:2]
                delta = abs(old["triad_mm3"][2] - new["triad_mm3"][2])
                assert delta == 0 if version == "E6" else delta < 1e-5, delta
                maximum = max(maximum, delta)
    totals = {
        m: [sum(q["seconds"] for q in row["replays"]) for row in values]
        for m, values in results.items()
    }
    summary = {
        "cycles": cycles,
        "reference_source_sha256": digest,
        "camera_io": False,
        "motor_io": False,
        "real_3d_scan": False,
        "seconds_per_three_replays": totals,
        "median_seconds": {m: statistics.median(samples) for m, samples in totals.items()},
        "median_stages_s": {
            m: {
                k: statistics.median(sum(q["stages"][k] for q in r["replays"]) for r in group)
                for k in ref["replays"][0]["stages"]
            }
            for m, group in results.items()
        },
        "device": results[version + "_CUDA"][0]["initialization"]["name"] if cuda else None,
        "max_mesh_delta_mm3": maximum,
        "height_and_slices_exact": True,
        "profiles": [r["outputs"]["source"] for r in ref["replays"]],
        "image_proofs_exact": True,
        "real_stripes": [
            {
                "us": int(k),
                "points": q["proofs"][0]["n"],
                "median_ms": {
                    m: statistics.median(t for r in group for t in r["images"][k]["ms"])
                    for m, group in results.items()
                },
            }
            for k, q in ref["images"].items()
            if k.isdigit()
        ],
    }
    write(output / "summary.json", summary)
    print(summary["median_seconds"], "mesh max absolute delta mm3", maximum)


def main(version="E5"):
    previous, _ = VERSIONS[version]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cycles", type=int, default=4)
    parser.add_argument("--cpu-only", action="store_true")
    parser.add_argument("--samples", type=Path, default=ROOT / f"dist/{previous}/三件回放")
    parser.add_argument(
        "--archive", type=Path, default=ROOT / f"dist/Opto3D_{previous}_source.zip"
    )
    parser.add_argument(
        "--worker", choices=("E4_CPU", "E4_CUDA", "E5_CPU", "E5_CUDA", "E6_CPU", "E6_CUDA")
    )
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if not __debug__ or args.cycles < 1:
        parser.error("Run with assertions and at least one cycle")
    if args.worker:
        worker(
            args.source.resolve(), args.worker, args.out.resolve(), samples=args.samples.resolve()
        )
    else:
        compare(
            args.out.resolve(),
            args.cycles,
            args.samples.resolve(),
            args.archive.resolve(),
            not args.cpu_only,
            version,
        )


if __name__ == "__main__":
    main()

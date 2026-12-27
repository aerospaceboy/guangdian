"""Run the C tests against the production headers. No ARM target or programmer."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def run(args, wd, extra=None):
    print(" ".join(args), flush=True)
    return subprocess.run(
        args,
        check=True,
        env=dict(os.environ, **(extra or {})),
        cwd=wd,
        capture_output=True,
        text=True,
        timeout=90,
    ).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    evidence = {"target": "host", "physical_io": False, "runtime": []}
    with tempfile.TemporaryDirectory(prefix="op3host_") as tmp:
        if os.name == "nt" and args.coverage and not tmp.isascii():
            raise ValueError("Set an ASCII TEMP path for MinGW gcov")
        wd = Path(tmp)
        for name in (
            "test_sequence.c",
            "test_runtime.c",
            "test_protocol.c",
            "mock_io.h",
            "sequence.h",
            "controller.h",
        ):
            shutil.copyfile(HERE / name, wd / name)
        common = ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror"]
        for unit in ("test_sequence", "test_runtime", "test_protocol"):
            run([*common, "-O2", "-fstack-protector-strong", unit + ".c", "-o", unit + ".exe"], wd)
            if unit != "test_protocol":
                msg = run([str(wd / (unit + ".exe"))], wd)
                print(msg)
                evidence["runtime"] += msg.splitlines()
        if args.coverage:
            run([*common, "-O0", "--coverage", "test_runtime.c", "-o", "test_runtime.exe"], wd)
            run(
                [str(wd / "test_runtime.exe")],
                wd,
                {"GCOV_PREFIX": str(wd), "GCOV_PREFIX_STRIP": "100"},
            )
            report = run(["gcov", "-b", next(wd.glob("*.gcno")).name], wd, {"LC_ALL": "C"})
            print(report)
            evidence["coverage"] = {}
            for name in ("sequence.h", "controller.h"):
                block = report.split("File '" + name + "'")[-1].split("Creating")[0]
                stats = {
                    k: {"percent": float(p), "total": int(n)}
                    for k, p, n in re.findall(r"(.+?):([0-9.]+)% of (\d+)", block)
                }
                if not stats or stats["Lines executed"]["percent"] != 100:
                    raise RuntimeError(f"Unexpected dispatcher line coverage: {name} {stats}")
                evidence["coverage"][name] = stats
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()

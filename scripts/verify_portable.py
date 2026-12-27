"""Run a locally built Win64 package with virtual instruments only."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import zipfile

from package_e2 import ROOT, sha


def inspect_zip(archive, destination, local_build):
    if (local_build / "firmware/Opto3D_E6_USB_NoSerial.hex").is_file():
        from package_e6 import binary
    elif (local_build / "firmware/Opto3D_E5_USB_NoSerial.hex").is_file():
        from package_e5 import binary
    else:
        from package_e4 import binary
    expected = binary(local_build)
    with zipfile.ZipFile(archive) as z:
        expected_names = {"Opto3D/" + k for k in expected} | {"Opto3D/SHA256SUMS.txt"}
        if not (set(z.namelist()) == expected_names and len(z.namelist()) == len(expected_names)):
            raise ValueError("Package file list differs from the intended build")
        if z.testzip() is not None:
            raise ValueError("Invalid archive CRC")
        z.extractall(destination)
    app = destination / "Opto3D"
    payload = (app / "SHA256SUMS.txt").read_text("utf8").splitlines()
    if len(payload) != len(expected):
        raise ValueError("Missing integrity entries")
    for line in payload:
        ref, k = line.split("  ", 1)
        if k not in expected or ref != sha(expected.pop(k)) or ref != sha(app / k):
            raise ValueError("Unknown or modified file: " + k)
    if expected:
        raise ValueError("Missing file hashes")
    if any(app.rglob("calib_laser_*.yaml")) or any(app.rglob("calib_axis.yaml")):
        raise ValueError("Unexpected live calibration in package")
    return app, len(payload)


def main():
    if os.name != "nt":
        raise SystemExit("Requires Windows")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, default=ROOT / "dist/Opto3D_E6_Win64.zip")
    cli.add_argument("--app", type=Path, default=ROOT / "dist/E6/Opto3D")
    cli.add_argument("--require-cuda", action="store_true")
    cli.add_argument("--output", type=Path, required=True, help="New folder for offline results")
    cli.add_argument(
        "--full",
        action="store_true",
        help="Add virtual calibration and three full virtual acquisitions",
    )
    args = cli.parse_args()
    out = args.output.resolve()
    out.mkdir(exist_ok=False, parents=True)
    env = dict(os.environ)
    for key in list(env):
        if key.upper().startswith(
            ("PYTHON", "CONDA", "QT_", "MVSDK", "MVCAM", "MVS_", "VIRTUAL_ENV", "_PYI_")
        ):
            env.pop(key)
    systemroot = os.environ["SystemRoot"]
    env["PATH"] = os.pathsep.join([str(Path(systemroot) / "System32"), systemroot])
    with tempfile.TemporaryDirectory(prefix="op3_win_") as tmp:
        root = Path(tmp) / "三维 验收副本"
        app, checked = inspect_zip(args.archive, root, args.app)
        version = next(
            (v for v in ("E6", "E5") if (app / f"firmware/Opto3D_{v}_USB_NoSerial.hex").exists()),
            "E4",
        )
        exe = app / "Opto3D.exe"
        results = dict(
            package=args.archive.name,
            sha256=sha(args.archive),
            files_checked=checked,
            chinese_path=True,
            system_path_only=True,
            hardware=False,
            runs=[],
        )
        modes = [("--self-test", "smoke"), ("--self-test", "cpu"), ("--acceptance", "offline")]
        if args.full:
            modes.extend([("--virtual-test", "virtual"), ("--contest-test", "contest")])
        for flag, group in modes:
            start = perf_counter()
            work = out / group
            print("START", flag, flush=True)
            result = subprocess.run(
                [str(exe), flag, "--workspace", str(work)]
                + (["--cpu"] if group == "cpu" else []),
                cwd=tmp,
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=1100,
                check=False,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"Failed packaged {flag} with code {result.returncode}. See {work}"
                )
            checks = (
                [work / "self_test.json"]
                if group in ("smoke", "cpu")
                else list(work.glob("*/check.json"))
            )
            if len(checks) != 1:
                raise RuntimeError("Missing or ambiguous run record")
            q = json.loads(checks[0].read_text("utf8"))
            report = q["report"]
            if (
                not q.get("ok")
                or q.get("hardware", False)
                or q.get("pixel_backend") not in ("ssse3", "scalar")
                or report.get("algorithm") != version
                or not report["synthetic"]
                or report["warnings"]
                or not report["pdf_available"]
            ):
                raise RuntimeError(f"Invalid result for {group}")
            if group not in ("smoke", "cpu") and (
                q["mode"] != group or not 0 < q["peak_preview_points"] <= 90000
            ):
                raise RuntimeError("Invalid test mode or point cloud")
            if group in ("contest", "offline") and q["competition"]["status"] != "complete":
                raise RuntimeError("Three-piece exercise unfinished")
            if group == "contest" and not (
                len(q["scans"]) == 3 and all(item["replay_identical"] for item in q["scans"])
            ):
                raise RuntimeError("Missing replays")
            failures = list(work.rglob("报告导出提示.txt"))
            if failures:
                raise RuntimeError(failures)
            trace = report["compute"]
            pixels = q["verified_pixels"]
            if group == "cpu":
                if "device" in trace or not all(
                    trace[k] == "cpu" for k in ("echo", "neighbors", "surface")
                ):
                    raise RuntimeError("Forced CPU mode used the GPU")
                reference = json.loads((out / "smoke/self_test.json").read_text("utf8"))["report"]
                for k in (
                    "points",
                    "height_mm3",
                    "slices_mm3",
                    "mesh_mm3",
                    "missing_fraction",
                    "repeatability",
                ):
                    if report[k] != reference[k]:
                        raise RuntimeError(f"Packaged CPU and auto outputs differ for {k}")
            elif args.require_cuda and not all(
                trace[k] == "cuda" for k in ("echo", "neighbors", "surface")
            ):
                raise RuntimeError(f"Packaged run did not use CUDA: {trace}")
            if version in ("E5", "E6") and trace.get("mesh") != "streamed":
                raise RuntimeError("The streamed mesh backend was not loaded")
            if version == "E6":
                if trace.get("surface_grid") != "implicit" or not list(
                    work.rglob("截面复核.html")
                ):
                    raise RuntimeError("Missing E6 grid or section viewer")
                if (
                    group in ("virtual", "contest")
                    and report["acquisition"]["controller"] != "E6"
                ):
                    raise RuntimeError("Missing E6 completion check")
            row = dict(
                group=group,
                compute=trace,
                verified_pixels=pixels,
                mode=flag,
                process_exit=0,
                pixel_backend=q["pixel_backend"],
                elapsed_s=round(perf_counter() - start, 3),
                pdf_files=len(list(work.rglob("*.pdf"))),
                section_pages=len(list(work.rglob("截面复核.html"))),
                peak_preview_points=q.get("peak_preview_points"),
                virtual_round_s=(q.get("competition") or {}).get("elapsed_s"),
            )
            results["runs"].append(row)
            print(row, flush=True)
            (out / "portable.json").write_text(
                json.dumps(results, indent=2) + "\n", encoding="utf8"
            )
        if (app / "测量数据").exists():
            raise RuntimeError("Explicit workspace leaked data to the application folder")


if __name__ == "__main__":
    main()

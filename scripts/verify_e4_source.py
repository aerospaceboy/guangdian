"""Check the packaged source with an isolated Chinese-path build and offline tests.

A release record lists the exact tested software inputs, independently of edits
to the validation report. No camera SDK, instrument, network or GUI is used.
"""

from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
import zipfile

from package_e2 import ROOT, sha
from benchmark_e4 import write


def inspect(archive, dest, version="E4"):
    with zipfile.ZipFile(archive) as z:
        if len(z.namelist()) != len(set(z.namelist())) or z.testzip() is not None:
            raise ValueError("Duplicate or damaged member")
        for path in z.namelist():
            if not path.startswith(f"Opto3D-{version}/") or ".." in Path(path).parts:
                raise ValueError("Unexpected release entry")
        z.extractall(dest)
    base = dest / f"Opto3D-{version}"
    entries = (base / "SHA256SUMS.txt").read_text("utf8").splitlines()
    hashes = {}
    for line in entries:
        digest, name = line.split("  ", 1)
        if sha(base / name) != digest:
            raise ValueError(f"Checksum mismatch: {name}")
        hashes[name] = digest
    contents = {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
    if contents != set(hashes) | {"SHA256SUMS.txt"}:
        raise ValueError("Unlisted release input")
    if any(
        k.startswith(("data/", "dist/", "build/")) or k.endswith((".dll", ".bin", ".exe"))
        for k in hashes
    ):
        raise ValueError("Unexpected local binaries or measurement data")
    software = {k: v for k, v in hashes.items() if k != "README.md" and not k.startswith("docs/")}
    return base, software


def run(archive, out, previous, version="E4"):
    with TemporaryDirectory(prefix="opto_source_test_") as folder:
        base, software = inspect(archive, Path(folder) / "三维 软件", version)
        if previous:
            if software != json.loads(previous.read_text("utf8"))["tested_files"]:
                raise ValueError("The software inputs changed since the clean build")
            print("Matched tested software", len(software))
            return
        out.mkdir(exist_ok=False, parents=True)
        env = dict(
            os.environ,
            PYTHONPATH=str(ROOT / "build/opto2-libs"),
            PYTHONUTF8="1",
            PIP_NO_INDEX="1",
        )
        for k in (
            "OPTO3D_COMPUTE",
            "OPTO3D_DISABLE_CUDA",
            "OPTO3D_DISABLE_NATIVE",
            "OPTO3D_DISABLE_METRICS",
        ):
            env.pop(k, None)

        def invoke(*args):
            subprocess.run(
                [sys.executable, "-B", *map(str, args)],
                cwd=base,
                env=env,
                check=True,
                timeout=600,
            )

        invoke("scripts/build_optics.py")
        invoke("scripts/build_cuda.py")
        ptx = "opto3d_spatial_v6.ptx" if version == "E6" else "opto3d_spatial.ptx"
        kernels = (f"opto3d_pixels_v{version[1:]}.dll", ptx)
        hashes = {k: sha(base / "build/optics" / k) for k in kernels}
        for k, digest in hashes.items():
            if digest != sha(ROOT / "dist" / version / "Opto3D/_internal" / k):
                raise ValueError(f"Not the same release module: {k}")
        if version in ("E5", "E6"):
            image = base / f"firmware/bluepill/Opto3D_{version}_USB_NoSerial.hex"
            expected = sha(image)
            invoke("firmware/bluepill/build.py")
            if sha(image) != expected:
                raise ValueError("The firmware rebuilt from the source archive differs")
            hashes[image.name] = expected
        invoke("scripts/verify_offline.py", "--software-only", "--evidence", out)
        report = ET.parse(out / "pytest.xml").getroot().find("testsuite")
        counts = {k: int(report.attrib[k]) for k in ("tests", "errors", "failures", "skipped")}
        if counts["errors"] + counts["failures"] + counts["skipped"] or counts["tests"] < 360:
            raise ValueError(counts)
        write(
            out / "source_check.json",
            dict(
                software_only=True,
                physical_devices=False,
                chinese_path=True,
                results=counts,
                compiled_sha256=hashes,
                tested_files=software,
            ),
        )
        print(counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", choices=("E4", "E5", "E6"), default="E4")
    p.add_argument("--archive", type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--match", type=Path)
    args = p.parse_args()
    archive = args.archive or ROOT / f"dist/Opto3D_{args.version}_source.zip"
    run(archive.resolve(), args.out.resolve() if args.out else None, args.match, args.version)

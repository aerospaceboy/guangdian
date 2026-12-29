"""Validate an isolated Chinese-path source extraction. No SDK, programmer or network."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ElementTree
from zipfile import ZipFile

from . import LAB_DIST, ROOT, VERSION
from .release import check, digest


def run(archive, output=None, previous=None):
    hashes = check(archive, f"OptoLab-{VERSION}")
    tested = {k: v for k, v in hashes.items() if not k.startswith("docs/") and k != "README.md"}
    if previous:
        prior = json.loads(previous.read_text("utf8"))
        if prior["tested"] != tested:
            raise ValueError("Source files changed since the verified build")
        print("Exact match", len(tested))
        return
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    app = LAB_DIST / "OptoLab"
    env = dict(
        os.environ,
        OPTO3D_COMPUTE="auto",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=str(ROOT / "build/opto2-libs"),
        PYTHONUTF8="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        QT_QPA_PLATFORM="offscreen",
        PIP_NO_INDEX="1",
    )
    env.pop("PYTEST_ADDOPTS", None)
    with TemporaryDirectory(prefix="lab_source_") as tmp:
        folder = Path(tmp) / "实验室 代码"
        with ZipFile(archive) as z:
            z.extractall(folder)
        base = folder / f"OptoLab-{VERSION}"
        if any(digest(base / name) != ref for name, ref in hashes.items()):
            raise ValueError("Extraction mismatch")

        def invoke(*args):
            subprocess.run(
                [sys.executable, "-B", *map(str, args)], check=True, env=env, cwd=base, timeout=900
            )

        invoke("scripts/build_optics.py")
        invoke("scripts/build_cuda.py")
        modules = ROOT / "build/lab1/web/node_modules"
        page = str(LAB_DIST.relative_to(ROOT) / "双光扫描实验台.html")
        template = "build/lab1/surface-template.html"
        invoke("-m", "optolab.build_optics_page", "--modules", modules, "--output", page)
        invoke(
            "-m",
            "optolab.build_optics_page",
            "--modules",
            modules,
            "--surface",
            "--output",
            template,
        )
        products = {}
        for rebuilt, packed in [
            (page, "双光扫描实验台.html"),
            (template, "_internal/surface-template.html"),
            ("build/optics/opto3d_pixels_v6.dll", "_internal/opto3d_pixels_v6.dll"),
            ("build/optics/opto3d_spatial_v6.ptx", "_internal/opto3d_spatial_v6.ptx"),
        ]:
            a = digest(base / rebuilt)
            b = digest(app / packed)
            if a != b:
                raise ValueError("Rebuild mismatch " + packed)
            products[packed] = b
        invoke(
            "-m",
            "pytest",
            "optolab/tests",
            "-q",
            "-p",
            "no:cacheprovider",
            "--junitxml",
            output / "unit.xml",
        )
        unit = ElementTree.parse(output / "unit.xml").getroot().find("testsuite")
        stats = {k: int(unit.get(k)) for k in ("tests", "errors", "failures", "skipped")}
        if stats["skipped"] or stats["errors"] or stats["failures"]:
            raise ValueError(stats)
        invoke(
            "-m", "optolab", "--examples", app / "演示数据", "--self-test", output / "app", "--full"
        )
        smoke = json.loads((output / "app/check.json").read_text("utf8"))
        if not smoke["ok"] or smoke["hardware"]:
            raise ValueError(smoke)
        data = dict(
            chinese_path=True,
            hardware=False,
            tests=stats,
            prebuilt_synthetic_examples=True,
            verified_products=products,
            desktop=smoke,
            tested=tested,
        )
        (output / "source.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
        print(stats, len(tested))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path, default=ROOT / f"dist/OptoLab_{VERSION}_Source.zip")
    s = p.add_mutually_exclusive_group(required=True)
    s.add_argument("--out", type=Path)
    s.add_argument("--match", type=Path)
    opts = p.parse_args()
    run(opts.archive, opts.out, opts.match)

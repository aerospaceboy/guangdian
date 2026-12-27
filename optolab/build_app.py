"""Build the local Qt companion, keeping the E6 application and all workspaces separate."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import ROOT

sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "firmware/bluepill")]
from build_optics import build as cpu
from build_cuda import build as gpu


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def app_icon(path):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((3, 3, 253, 253), radius=62, fill="#102C3A")
    draw.ellipse((38, 135, 218, 210), outline="#E2F6F5", width=12)
    draw.line([(48, 75), (128, 166), (208, 75)], fill="#50E8D0", width=16, joint="curve")
    draw.line([(128, 41), (128, 125)], fill="#50E8D0", width=15)
    img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def licenses(dest):
    from importlib import metadata

    here = dest / "licenses"
    here.mkdir()
    used = []
    for pkg in (
        "numpy",
        "opencv-python",
        "scipy",
        "pyserial",
        "PyQt5",
        "PyQt5-Qt5",
        "PyQt5-sip",
        "PyYAML",
        "pillow",
        "reportlab",
        "charset-normalizer",
    ):
        try:
            d = metadata.distribution(pkg)
        except metadata.PackageNotFoundError:
            continue
        used.append(f"{pkg} {d.version}")
        for f in d.files or []:
            if (
                ("dist-info" in str(f) or ".libs" in str(f))
                and f.name.upper().startswith(("LICENSE", "NOTICE", "COPYRIGHT"))
                and f.locate().is_file()
            ):
                shutil.copyfile(f.locate(), here / (pkg + "-" + f.name))
    for q in (Path(sys.prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"):
        if q.is_file():
            shutil.copyfile(q, here / "Python-LICENSE.txt")
            break
    (here / "packages.txt").write_text("\n".join(used) + "\n", encoding="utf8")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--dist", type=Path, default=ROOT / "dist/Lab1")
    cli.add_argument("--examples", type=Path, default=ROOT / "build/lab1/examples")
    cli.add_argument("--optics", type=Path)
    cli.add_argument("--cpu", action="store_true")
    args = cli.parse_args()
    examples = args.examples.resolve()
    dist = args.dist.resolve()
    demo = args.optics or dist / "双光扫描实验台.html"
    target = dist / "OptoLab"
    if target.exists():
        cli.error("Use a new destination, current application kept intact")
    if not demo.is_file():
        cli.error("Build the optics page first")
    # Only accept the generated examples. Never copy a user's entire workspace.
    from .build_examples import RUNS

    approvals = {}
    for key in [row[0] for row in RUNS] + ["06_孔槽方体_同圈复算"]:
        for f in ("height.npz", "report.json"):
            q = examples / "测量记录" / key / f
            if f == "report.json":
                r = json.loads(q.read_text("utf8"))
                if not (r["synthetic"] is True and r["acquisition"]["serial"] == "SIM-OPTOLAB"):
                    raise ValueError("Only simulated reports can be distributed")
            approvals[q.relative_to(examples)] = q
    for value in (500, 1000, 1500, 2000, 3000, 5000):
        home = examples / "曝光测试" / f"曝光_{value:05d}"
        info = json.loads((home / "triplet.json").read_text("utf8"))
        if not info["synthetic"] or info["serial"] != "SIM-OPTOLAB":
            raise ValueError("Non-synthetic exposure")
        for f in ("off.bmp", "a.bmp", "b.bmp", "triplet.json"):
            q = home / f
            if f != "triplet.json" and digest(q) != info["images_sha256"][f]:
                raise ValueError("Exposure file changed")
            approvals[q.relative_to(examples)] = q
    for f in ("模拟停机/session.json", "模拟摆位真值.json"):
        q = examples / f
        if json.loads(q.read_text("utf8"))["synthetic"] is not True:
            raise ValueError("Example metadata must be synthetic")
        approvals[q.relative_to(examples)] = q
    dist.mkdir(exist_ok=True, parents=True)
    stage = ROOT / "build/lab1/freeze"
    stage.mkdir(parents=True, exist_ok=True)
    icon = stage / "lab.ico"
    app_icon(icon)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(stage / "pyi")
    dll = cpu(stage / "native")
    command = [
        sys.executable,
        "-B",
        "-m",
        "PyInstaller",
        "--windowed",
        "--onedir",
        "--noupx",
        "--name",
        "OptoLab",
        "--icon",
        str(icon),
        "--specpath",
        str(stage),
        "--workpath",
        str(stage),
        "--distpath",
        str(dist),
        "--paths",
        str(ROOT),
        "--paths",
        str(ROOT / "src"),
        "--paths",
        str(ROOT / "scripts"),
        "--add-binary",
        str(dll) + os.pathsep + ".",
        "--collect-data",
        "reportlab",
        "--add-data",
        str(ROOT / "build/lab1/surface-template.html") + os.pathsep + ".",
        "--add-data",
        str(ROOT / "src/opto3d/station/sections.html") + os.pathsep + "opto3d/station",
    ]
    if not args.cpu:
        command += ["--add-data", str(gpu(stage / "native")) + os.pathsep + "."]
    for name in (
        "torch",
        "matplotlib",
        "IPython",
        "sklearn",
        "tkinter",
        "scipy.datasets",
        "pandas",
        "tensorflow",
        "setuptools",
        "unittest.mock",
        "pytest",
        "pyarrow",
        "ultralytics",
        "win32com",
        "PySide6",
        "PyQt6",
        "seaborn",
        "sympy",
        "PIL.ImageQt",
        "onnxslim",
        "torchvision",
        "fsspec",
        "uvicorn",
        "django",
        "numba",
        "jupyter",
        "sphinx",
        "pygments",
        "pydantic",
        "fastapi",
        "openpyxl",
        "flask",
        "boto3",
        "google.cloud",
    ):
        command += ["--exclude-module", name]
    subprocess.run([*command, str(ROOT / "optolab/launch.py")], check=True, cwd=ROOT)
    for name in (
        "config/calib_camera.yaml",
        "config/laser_stage1.yaml",
        "config/calib_stage2.yaml",
        "cad/fixed_optics_v3_5_clean/parameters.json",
    ):
        (target / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, target / name)
    shutil.copyfile(demo, target / "双光扫描实验台.html")
    for rel, f in approvals.items():
        out = target / "演示数据" / rel
        if f.is_symlink() or not f.resolve().is_relative_to(examples):
            raise ValueError(rel)
        out.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(f, out)
    licenses(target)
    guide = ROOT / "docs/OptoLab_使用指南.md"
    if guide.exists():
        shutil.copyfile(guide, target / "使用指南.md")
        (target / "先读我.txt").write_text(
            guide.read_text("utf8").replace("**", "").replace("## ", "").replace("# ", ""),
            encoding="utf-8-sig",
        )
    print("Built", target, "demo files", len(approvals))


if __name__ == "__main__":
    main()

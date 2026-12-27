"""Build the Windows offline workstation without modifying existing scan directories."""

from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from importlib import metadata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "firmware/bluepill"))
from verify_image import verify
from build_optics import build as build_pixels
from build_cuda import build as build_cuda
from opto3d import ALGORITHM_VERSION
from opto3d.station.reporting import plate
from opto3d.station.correction import template


def notices(dest):
    folder = dest / "licenses"
    folder.mkdir()
    lines = ["Bundled runtime packages (local workstation)"]
    for name in (
        "numpy",
        "scipy",
        "opencv-python",
        "PyYAML",
        "pyserial",
        "PyQt5",
        "PyQt5-Qt5",
        "PyQt5-sip",
        "Pillow",
        "reportlab",
        "charset-normalizer",
    ):
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        lines.append(f"{name}  {package.version}  {package.metadata.get('Home-page','')}")
        for file in package.files or []:
            if (
                "dist-info" in str(file)
                and file.name.upper().startswith(("LICENSE", "COPYING", "COPYRIGHT"))
                and file.locate().is_file()
            ):
                shutil.copyfile(file.locate(), folder / (name + "-" + file.name))
    for file in (Path(sys.prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"):
        if file.is_file():
            shutil.copyfile(file, folder / "Python-LICENSE.txt")
            break
    (folder / "packages.txt").write_text("\n".join(lines) + "\n", "utf8")


def build(out, *, cpu_only=False):
    dest = out / "Opto3D"
    if dest.exists():
        raise SystemExit(f"Choose a new --dist directory to keep existing data in {dest}")
    out.mkdir(exist_ok=True, parents=True)
    cache = ROOT / "build" / ("workstation_" + ALGORITHM_VERSION)
    cache.mkdir(parents=True, exist_ok=True)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(cache / "pyi")
    kernel = build_pixels(cache / "pixels")
    ptx = None if cpu_only else build_cuda(cache / "pixels")
    args = [
        sys.executable,
        "-B",
        "-m",
        "PyInstaller",
        "--windowed",
        "--onedir",
        "--noupx",
        "--add-binary",
        str(kernel) + os.pathsep + ".",
        "--add-data",
        str(ROOT / "src/opto3d/station/sections.html") + os.pathsep + "opto3d/station",
        "--collect-data",
        "reportlab",
        "--name",
        "Opto3D",
        "--paths",
        str(ROOT / "src"),
        "--workpath",
        str(cache),
        "--specpath",
        str(cache),
        "--distpath",
        str(out),
    ]
    if ptx:
        args.extend(["--add-data", str(ptx) + os.pathsep + "."])
    for unused in (
        "matplotlib",
        "matplotlib_inline",
        "seaborn",
        "torch",
        "tensorflow",
        "pandas",
        "pytorch_lightning",
        "pyarrow",
        "sklearn",
        "openpyxl",
        "tkinter",
        "PySide6",
        "PyQt6",
        "numba",
        "IPython",
        "pygments",
        "pytest",
        "setuptools",
        "sphinx",
        "unittest.mock",
        "scipy.datasets",
        "sympy",
        "win32com",
        "PIL.ImageQt",
        "django",
        "torchvision",
        "onnxslim",
        "ultralytics",
        "redis",
        "psycopg",
        "pydantic",
        "jupyter",
        "notebook",
        "flask",
        "fastapi",
        "uvicorn",
        "fsspec",
        "boto3",
        "google.cloud",
    ):
        args.extend(("--exclude-module", unused))
    subprocess.run([*args, str(ROOT / "scripts/workstation.py")], check=True, cwd=ROOT)
    (dest / "config").mkdir()
    for name in (
        "camera_default.yaml",
        "calib_camera.yaml",
        "calib_stage2.yaml",
        "laser_stage1.yaml",
    ):
        shutil.copyfile(ROOT / "config" / name, dest / "config" / name)
    rel = Path("cad/fixed_optics_v3_5_clean/parameters.json")
    (dest / rel).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / rel, dest / rel)
    fw = ROOT / "firmware/bluepill"
    (dest / "firmware").mkdir()
    image = fw / "Opto3D_E6_USB_NoSerial.hex"
    info = verify(image)
    if info["revision"] != "E6" or info["usb_serial_index"] != 0:
        raise RuntimeError("Only the E6 USB NoSerial image may enter this package")
    shutil.copyfile(image, dest / "firmware" / image.name)
    (dest / "firmware" / "image.json").write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf8"
    )
    shutil.copytree(fw / "notices", dest / "firmware/notices")
    doc = ROOT / "docs" / f"{ALGORITHM_VERSION}_QUICKSTART.md"
    if doc.is_file():
        shutil.copyfile(doc, dest / "快速开始.md")
        (dest / "使用说明.txt").write_text(
            doc.read_text("utf8").replace("**", "").replace("# ", ""), encoding="utf-8-sig"
        )
    plate(dest / "回转标靶_原尺寸A4.pdf")
    template(dest / "标准件模板.csv")
    for title, mode in (("离线演示", "--offline"), ("虚拟整机", "--virtual")):
        (dest / (title + ".cmd")).write_text(
            f'@echo off\nstart "" "%~dp0Opto3D.exe" {mode}\n', encoding="ascii"
        )
    (dest / "虚拟整机_仅CPU.cmd").write_text(
        '@echo off\nstart "" "%~dp0Opto3D.exe" --virtual --cpu\n', encoding="ascii"
    )
    for title, mode in (
        ("一键离线验收", "--acceptance"),
        ("完整虚拟验收", "--virtual-test"),
        ("三件全流程验收", "--contest-test"),
    ):
        (dest / (title + ".cmd")).write_text(
            "@echo off\nsetlocal\necho Offline check running. Please wait...\n"
            f'start "" /wait "%~dp0Opto3D.exe" {mode} --workspace "%~dp0Checks"\n'
            "if errorlevel 1 (echo FAILED. See Checks. & pause & exit /b 1)\n"
            "echo PASS. Open the latest check.json in Checks.\npause\n",
            encoding="ascii",
        )
    notices(dest)
    with tempfile.TemporaryDirectory(prefix="opto_smoke_") as tmp:
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("QT_PLUGIN_PATH", None)
        env.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)
        subprocess.run(
            [str(dest / "Opto3D.exe"), "--self-test", "--workspace", tmp],
            cwd=tmp,
            timeout=90,
            check=True,
            env=env,
        )
        smoke = json.loads((Path(tmp) / "self_test.json").read_text("utf8"))
        if (
            not smoke["ok"]
            or not smoke["report"].get("pdf_available")
            or smoke["pixel_backend"] not in ("scalar", "ssse3")
            or smoke["report"]["algorithm"] != ALGORITHM_VERSION
        ):
            raise RuntimeError("Windows package lacks a working computation or PDF output")
        for k in ("self_test.png", "self_test.json"):
            shutil.copyfile(Path(tmp) / k, cache / k)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, default=ROOT / "dist" / ALGORITHM_VERSION)
    parser.add_argument("--cpu-only", action="store_true", help="Build without NVRTC or CUDA")
    options = parser.parse_args()
    print(build(options.dist.resolve(), cpu_only=options.cpu_only))

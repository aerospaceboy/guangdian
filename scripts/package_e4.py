"""Fixed inputs for the E4 Win64 distribution, source and offline exercise."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from package_e2 import ROOT, BINARY_FILES, CONFIG, PARAMETERS, archive, fixed, include, sha
from package_e3 import samples, source as base_source

FW = "Opto3D_E2_USB_NoSerial.hex"


def binary(base):
    files = fixed(
        base,
        [
            *BINARY_FILES,
            "虚拟整机_仅CPU.cmd",
            "firmware/" + FW,
            "firmware/image.json",
            PARAMETERS,
            *("config/" + k for k in CONFIG),
        ],
    )
    for name in ("_internal", "firmware/notices", "licenses"):
        include(files, base / name, base)
    for name in ("_internal/opto3d_pixels_v4.dll", "_internal/opto3d_spatial.ptx"):
        if name not in files:
            raise ValueError("Missing packaged acceleration module: " + name)
    identity = json.loads(files["firmware/image.json"].read_text("utf8"))
    if identity["hex_sha256"] != sha(files["firmware/" + FW]):
        raise ValueError("Wrong Blue Pill image")
    for dest, src in [
        ("快速开始.md", "docs/E4_QUICKSTART.md"),
        ("firmware/" + FW, "firmware/bluepill/" + FW),
        (PARAMETERS, PARAMETERS),
        *(("config/" + k, "config/" + k) for k in CONFIG),
    ]:
        if sha(files[dest]) != sha(ROOT / src):
            raise ValueError("Stale release input: " + dest)
    return files


def source():
    files = base_source()
    files.update(
        fixed(
            ROOT,
            [
                "scripts/build_cuda.py",
                "scripts/package_e4.py",
                "scripts/benchmark_e4.py",
                "scripts/verify_e4_risks.py",
                "scripts/verify_e4_echo_images.py",
                "scripts/verify_e4_fixed_calibration.py",
                "scripts/verify_e4_backends.py",
                "scripts/verify_e4_source.py",
                "scripts/report_e4.py",
                "scripts/benchmark_desktop_e4.py",
                "native/sensor.c",
                "native/stripes.c",
                "native/ridges.c",
                "native/spatial.cu",
                "docs/E4_QUICKSTART.md",
            ],
        )
    )
    include(
        files,
        ROOT / "docs/validation/e4",
        ROOT,
        {".md", ".csv", ".json", ".txt", ".png", ".pdf"},
    )
    files["README.md"] = """# Opto3D E4 软件源码

[操作指南](docs/E4_QUICKSTART.md) · [实验记录](docs/validation/e4/README.md) · [蓝板固件](firmware/bluepill/README.md)

演练入口为 python scripts/workstation.py --virtual。需 Python 3.10 以上和 requirements-desktop.txt 中的运行库。程序不自动下载依赖，不烧录硬件。E4 不要求升级控制板，本机蓝板保留 Opto3D_E2_USB_NoSerial.hex。

1. 不编译加速库也可用 CPU。运行 python scripts/build_optics.py 可用 GCC 构建图像加速库。
2. 可选运行 python scripts/build_cuda.py 构建点云 PTX。需要 NVRTC 及配套 builtins。可设置 OPTO3D_NVRTC 指向完整 DLL 路径。在 Windows 上也会查找当前 Python 环境里 PyTorch 提供的库。运行已构建好的工作站只需兼容的 NVIDIA 驱动，缺少 CUDA 时自动使用 CPU。
3. 用 python scripts/verify_offline.py --software-only 跑离线套件。未安装可选库时相应的硬件加速测试会标明跳过原因。附加测试使用 GCC、Poppler 和中文字体。生成 Windows 包还需要 PyInstaller 6，运行 python scripts/build_workstation.py，或加 --cpu-only 构建不含 PTX 的版本。
4. 原工程的历史相机图像、E3 封存对照、三件回放、机械实体、SDK 和全部设备数据不随源码分发。相关对照脚本需在原工程运行。独立的三件回放压缩包与 Windows 程序包另行提供。
""".encode("utf8")
    return files


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=["app", "source", "samples"])
    cli.add_argument("--out", type=Path, default=ROOT / "dist")
    cli.add_argument("--app", type=Path, default=ROOT / "dist/E4/Opto3D")
    cli.add_argument("--check", type=Path)
    args = cli.parse_args()
    if args.kind == "app":
        archive(args.out / "Opto3D_E4_Win64.zip", "Opto3D", binary(args.app))
    elif args.kind == "source":
        archive(args.out / "Opto3D_E4_source.zip", "Opto3D-E4", source())
    else:
        if not args.check:
            cli.error("pass --check for a verified --contest-test check.json")
        samples(
            args.check,
            args.out / "E4/三件回放",
            args.out / "Opto3D_E4_ThreeSamples.zip",
            version="E4",
        )


if __name__ == "__main__":
    main()

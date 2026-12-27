"""Package E5 and share the selected runtime and source lists with E6."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from package_e2 import (
    ROOT,
    BINARY_FILES,
    CONFIG,
    PARAMETERS,
    SCRIPTS,
    archive,
    fixed,
    include,
    sha,
)
from package_e3 import samples


def binary(base, version="E5"):
    if version not in ("E5", "E6"):
        raise ValueError(version)
    FW = f"Opto3D_{version}_USB_NoSerial.hex"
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
    ptx = "opto3d_spatial_v6.ptx" if version == "E6" else "opto3d_spatial.ptx"
    for name in (f"_internal/opto3d_pixels_v{version[1:]}.dll", "_internal/" + ptx):
        if name not in files:
            raise ValueError("Missing acceleration module: " + name)
    info = json.loads(files["firmware/image.json"].read_text("utf8"))
    if (
        info["hex_sha256"] != sha(files["firmware/" + FW])
        or info["revision"] != version
        or info["usb_serial_index"] != 0
    ):
        raise ValueError("Unexpected controller image")
    expected = {
        "快速开始.md": f"docs/{version}_QUICKSTART.md",
        "firmware/" + FW: "firmware/bluepill/" + FW,
        PARAMETERS: PARAMETERS,
        **{"config/" + k: "config/" + k for k in CONFIG},
    }
    if version == "E6":
        expected["_internal/opto3d/station/sections.html"] = "src/opto3d/station/sections.html"
    for path, original in expected.items():
        if sha(files[path]) != sha(ROOT / original):
            raise ValueError("Stale release input: " + path)
    return files


def source(version="E5"):
    extra = (
        "package_e3",
        "package_e4",
        "package_e5",
        "verify_generalization",
        "verify_depth_transfer",
        "verify_e3_matrix",
        "verify_specimens",
        "build_optics",
        "build_cuda",
        "benchmark_e4",
        "benchmark_e5",
        "verify_e4_backends",
        "verify_e5_quality",
        "verify_e4_echo_images",
        "verify_e4_source",
    )
    if version == "E6":
        extra += ("package_e6", "benchmark_e6", "inspect_sections", "verify_x02_placement")
    files = fixed(
        ROOT,
        [
            *("scripts/" + k + ".py" for k in (*SCRIPTS, *extra)),
            *("config/" + k for k in CONFIG),
            PARAMETERS,
            f"docs/{version}_QUICKSTART.md",
            "启动测量.cmd",
            "离线演示.cmd",
            "虚拟整机.cmd",
            "requirements.txt",
            "requirements-desktop.txt",
        ],
    )
    include(files, ROOT / "src/opto3d", ROOT, {".py"})
    if version == "E6":
        files.update(
            fixed(ROOT, ["src/opto3d/station/sections.html", "scripts/verify_sections.cjs"])
        )
    include(files, ROOT / "native", ROOT, {".c", ".cu"})
    include(files, ROOT / "firmware/bluepill", ROOT, {".py", ".c", ".h", ".hex", ".txt", ".md"})
    include(
        files,
        ROOT / ("docs/validation/" + version.lower()),
        ROOT,
        {".md", ".json", ".png", ".txt"},
    )
    for p in (ROOT / "tests").glob("test_*.py"):
        if p.stem not in {
            "test_camera_sdk_probe",
            "test_v35_release",
            "test_rev_f_board",
            "test_solidworks_parametric",
        }:
            files[p.relative_to(ROOT).as_posix()] = p
    files["README.md"] = f"""# Opto3D {version} 软件源码

[使用指南](docs/{version}_QUICKSTART.md)　[离线记录](docs/validation/{version.lower()}/README.md)　[蓝板固件](firmware/bluepill/README.md)

安装 requirements-desktop.txt 中的运行库后，在这里运行 python scripts/workstation.py --virtual。虚拟整机不接触硬件。
使用 Python 3.10 或更新版本。可用 GCC 编译 python scripts/build_optics.py。可选的 python scripts/build_cuda.py 需要 NVRTC，运行已构建的应用只需驱动。
离线检查用 python scripts/verify_offline.py --software-only。Windows 打包还需 PyInstaller 6，执行 python scripts/build_workstation.py。
应用包只随附 {version} 无序列号固件。源码保留了测试所需旧版 HEX 文件，切勿混刷。构建与测试不会自动烧录。
实拍图、硬件驱动、历史版本对照包、整机 CAD、设备会话和采集数据不在此包中。涉及这些数据的基准脚本须在完整项目中运行。
""".encode("utf8")
    if version == "E6":
        files[
            "README.md"
        ] += "\n截面复核页包含本地脚本，无需联网。用 scripts/inspect_sections.py 可以从旧版完整的测量结果另存页面。\n".encode("utf8")
    return files


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=("app", "source", "samples"))
    cli.add_argument("--app", type=Path, default=ROOT / "dist/E5/Opto3D")
    cli.add_argument("--out", type=Path, default=ROOT / "dist")
    cli.add_argument("--check", type=Path)
    opts = cli.parse_args()
    if opts.kind == "app":
        archive(opts.out / "Opto3D_E5_Win64.zip", "Opto3D", binary(opts.app))
    elif opts.kind == "source":
        archive(opts.out / "Opto3D_E5_source.zip", "Opto3D-E5", source())
    elif opts.check:
        samples(
            opts.check,
            opts.out / "E5/三件回放",
            opts.out / "Opto3D_E5_ThreeSamples.zip",
            version="E5",
        )
    else:
        cli.error("Pass a completed --contest-test check.json via --check")

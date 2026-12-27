"""Create narrow, verifiable E2 archives. Does not include operator sessions or live calibrations."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BINARY_FILES = (
    "Opto3D.exe",
    "快速开始.md",
    "使用说明.txt",
    "离线演示.cmd",
    "虚拟整机.cmd",
    "一键离线验收.cmd",
    "完整虚拟验收.cmd",
    "三件全流程验收.cmd",
    "回转标靶_原尺寸A4.pdf",
    "标准件模板.csv",
)
CONFIG = ("camera_default.yaml", "calib_camera.yaml", "calib_stage2.yaml", "laser_stage1.yaml")
PARAMETERS = "cad/fixed_optics_v3_5_clean/parameters.json"
SCRIPTS = (
    "workstation",
    "verify_saved_frames",
    "verify_offline",
    "verify_station_loop",
    "verify_image_scan",
    "synthetic_scan",
    "benchmark_steger",
    "build_workstation",
    "package_e2",
    "verify_portable",
    "run_camera_calib",
    "capture_calib_pairs",
    "run_laser_plane_calib",
    "run_volume",
    "run_camera_diagnostics",
    "run_camera_stage1",
    "run_laser_diff_debug",
    "run_single_profile_3d",
    "capture_exposure_bracket",
)
README = """# Opto3D E2 软件源码

[使用指南](docs/E2_QUICKSTART.md) · [验证记录](docs/validation/e2/README.md) · [下位机](firmware/bluepill/README.md)

适用 Python 3.10 或以上，依赖见 requirements-desktop.txt。运行 python scripts/workstation.py --offline 进入演练，--virtual 进入虚拟整机。运行 python scripts/verify_offline.py --software-only 做无设备回归。部分测试需要 GCC、中文字体和 Poppler。构建 Windows 版本另需 PyInstaller 6。

包含固件、Windows 应用源码、V3.5 光学参数、软件测试和离线验证摘要。未随附用户采集的图像、厂商 SDK、旧硬件工程和完整 CAD 文件。实拍复验需要原工程的 data 目录，性能对比还需要 Git 历史。另有独立的预编译 Win64 应用包与孔槽示例包。
"""


def sha(path):
    with Path(path).open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


def include(files, folder, base, extensions=None):
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    for p in folder.rglob("*"):
        if (
            not p.is_file()
            or any(x.startswith(".") or x == "__pycache__" for x in p.relative_to(base).parts)
            or p.suffix.lower() in (".pyc", ".pyo")
        ):
            continue
        if extensions and p.suffix.lower() not in extensions:
            continue
        files[p.relative_to(base).as_posix()] = p


def fixed(base, names):
    return {p: base / p for p in names}


def binary(base):
    files = fixed(base, BINARY_FILES)
    files.update(fixed(base, ["config/" + s for s in CONFIG] + [PARAMETERS]))
    files.update(fixed(base, ["firmware/Opto3D_E2.hex", "firmware/image.json"]))
    for item in ("_internal", "firmware/notices", "licenses"):
        include(files, base / item, base)
    if sha(base / "firmware/Opto3D_E2.hex") != sha(ROOT / "firmware/bluepill/Opto3D_E2.hex"):
        raise ValueError("Firmware differs from the checked image")
    for p in [PARAMETERS, *["config/" + s for s in CONFIG]]:
        if sha(base / p) != sha(ROOT / p):
            raise ValueError("Stale file: " + p)
    if sha(base / "快速开始.md") != sha(ROOT / "docs/E2_QUICKSTART.md"):
        raise ValueError("Bundled guide is out of date")
    return files


def source():
    files = fixed(
        ROOT,
        ["scripts/" + s + ".py" for s in SCRIPTS]
        + ["config/" + s for s in CONFIG]
        + [
            PARAMETERS,
            "启动测量.cmd",
            "离线演示.cmd",
            "虚拟整机.cmd",
            "docs/E2_QUICKSTART.md",
            "requirements.txt",
            "requirements-desktop.txt",
        ],
    )
    include(files, ROOT / "src/opto3d", ROOT, {".py"})
    include(
        files,
        ROOT / "firmware/bluepill",
        ROOT,
        {".c", ".h", ".py", ".md", ".txt", ".hex", ".html", ".pdf"},
    )
    include(
        files, ROOT / "docs/validation/e2", ROOT, {".md", ".json", ".csv", ".png", ".txt", ".pdf"}
    )
    for p in (ROOT / "tests").glob("test_*.py"):
        if p.stem not in (
            "test_v35_release",
            "test_solidworks_parametric",
            "test_camera_sdk_probe",
        ):
            files[p.relative_to(ROOT).as_posix()] = p
    files["README.md"] = README.encode("utf8")
    return files


def sample(base):
    info = json.loads((base / "session.json").read_text("utf8"))
    if (
        info.get("synthetic") is not True
        or info["format"] != "csv"
        or info["status"] != "complete"
        or info["case"] != "B_pockets"
        or info.get("axis_sha256") != sha(base / "calibration/calib_axis.yaml")
    ):
        raise ValueError("Only a verified synthetic profile sample is allowed")
    files = fixed(
        base,
        [
            "calibration/calib_axis.yaml",
            "参考高度图.png",
            "scan.csv",
            "session.json",
            "reference.json",
            "先读我.txt",
        ],
    )
    files.update(
        fixed(base, [f"profiles/{i:04d}_{s}.csv" for i in range(info["positions"]) for s in "ab"])
    )
    return files


def archive(output, top, files):
    output.parent.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name, p in files.items():
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError(name)
        hashes[name] = hashlib.sha256(p).hexdigest() if isinstance(p, bytes) else sha(p)
    manifest = "".join(hashes[name] + "  " + name + "\n" for name in sorted(hashes))
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, p in sorted(files.items()):
            if isinstance(p, bytes):
                z.writestr(top + "/" + name, p)
            else:
                z.write(p, top + "/" + name)
        z.writestr(top + "/SHA256SUMS.txt", manifest.encode("utf8"))
    with zipfile.ZipFile(output) as z:
        if z.testzip() is not None or len(z.namelist()) != len(files) + 1:
            raise RuntimeError("CRC or file count")
        for name, digest in hashes.items():
            if hashlib.sha256(z.read(top + "/" + name)).hexdigest() != digest:
                raise RuntimeError(name)
    print(
        json.dumps(
            dict(
                name=output.name,
                bytes=output.stat().st_size,
                files=len(files) + 1,
                sha256=sha(output),
            ),
            indent=2,
        )
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=["app", "source", "sample"])
    cli.add_argument("--app", type=Path, default=ROOT / "dist/E2/Opto3D")
    cli.add_argument("--sample", type=Path, default=ROOT / "dist/E2/演示数据_孔槽工件")
    cli.add_argument("--out", type=Path, default=ROOT / "dist")
    p = cli.parse_args()
    if p.kind == "app":
        archive(p.out / "Opto3D_E2_Win64.zip", "Opto3D", binary(p.app))
    if p.kind == "sample":
        archive(p.out / "Opto3D_E2_OfflineExample.zip", "演示数据_孔槽工件", sample(p.sample))
    if p.kind == "source":
        archive(p.out / "Opto3D_E2_source.zip", "Opto3D-E2", source())


if __name__ == "__main__":
    main()

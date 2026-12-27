"""Build separate E3 software, source and synthetic three-piece replay archives."""

from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import shutil
import sys
import zipfile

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

sys.path.insert(0, str(ROOT / "src"))
from opto3d.utils.atomic import write_json, write_text


def read(p):
    return Path(p).read_text("utf-8-sig")


def binary(base):
    files = fixed(base, BINARY_FILES)
    files.update(fixed(base, ["config/" + name for name in CONFIG] + [PARAMETERS]))
    files.update(fixed(base, ["firmware/Opto3D_E2.hex", "firmware/image.json"]))
    for name in ("_internal", "firmware/notices", "licenses"):
        include(files, base / name, base)
    if "_internal/opto3d_pixels_v3.dll" not in files:
        raise ValueError("Missing PC pixel kernel")
    compare = {
        "快速开始.md": "docs/E3_QUICKSTART.md",
        "firmware/Opto3D_E2.hex": "firmware/bluepill/Opto3D_E2.hex",
        PARAMETERS: PARAMETERS,
    }
    for p in CONFIG:
        compare["config/" + p] = "config/" + p
    for dest, src in compare.items():
        if sha(files[dest]) != sha(ROOT / src):
            raise ValueError(f"Stale version: {dest}")
    return files


def source():
    extra = (
        "package_e3",
        "verify_generalization",
        "verify_depth_transfer",
        "report_e3",
        "verify_e3_matrix",
        "verify_specimens",
        "build_optics",
        "benchmark_e3",
        "benchmark_desktop_e3",
    )
    files = fixed(
        ROOT,
        ["scripts/" + name + ".py" for name in (*SCRIPTS, *extra)]
        + ["config/" + name for name in CONFIG]
        + [
            PARAMETERS,
            "native/optics.c",
            "启动测量.cmd",
            "离线演示.cmd",
            "虚拟整机.cmd",
            "docs/E3_QUICKSTART.md",
            "docs/E2_QUICKSTART.md",
            "requirements.txt",
            "requirements-desktop.txt",
        ],
    )
    include(files, ROOT / "src/opto3d", ROOT, {".py"})
    include(files, ROOT / "firmware/bluepill", ROOT, {".py", ".c", ".h", ".hex", ".txt", ".md"})
    include(
        files, ROOT / "docs/validation/e3", ROOT, {".md", ".csv", ".json", ".txt", ".png", ".pdf"}
    )
    for p in (ROOT / "tests").glob("test_*.py"):
        if p.stem not in (
            "test_v35_release",
            "test_solidworks_parametric",
            "test_camera_sdk_probe",
        ):
            files[p.relative_to(ROOT).as_posix()] = p
    intro = """# Opto3D E3 软件源码

[操作指南](docs/E3_QUICKSTART.md) · [验收记录](docs/validation/e3/README.md) · [E2 控制器](firmware/bluepill/README.md)

电脑端运行环境为 Python 3.10 及以上，安装 requirements-desktop.txt 所列依赖。在根目录运行 python scripts/workstation.py --virtual。源码默认可以使用 NumPy，运行 python scripts/build_optics.py 可用本机 GCC 构建可选 CPU 加速库。编译 Windows 应用还需要 PyInstaller 6。程序无自动下载或自动烧录操作。

独立离线回归使用 python scripts/verify_offline.py --software-only。附加验证需要桌面 GCC、Poppler 和中文字体。完整机械静态审计、真机探测、旧控制板工程、厂商 SDK、实拍照片和 Git 记录未打包。核查实物样件的实体文件时在原项目运行 verify_specimens.py。保留 E2 固件与协议，新光学程序不依赖固件升级。
"""
    files["README.md"] = intro.encode("utf8")
    return files


def samples(check, destination, output, *, version="E3"):
    from opto3d.scanning.devices import Cancel
    from opto3d.scanning.workbench import Workbench

    record = json.loads(read(check))
    event = record["competition"]
    root = check.resolve().parent
    if not (
        record["ok"]
        and not record["hardware"]
        and record["mode"] == "contest"
        and event["status"] == "complete"
        and event["synthetic"]
        and len(event["items"]) == 3
    ):
        raise ValueError("Only passed virtual exercises are allowed")
    if destination.exists() or output.exists():
        raise FileExistsError("Choose a new destination")
    names = ("01_圆柱", "02_偏心盲孔与方槽", "03_自由曲面")
    text = [
        f"Opto3D {version}    /    三件模拟回放",
        "",
        "请从离线演示选择任一工件的 scan.csv，保留同目录的全部文件。",
        "每件 720 个工位、1440 份三维截面，来自合成光条成像，不能用于实机标定或现场成绩。",
        "",
    ]
    if version == "E6":
        text.append("各目录可直接双击截面复核.html，无需安装工作站。")
    for name, row, observed in zip(names, event["items"], record["scans"]):
        center = Path(row["folder"]).resolve()
        src = center.parent
        if not src.is_relative_to(root) or not observed["replay_identical"]:
            raise ValueError("Unexpected replay source")
        meta = json.loads(read(src / "session.json"))
        original = json.loads(read(center / "report.json"))
        if (
            meta.get("synthetic") is not True
            or meta.get("format") != "npz"
            or meta.get("serial") != "SIM-E2"
            or not original["synthetic"]
            or original.get("algorithm") != version
            or meta["run_id"] != row["run_id"]
        ):
            raise ValueError(f"Only {version} synthetic NPZ test runs may be exported")
        dest = destination / name
        (dest / "calibration").mkdir(parents=True)
        for f in ("profiles.npz", "scan.csv"):
            shutil.copyfile(src / f, dest / f)
        for f, label in (("cloud", "点云"), ("height", "高度图")):
            shutil.copyfile(center / (f + ".png"), dest / ("参考" + label + ".png"))
        if version == "E6":
            from opto3d.scanning.diagnostics import scan_record

            if meta["controller"] != "E6":
                raise ValueError("E6 examples need controller evidence")
            scan_record(meta, 720)
            shutil.copyfile(center / "截面复核.html", dest / "截面复核.html")
        axis = dest / "calibration/calib_axis.yaml"
        write_text(
            axis,
            "# SIMULATION ONLY. 禁止作为实机标定。\n" + read(src / "calibration/calib_axis.yaml"),
        )
        meta.pop("calibration_id")
        meta.update(axis_sha256=sha(axis), data_origin="Projected synthetic image exercise")
        write_json(dest / "session.json", meta)
        expected = {
            k: original[k]
            for k in (
                "height_mm3",
                "slices_mm3",
                "mesh_mm3",
                "volume_cm3",
                "points",
                "missing_fraction",
                "channel_agreement",
                "signal_quality",
            )
        }
        write_json(
            dest / "reference.json",
            dict(
                case=observed["case"],
                truth_cm3=observed["truth_cm3"],
                synthetic=True,
                errors_pct=observed["errors_pct"],
                expected=expected,
            ),
        )
        text.append(
            f"{name}   真值 {observed['truth_cm3']:.6f} cm³    主值 {original['volume_cm3']:.6f} cm³"
        )
    files = {}
    write_text(destination / "先读我.txt", "\ufeff" + "\n".join(text) + "\n")
    include(files, destination, destination)
    if len(files) != (25 if version == "E6" else 22):
        raise ValueError("Unexpected number of example files")
    archive(output, "三件回放", files)
    with TemporaryDirectory(prefix="opto_replay_") as d:
        d = Path(d)
        with zipfile.ZipFile(output) as z:
            z.extractall(d)
        work = Workbench(d / "复验", offline=True)
        for name in names:
            folder = d / "三件回放" / name
            ref = json.loads(read(folder / "reference.json"))
            r = work.execute(
                "replay",
                dict(path=folder / "scan.csv"),
                Cancel(),
                lambda *_: None,
                lambda *_: None,
            )
            if (
                not r.report["synthetic"]
                or r.report["warnings"]
                or r.report["correction"]["applied"]
                or not r.report["replayed"]
                or not all(r.report[k] == v for k, v in ref["expected"].items())
                or sha(r.folder / "height.png") != sha(folder / "参考高度图.png")
            ):
                raise ValueError(f"Replay failed for {name}")
            print("Verified", name, r.report["volume_cm3"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["app", "source", "samples"])
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--app", type=Path, default=ROOT / "dist/E3/Opto3D")
    parser.add_argument("--check", type=Path)
    p = parser.parse_args()
    if p.kind == "app":
        archive(p.out / "Opto3D_E3_Win64.zip", "Opto3D", binary(p.app))
    elif p.kind == "source":
        archive(p.out / "Opto3D_E3_source.zip", "Opto3D-E3", source())
    else:
        if not p.check:
            parser.error("--check requires a complete --contest-test check.json")
        samples(p.check, p.out / "E3/三件回放", p.out / "Opto3D_E3_ThreeSamples.zip")


if __name__ == "__main__":
    main()

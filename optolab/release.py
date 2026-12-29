"""Assemble or recheck narrowly scoped OptoLab archives."""

from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as ET

from . import LAB_DIST, ROOT, VERSION
from .build_app import digest
from .build_examples import RUNS


def select(root, folder, ext=None):
    path = root / folder
    if not path.is_dir():
        raise FileNotFoundError(folder)
    files = {}
    for p in sorted(path.rglob("*")):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() not in {".pyc", ".pyo"}:
            if ext is not None and p.suffix.lower() not in ext:
                continue
            if any(
                part.startswith(".") or part == "__pycache__" for part in p.relative_to(root).parts
            ):
                continue
            files[p.relative_to(root).as_posix()] = p
    return files


def app_files(app, examples):
    files = {}
    for key in [
        "OptoLab.exe",
        "双光扫描实验台.html",
        "先读我.txt",
        "使用指南.md",
        "cad/fixed_optics_v3_5_clean/parameters.json",
        "config/calib_camera.yaml",
        "config/calib_stage2.yaml",
        "config/laser_stage1.yaml",
    ]:
        files[key] = app / key
    for folder in ("licenses", "_internal"):
        files.update(select(app, folder))
    if digest(app / "使用指南.md") != digest(ROOT / "docs/OptoLab_使用指南.md"):
        raise ValueError("Rebuild with the latest guide")
    for name in (
        "config/calib_camera.yaml",
        "config/calib_stage2.yaml",
        "config/laser_stage1.yaml",
        "cad/fixed_optics_v3_5_clean/parameters.json",
    ):
        if digest(app / name) != digest(ROOT / name):
            raise ValueError("Stale input " + name)
    permitted = {"模拟摆位真值.json", "模拟停机/session.json"}
    for sub in [v[0] for v in RUNS] + ["06_孔槽方体_同圈复算"]:
        permitted.update(f"测量记录/{sub}/{f}" for f in ("report.json", "height.npz"))
    for n in (500, 1000, 1500, 2000, 3000, 5000):
        permitted.update(
            f"曝光测试/曝光_{n:05d}/{f}" for f in ("off.bmp", "a.bmp", "b.bmp", "triplet.json")
        )
    content = select(app / "演示数据", ".")
    if set(content) != permitted:
        raise ValueError("Only generated demonstrations may be shipped")
    for key, path in content.items():
        if digest(path) != digest(examples / key):
            raise ValueError("Example changed " + key)
        if (
            key.endswith(".json")
            and json.loads(path.read_text("utf8")).get("synthetic") is not True
        ):
            raise ValueError("Expected simulated data")
        files["演示数据/" + key] = path
    if "_internal/surface-template.html" not in files:
        raise ValueError("No 3D inspector")
    if any(k.endswith((".hex", ".SLDPRT", ".SLDASM")) for k in files):
        raise ValueError("Non-app artifact")
    return files


def source_files():
    fixed = [
        "启动光测实验室.cmd",
        "requirements.txt",
        "requirements-desktop.txt",
        "docs/OptoLab_使用指南.md",
        "cad/fixed_optics_v3_5_clean/parameters.json",
        "cad/fixed_optics_v3_5_clean/14_整机交互三维预览HTML/V35_Assembly_Animation.html",
        "src/opto3d/__init__.py",
        "src/opto3d/simulation.py",
    ]
    fixed += ["config/" + k + ".yaml" for k in ("calib_camera", "calib_stage2", "laser_stage1")]
    fixed += [
        "scripts/" + k + ".py"
        for k in (
            "verify_image_scan",
            "verify_generalization",
            "check_hidden_floor",
            "verify_x02_placement",
            "verify_station_loop",
            "verify_offline",
            "build_optics",
            "build_cuda",
        )
    ]
    fixed += [
        "firmware/bluepill/" + k
        for k in ("mock_io.h", "controller.h", "sequence.h", "test_protocol.c")
    ]
    data = {k: ROOT / k for k in fixed}
    data.update(select(ROOT, "optolab", {".py", ".txt", ".js", ".cjs", ".md", ".html"}))
    data.update(select(ROOT, "native", {".c", ".cu"}))
    for module in (
        "camera",
        "motion",
        "laser",
        "calibration",
        "reconstruction",
        "station",
        "scanning",
        "utils",
        "volume",
    ):
        data.update(select(ROOT, "src/opto3d/" + module, {".py", ".html"}))
    for records in ("docs/validation/lab1", "docs/validation/lab1_1", "docs/validation/lab1_2"):
        if (ROOT / records).is_dir():
            data.update(select(ROOT, records, {".md", ".json", ".png", ".html"}))
    data["README.md"] = ROOT / "docs/OptoLab_使用指南.md"
    return data


def pack(path, folder, files):
    if len(files) < 1 or any(not p.is_file() or p.is_symlink() for p in files.values()):
        raise ValueError(
            "Unresolved package input(s): " + str([k for k, p in files.items() if not p.is_file()])
        )
    if any(
        ".." in Path(k).parts or Path(k).is_absolute() or "v3_4" in k.lower() or "v34" in k.lower()
        for k in files
    ):
        raise ValueError("Unexpected archive path")
    hashes = {k: digest(v) for k, v in files.items()}
    content = "".join(f"{value}  {key}\n" for key, value in sorted(hashes.items()))
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists():
        raise FileExistsError(path)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix="pack_") as temp:
        tmp = Path(temp) / path.name
        with ZipFile(tmp, "x", compression=ZIP_DEFLATED, compresslevel=6) as z:
            for k, file in sorted(files.items()):
                z.write(file, folder + "/" + k)
            z.writestr(folder + "/SHA256SUMS.txt", content.encode("utf8"))
        check(tmp, folder, hashes)
        if path.exists():
            raise FileExistsError(path)
        tmp.rename(path)
    print(path.name, len(files), path.stat().st_size, digest(path), flush=True)


def check(path, folder, ref=None):
    with ZipFile(path) as z:
        root = folder + "/"
        entries = z.read(root + "SHA256SUMS.txt").decode("utf8").splitlines()
        hashes = {}
        for line in entries:
            token, key = line.split("  ", 1)
            if key in hashes or Path(key).is_absolute() or ".." in Path(key).parts:
                raise ValueError("Duplicate or unsafe input")
            hashes[key] = token
        if ref is not None and ref != hashes:
            raise ValueError("Unexpected release content")
        if (
            set(z.namelist()) != {root + k for k in hashes} | {root + "SHA256SUMS.txt"}
            or len(z.namelist()) != len(hashes) + 1
        ):
            raise ValueError("Archive listing mismatch")
        for k, expected in hashes.items():
            if hashlib.sha256(z.read(root + k)).hexdigest() != expected:
                raise ValueError(k)
    return hashes


def run_archive(path, out, full=True):
    verified = check(path, "OptoLab")
    out = out.resolve()
    out.mkdir(exist_ok=False, parents=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            ("PYTHON", "CONDA", "OPTO3D_", "_PYI_", "QT_", "VIRTUAL_ENV", "MVS_", "MVCAM")
        )
    }
    safe = os.environ.get("WINDIR", "C:/Windows")
    env["PATH"] = os.pathsep.join([safe + "/System32", safe])
    status = dict(
        app=path.name,
        sha256=digest(path),
        hardware=False,
        files=len(verified),
        chinese_path=True,
        system_path_only=True,
        runs=[],
    )
    with tempfile.TemporaryDirectory(prefix="lab_review_") as tmp:
        base = Path(tmp) / "光测 独立检查"
        with ZipFile(path) as z:
            z.extractall(base)
        app = base / "OptoLab"
        for k, sha in verified.items():
            if digest(app / k) != sha:
                raise ValueError("Extracted payload differs " + k)
        for name in (("auto", "cpu") if full else ("auto",)):
            dest = out / name
            cmd = [str(app / "OptoLab.exe"), "--self-test", str(dest), "--full"]
            if name == "cpu":
                cmd.append("--cpu")
            subprocess.run(
                cmd,
                env=env,
                cwd=base,
                timeout=600,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            result = json.loads((dest / "check.json").read_text("utf8"))
            if not result["ok"] or result["hardware"] or not result["unchanged"]:
                raise ValueError("Broken desktop validation")
            precision = result["precision"]
            if name == "cpu":
                if "device" in precision["compute"]:
                    raise ValueError("Unexpected CUDA")
                for k in ("baseline_cm3", "p1_cm3", "candidate_cm3", "changed", "method"):
                    if precision[k] != status["runs"][0]["precision"][k]:
                        raise ValueError(k)
            result["mode"] = name
            status["runs"].append(result)
            print(name, precision, flush=True)
        if set(verified) | {"SHA256SUMS.txt"} != {
            p.relative_to(app).as_posix() for p in app.rglob("*") if p.is_file()
        }:
            raise ValueError("Files changed inside the application directory")
    (out / "portable.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", "utf8"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=["app", "source", "web", "verify"])
    p.add_argument("--dist", type=Path, default=LAB_DIST)
    p.add_argument("--out", type=Path, default=ROOT / "dist")
    p.add_argument("--examples", type=Path, default=ROOT / "build/lab1/examples")
    p.add_argument("--check", type=Path)
    args = p.parse_args()
    app = args.out / f"OptoLab_{VERSION}_Win64.zip"
    if args.kind == "app":
        pack(app, "OptoLab", app_files(args.dist / "OptoLab", args.examples))
    elif args.kind == "source":
        pack(args.out / f"OptoLab_{VERSION}_Source.zip", f"OptoLab-{VERSION}", source_files())
    elif args.kind == "web":
        pages = select(args.dist, "三维复核示例", {".html"})
        pages["双光扫描实验台.html"] = args.dist / "双光扫描实验台.html"
        if len(pages) != 4:
            raise ValueError("Expected three comparisons and one optics model")
        pack(args.out / f"OptoLab_{VERSION}_Web.zip", "光测实验室_网页", pages)
    elif args.check:
        run_archive(app, args.check)
    else:
        p.error("Pass --check NEW_DIRECTORY for verification")


if __name__ == "__main__":
    main()

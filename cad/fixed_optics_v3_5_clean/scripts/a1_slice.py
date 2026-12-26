"""Bambu Studio CLI offline test; only writes reports, never connects to a printer.
Generated motion files and local preset expansions stay in a private temporary folder.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import csv
import os
import hashlib
import json
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PRINT = ROOT / "08_打印排版3MF"
DEFAULTS = (
    "machine/Bambu Lab A1 0.4 nozzle.json",
    "process/0.20mm Standard @BBL A1.json",
    "filament/Bambu PLA Basic @BBL A1.json",
)
FINE = {"02", "04B", "09", "11", "12", "14A", "14B"}
SUPPORT = {"02", "04B", "14A", "14B"}


def resolve(p):
    src = json.loads(p.read_text("utf-8-sig"))
    merged = resolve(p.with_name(src["inherits"] + ".json")) if src.get("inherits") else {}
    for item in src.get("include", []):
        merged.update(resolve(p.with_name(item + ".json")))
    merged.update(src)
    for k in ("include", "inherits"):
        merged.pop(k, None)
    return merged


def support_heights(gcode, source):
    """Find highest support toolpath at each of the three critical 04B parts."""
    with zipfile.ZipFile(source) as z:
        doc = ET.fromstring(z.read("3D/3dmodel.model"))
    names = {x.get("id"): x.get("name").removeprefix("FX35_") for x in doc.findall(".//{*}object")}
    centers = {}
    for item in doc.findall(".//{*}item"):
        name = names[item.get("objectid")]
        if name in {"T06_Seat", "T03_Hub", "T21_Cap"}:
            xy = list(map(float, item.get("transform").split()))[-3:-1]
            centers[name] = xy
    z_height, support = 0, False
    top = {}
    with gcode.open("r", encoding="utf8", errors="replace") as stream:
        for line in stream:
            if line.startswith("; FEATURE:"):
                support = line.split(":", 1)[1].strip().startswith("Support")
            elif line.startswith("; Z_HEIGHT:"):
                z_height = float(line.split(":", 1)[1])
            elif support and line.startswith("G1 X") and " E" in line:
                point = re.match(r"G1 X([-0-9.]+) Y([-0-9.]+).* E([0-9.]+)", line)
                if not point or float(point[3]) <= 0:
                    continue
                x, y = float(point[1]), float(point[2])
                for key, (cx, cy) in centers.items():
                    radius = 31 if key == "T03_Hub" else 37.1
                    if (x - cx) ** 2 + (y - cy) ** 2 <= radius**2:
                        top[key] = max(top.get(key, 0), z_height)
    return top


def trial(folder, source, prefix, profiles, exe):
    env = os.environ.copy()
    for key in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "USERPROFILE"):
        directory = folder / key
        directory.mkdir()
        env[key] = str(directory)
    files = []
    for i, rel in enumerate(DEFAULTS):
        cfg = resolve(profiles / rel)
        if i == 1:
            cfg.update(
                layer_height="0.10" if prefix in FINE else "0.20",
                initial_layer_print_height="0.20",
                enable_support=str(int(prefix in SUPPORT)),
                support_type="normal(auto)",
                support_on_build_plate_only="0",
                wall_loops="4",
                sparse_infill_density="35%",
            )
        f = folder / f"profile{i}.json"
        f.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf8")
        files.append(f)
    args = [
        exe,
        "--load-settings",
        f"{files[0]};{files[1]}",
        "--load-filaments",
        files[2],
        "--outputdir",
        folder,
        "--slice",
        "0",
        "--arrange",
        "0",
        "--orient",
        "0",
        "--export-3mf",
        "test.3mf",
        source,
    ]
    r = subprocess.run(
        list(map(str, args)),
        cwd=folder,
        env=env,
        timeout=210,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if r.returncode:
        raise RuntimeError((prefix, r.returncode, r.stderr.decode("utf8", "replace")[-600:]))
    meta = json.loads((folder / "result.json").read_text("utf8"))
    assert r.returncode == meta["return_code"] == 0, (prefix, meta)
    assert len(meta["sliced_plates"]) == 1
    plate = meta["sliced_plates"][0]
    with zipfile.ZipFile(folder / "test.3mf") as z:
        assert z.testzip() is None
        parts = json.loads(z.read("Metadata/plate_1.json"))["bbox_objects"]
        settings = json.loads(z.read("Metadata/project_settings.config"))
    with zipfile.ZipFile(source) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
        assert len(parts) == len(root.findall(".//{*}item"))
    assert settings["printer_settings_id"] == "Bambu Lab A1 0.4 nozzle"
    assert settings["filament_settings_id"] == ["Bambu PLA Basic @BBL A1"]
    assert int(settings["wall_loops"]) == 4 and settings["sparse_infill_density"] == "35%"
    assert bool(int(settings["enable_support"])) == (prefix in SUPPORT)
    with (folder / "plate_1.gcode").open("r", encoding="utf8", errors="replace") as f:
        header = f.read(2000)
    labels = re.findall(r"^; object max height: (.*)$", header, re.M)
    heights = (
        sorted(float(h) for h in labels[0].split(","))
        if labels
        else [float(re.search(r"max_z_height: ([0-9.]+)", header)[1])]
    )
    assert len(heights) == len(parts)
    if prefix == "04B":
        assert heights.count(70.5) == 4 and 62.0 in heights and 13.0 in heights
    if prefix == "14A":
        assert sum(abs(p["area"] - 337.512) < 0.1 for p in parts) == 3
    if prefix == "14B":
        assert heights.count(7.5) == 4
    row = dict(
        file=source.name,
        sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        version=header.splitlines()[1].strip("; "),
        count=len(parts),
        heights_mm=heights,
        layer_mm=float(settings["layer_height"]),
        first_layer_mm=float(settings["initial_layer_print_height"]),
        walls=int(settings["wall_loops"]),
        infill=settings["sparse_infill_density"],
        support=prefix in SUPPORT,
        brim=settings["brim_type"],
        support_seconds=round(plate["feature_type_times"].get("Support", 0), 2),
        seconds=round(plate["total_predication"], 2),
        grams=round(plate["filaments"][0]["total_used_g"], 3),
        first_layer_mm2=[round(p["area"], 3) for p in parts],
        warning=plate.get("warning_message", ""),
    )
    if prefix == "04B":
        row["support_top_z_mm"] = support_heights(folder / "plate_1.gcode", source)
    return row


def main():
    exe = Path(os.environ.get("BAMBU_EXE", r"D:\bambu\Bambu Studio\bambu-studio.exe"))
    profiles = Path(os.environ["APPDATA"]) / "BambuStudio/system/BBL"
    results = {}
    for f in sorted(PRINT.glob("*.3mf")):
        code = f.name.split("_")[0]
        if code in {"01", "04", "14", "15"}:
            continue
        with TemporaryDirectory(prefix="V35X42S_", ignore_cleanup_errors=True) as tmp:
            row = trial(Path(tmp), f, code, profiles, exe)
        print(code, row["count"], row["grams"], row["seconds"], row["warning"], flush=True)
        results[code] = row
    assert len(results) == 14 and sum(r["count"] for r in results.values()) == 81
    (ROOT / "evidence" / "a1_slice.json").write_text(
        json.dumps({"profiles": DEFAULTS, "plates": results}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf8",
    )
    with (PRINT / "V35_A1_试切配置与估算.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "文件名",
                "件数",
                "层高mm",
                "首层mm",
                "墙层数",
                "填充",
                "普通自动支撑",
                "裙边模式",
                "耗材g",
                "分钟",
                "切片警告",
            ]
        )
        for r in results.values():
            w.writerow(
                [
                    r["file"],
                    r["count"],
                    r["layer_mm"],
                    r["first_layer_mm"],
                    r["walls"],
                    r["infill"],
                    "开" if r["support"] else "关",
                    r["brim"],
                    r["grams"],
                    round(r["seconds"] / 60, 1),
                    r["warning"] or "无",
                ]
            )


if __name__ == "__main__":
    main()

"""Export the two alternatives together, with all local assembly dependencies."""

import csv
from pathlib import Path
from collections import Counter
import hashlib, json, io, zipfile, re
from p03_fixed import (
    R,
    OUT,
    NATIVE,
    PICS,
    AUDIT,
    PLATES,
    STEP,
    STL,
    models,
    items,
    stem,
    FORK,
    CAP,
    layout,
    hole,
    newpath,
    record,
)
from p03_plates import DIRECT, CAPS, TEST, REST
from p03_check import unpack, sha


def get(name):
    return json.loads((AUDIT / (name + ".json")).read_text("utf8"))


def shop():
    stream = io.StringIO(newline="")
    w = csv.writer(stream)
    w.writerow(["选用方式", "零件或盘号", "数量", "单位", "安装位置或说明"])
    for n, desc in zip(
        layout,
        (
            "相机 51.892°，右挂，一道缺口",
            "激光 A 66.438°，左挂，两道缺口",
            "激光 B 66.438°，右挂，两道缺口",
        ),
    ):
        w.writerow(["一体叉 01F", stem(FORK[n]), 1, "件", desc])
    for n, title, qty in [("camera", "相机", 1), ("A", "激光 A、B", 2)]:
        for side in (-1, 1):
            w.writerow(
                [
                    "旧叉加盖 01K",
                    stem(CAP[n, side]),
                    qty,
                    "件",
                    title + (" 局部 +X" if side > 0 else " 局部 -X"),
                ]
            )
    for part, qty, details in [
        ("M4×16", 12, "每支光学头两侧各 2 颗。按头下长度核对。"),
        ("Ø9×1 M4平垫", 12, "每颗螺钉头下 1 片"),
        ("M4嵌件", 12, "沿用夹具内嵌件，标称长度7.8"),
        ("M5×20", 6, "先固定空叉，原调整垫和槽母沿用"),
        ("P01_CamCage", 1, "已打印相机架"),
        ("P02_LaserCollar", 2, "已打印激光上夹"),
        ("P02_LaserJaw", 2, "已打印激光压块"),
    ]:
        w.writerow(["两版均沿用", part, qty, "件", details])
    for k in (TEST, REST, CAPS, DIRECT):
        t = get(k)["slice"]
        w.writerow(
            [
                "选盘，勿重复打印",
                t["file"],
                t["count"],
                "件",
                f"{t['grams']} g，约 {round(t['seconds']/60)} 分钟，"
                + ("有支撑" if t["support"] else "无支撑"),
            ]
        )
    return stream.getvalue().encode("utf-8-sig")


def inspect():
    assert set(unpack()) == set(models()) | {"P03_Fork2020_R", "P03_Fork2020_L"}
    assert len(get("parts")["parts"]) == 7
    for k, a in get("parts")["parts"].items():
        assert (
            not a["feature_errors"]
            and not a["warnings"]
            and a["solid_body_count"] == 1
            and a["pitch_error_deg"] < 1e-7
        )
    for k in ["direct", "reuse", "tools", "views"]:
        for record in get(k)["records"].values():
            assert not record["interferences"] and not record["warnings"]
    physical = get("mesh_checks")
    for mode, qty in (("direct", 0), ("reuse", 6)):
        records = get(mode)["records"]
        full = records["P03_" + mode + "_Full"]
        part = records["P03_" + mode + "_Optics"]
        assert (
            full["leaf_parts"] == 496 + qty
            and full["top"] == 478 + qty
            and part["top"] == 102 + qty
        )
        assert all(r["reopened"] and not r["unresolved"] for r in [full, part])
        assert get("tools")["records"][mode + "_pivot_before_top"]["tool_count"] == 12
        assert (
            sum(physical[mode]["rays"]["counts"].values()) == 950
            and not physical[mode]["rays"]["hits"]
        )
        assert (
            len(physical[mode]["fasteners"]) == 12
            and max(a["axis_error_mm"] for a in physical[mode]["fasteners"]) < 1e-6
        )
        step = (STEP / ("FX35_P03_" + mode + "_Optics.STEP")).read_text("latin1")
        assert (
            step.count("NEXT_ASSEMBLY_USAGE_OCCURRENCE") == part["top"]
            and "END-ISO-10303-21;" in step
        )
    assert len(get("viewer")["checks"]) == 27
    for p in (OUT / "README.md", OUT / "P03_定角对比.html"):
        txt = p.read_text("utf8")
        links = (
            re.findall(r"\]\(([^)]+)\)", txt)
            if p.suffix == ".md"
            else re.findall('href="(.*?)"', txt)
        )
        for link in links:
            assert (OUT / link).is_file(), link
    return True


def package():
    bill = OUT / "P03_安装清单.csv"
    if bill.is_file():
        assert bill.read_bytes() == shop()
    else:
        with newpath(bill).open("xb") as f:
            f.write(shop())
    inspect()
    entries = {
        p.relative_to(OUT).as_posix(): p
        for p in OUT.rglob("*")
        if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() not in (".zip", ".bmp")
    }
    # All dependencies are alongside the assembly files in the portable copy.
    deps = {it["k"] for it in items if it["g"] != "envelope"}
    paths = [R / "04_SolidWorks原生零件" / (stem(k) + ".SLDPRT") for k in deps]
    paths.append(R / "05_SolidWorks整机装配体/FX35_ROTOR_R.SLDASM")
    assert all(p.is_file() for p in paths)
    for p in paths:
        entries["SolidWorks/" + p.name] = p
    for name in entries:
        assert not any(tag in name.lower() for tag in ("v3_4", "~$", "../"))
    text = "".join(f"{sha(p)}  {path}\n" for path, p in sorted(entries.items()))
    out = newpath(OUT / "V35_P03_定角选件.zip")
    with zipfile.ZipFile(out, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as f:
        for key, p in sorted(entries.items()):
            f.write(p, "V35_P03/" + key)
        f.writestr("V35_P03/SHA256SUMS.txt", text.encode("utf8"))
    with zipfile.ZipFile(out) as f:
        assert f.testzip() is None
        assert len(f.namelist()) == len(entries) + 1
        for line in f.read("V35_P03/SHA256SUMS.txt").decode("utf8").splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256(f.read("V35_P03/" + name)).hexdigest() == digest
    print(out.name, len(entries) + 1, out.stat().st_size, sha(out))


if __name__ == "__main__":
    package()

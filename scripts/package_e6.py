"""Build E6 delivery archives. No personal data, hardware sessions or old CAD."""

from pathlib import Path
import argparse
import json
import sys

from package_e2 import ROOT, archive
from package_e3 import samples
from package_e5 import binary as workstation_files, source as source_files


def binary(base):
    return workstation_files(base, version="E6")


def demos(out, scans, quality):
    """Four independent, browser-readable examples. Never open unlabelled real scans."""
    sys.path.insert(0, str(ROOT / "src"))
    from opto3d.scanning.analysis import replay, simulate
    from opto3d.station.sections import viewer, from_folder

    demo = out / "E6/截面演示"
    if demo.exists():
        raise FileExistsError(demo)
    (scan,) = scans.glob("02*/scan.csv")
    meta = json.loads((scan.parent / "session.json").read_text("utf8"))
    if meta.get("synthetic") is not True or meta.get("case") != "B_pockets":
        raise ValueError("Expected a synthetic pocket fixture")
    p = replay(scan, scan.parent / "calibration", save_cloud=False)
    hole = simulate("B_through", step=0.5, save_cloud=False)
    if len(p.report["depressions"]) != 2 or hole.report["depressions"][0]["kind"] != "platen":
        raise ValueError("Missing section review landmarks")
    pages = {
        "01_盲孔与方槽.html": viewer(p.report, p.grid),
        "02_通孔.html": viewer(hole.report, hole.grid),
    }
    for title, path, flag in [
        ("03_内部缺测.html", quality / "both_missing", "interior_gaps"),
        ("04_重复光条.html", quality / "images/image_both_halves", "secondary_echo"),
    ]:
        r = json.loads((path / "report.json").read_text("utf8"))
        if (
            r["synthetic"] is not True
            or r["algorithm"] != "E6"
            or not r["repeatability"].get(flag)
        ):
            raise ValueError("Only synthetic E6 verification cases may be exported")
        pages[title] = from_folder(path)
    demo.mkdir(parents=True, exist_ok=False)
    for name, page in pages.items():
        with (demo / name).open("x", encoding="utf8", newline="\n") as f:
            f.write(page)
    archive(out / "Opto3D_E6_Sections.zip", "截面演示", {name: demo / name for name in pages})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=["app", "source", "samples", "sections"])
    cli.add_argument("--app", type=Path, default=ROOT / "dist/E6/Opto3D")
    cli.add_argument("--out", type=Path, default=ROOT / "dist")
    cli.add_argument("--check", type=Path)
    cli.add_argument("--samples", type=Path, default=ROOT / "dist/E6/三件回放")
    cli.add_argument("--quality", type=Path)
    a = cli.parse_args()
    if a.kind == "app":
        archive(a.out / "Opto3D_E6_Win64.zip", "Opto3D", binary(a.app))
    elif a.kind == "source":
        archive(a.out / "Opto3D_E6_source.zip", "Opto3D-E6", source_files("E6"))
    elif a.kind == "samples" and a.check:
        samples(
            a.check, a.out / "E6/三件回放", a.out / "Opto3D_E6_ThreeSamples.zip", version="E6"
        )
    elif a.kind == "sections" and a.quality:
        demos(a.out, a.samples, a.quality)
    else:
        cli.error("Use --check with samples or --quality with sections")


if __name__ == "__main__":
    main()

"""Bundle the archived V3.5 subassemblies and local Three.js renderer into one file."""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import re
import subprocess
import zlib

import numpy as np

from . import ROOT
from opto3d.simulation import geometry

SOURCE = Path(__file__).parent / "optics"
ARCHIVE = ROOT / "cad/fixed_optics_v3_5_clean/14_整机交互三维预览HTML/V35_Assembly_Animation.html"


def model():
    cfg, camera, rot, pupil, _ = geometry()
    beams = []
    for key in ("A", "B"):
        center = np.asarray(cfg[key], float)
        d = np.array(cfg["laser_aim"]) - center
        tip = center + d / np.linalg.norm(d) * cfg["laser_l"] / 2
        beams.append(
            dict(
                center=center.tolist(),
                origin=tip.tolist(),
                direction=(center[:2] / np.linalg.norm(center[:2])).tolist(),
            )
        )
    return dict(
        version=cfg["version"],
        camera=cfg["camera"],
        rot=rot.tolist(),
        pupil=pupil.tolist(),
        width=camera.image_width,
        height=camera.image_height,
        K=camera.camera_matrix.tolist(),
        dist=camera.dist_coeffs.ravel().tolist(),
        beams=beams,
        table=cfg["table_d"],
        ratio=cfg["teeth2"] / cfg["teeth1"],
        pulses=3200,
    )


def meshes(rig):
    # Input is the release's indexed binary mesh, not an STL directory sweep.
    match = re.search(r'atob\("([A-Za-z0-9+/=]+)"', ARCHIVE.read_text("utf8"))
    if not match:
        raise ValueError("No mesh archive")
    geo, items = json.loads(zlib.decompress(base64.b64decode(match[1])))
    keep = []
    for key, stage, spin, m, _, shade in items:
        if stage in (5, 12, 13) or shade or key in {"T08_HomeMark", "T09_Hall", "T10_HallClip"}:
            continue
        keep.append([key, stage, spin, m])
    selected = {k: geo[k] for k in sorted({v[0] for v in keep})}
    for name in ("O01_Camera", "T04_Table", "O04_Laser", "T05_Pulley", "T11_Emm42"):
        if name not in selected:
            raise ValueError("Missing locked geometry")
    poses = {tuple(m[12:15]) for key, _, _, m in keep if key == "O04_Laser"}
    if (
        poses != {tuple(q["center"]) for q in rig["beams"]}
        or next(m[12:15] for key, _, _, m in keep if key == "O01_Camera") != rig["camera"]
    ):
        raise ValueError("Mechanical models and optical coordinates disagree")
    rig.update(meshes=len(selected), instances=len(keep))
    raw = json.dumps([selected, keep], separators=(",", ":")).encode()
    return base64.b64encode(zlib.compress(raw, 9)).decode("ascii")


def build(output, modules, surface=False):
    rig = model()
    if rig["ratio"] != 4.5:
        raise ValueError("Incorrect speed ratio")
    encoded = "" if surface else meshes(rig)
    template = (SOURCE / ("surface.html" if surface else "page.html")).read_text("utf8")
    license = (modules / "three/LICENSE").read_text("utf8")
    code = subprocess.run(
        [
            "node",
            str(SOURCE / "bundle.cjs"),
            str(modules.resolve()),
            "surface" if surface else "rig",
        ],
        capture_output=True,
    )
    if code.returncode:
        raise ValueError(code.stderr.decode("utf8", errors="replace"))
    payload = code.stdout.decode("utf8").replace("</script", "<\\/script")
    html = (
        template.replace("__CAD__", encoded)
        .replace("__RIG__", json.dumps(rig))
        .replace("__LICENSE__", license)
        .replace("__BUNDLE__", payload)
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8", newline="\n") as f:
        f.write(html)
    print(output, output.stat().st_size, rig.get("meshes", 0), rig.get("instances", 0))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--surface", action="store_true")
    cli.add_argument("--modules", type=Path, default=ROOT / "build/lab1/web/node_modules")
    args = cli.parse_args()
    build(args.output, args.modules, args.surface)

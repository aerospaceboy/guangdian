"""Project an extra optical stripe BEFORE extraction, then compare E3/E4 on the same profiles.

This is a controlled image superposition, not a physical model of all materials.
A fixed, displaced patch generates an extra apparent return in the left image.
No truth, masks or identifiers describing the patch are passed to the reconstructor.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

from benchmark_e4 import ROOT, reference, write, digest_array

MODES = ("control", "high", "low", "both_halves")
PATCH = np.array([14.3, -6.8])
RADIUS = 10.3
STEP = 0.5


def overlay(scene, angle, direct, template, plane):
    direction = np.asarray(scene.cfg["A"][:2], float)
    direction /= np.linalg.norm(direction)
    r = np.deg2rad(angle)
    c, s = np.cos(r), np.sin(r)
    axis = np.array([[c, s], [-s, c]]) @ direction
    center = axis @ PATCH
    span = RADIUS**2 - (PATCH @ PATCH - center**2)
    if span <= 0:
        return None
    ends = center + np.array([-1.0, 1.0]) * np.sqrt(span)
    uv = scene.project(np.column_stack([ends[:, None] * direction, np.full(2, plane)]))
    left, right = sorted(uv[:, 0])
    i, j = max(0, int(np.ceil(left))), min(template.shape[1], int(np.floor(right)) + 1)
    if j <= i:
        return None
    image = direct.copy()
    image[:, i:j, 2] = np.maximum(image[:, i:j, 2], template[:, i:j])
    return image


def save_profiles(path, frames):
    arrays = [p.points_mm for p in frames]
    counts = np.array([len(a) for a in arrays], dtype=np.int32)
    xyz = np.vstack(arrays)
    np.savez(path, xyz=xyz, counts=counts)
    return dict(points=len(xyz), digest=digest_array(xyz))


def project(base, out):
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
    from opto3d.scanning.calibrations import Rig, CalibrationStore
    from opto3d.scanning.manifest import reconstruct
    from opto3d.station.scene import Simulator
    from opto3d.utils.image_io import save_lossless_image
    from verify_image_scan import run

    run(base, prepare_only=True)
    source = CalibrationStore(base / "synthetic-only").current
    rig = Rig.load(source)
    sim = Simulator()
    samples = {k: [] for k in MODES}
    changed = {k: 0 for k in MODES}
    templates = {}
    for label, plane, contrast in [("high", 83.0, 0.85), ("low", 49.0, 0.72)]:
        image = sim.triplet(0, "plane", height=plane)[1]
        templates[label] = (
            np.rint(22.0 + contrast * (image[:, :, 2].astype(float) - 22.0)).astype("u1"),
            plane,
        )
    for i in range(720):
        angle = i * STEP
        dark, a, b = sim.triplet(angle, "A_cylinder")
        clean = reconstruct(angle, a, b, dark, rig)
        samples["control"].extend(clean)
        perturbed = {}
        for label, (template, plane) in templates.items():
            if label == "low" and angle >= 180:
                continue
            frame = overlay(sim, angle, a, template, plane)
            if frame is not None:
                if angle == 70 and label == "high":
                    save_lossless_image(frame, out / "example.png")
                perturbed[label] = reconstruct(angle, frame, b, dark, rig)
        for label in MODES[1:]:
            use = "high" if label == "both_halves" else (label if angle < 180 else None)
            if use in perturbed:
                changed[label] += 1
            samples[label].extend(perturbed.get(use, clean))
    details = {}
    for key in MODES:
        details[key] = save_profiles(base / (key + ".npz"), samples[key])
        details[key]["altered_frames"] = changed[key]
    return source, details


def worker(src, base, calibration, out):
    sys.path.insert(0, str(src / "src"))
    from opto3d import ALGORITHM_VERSION
    from opto3d.scanning.analysis import evaluate
    from opto3d.scanning.calibrations import read_axis
    from opto3d.reconstruction.fusion import Profile
    from opto3d.simulation import TRUTHS

    axis = read_axis(calibration / "calib_axis.yaml")
    reports = {}
    for key in MODES:
        with np.load(base / (key + ".npz"), allow_pickle=False) as f:
            xyz = f["xyz"]
            frames = [
                Profile(i // 2 * STEP, ("laser_a", "laser_b")[i % 2], v)
                for i, v in enumerate(np.split(xyz, np.cumsum(f["counts"][:-1])))
            ]
        assert len(frames) == 1440
        save = ALGORITHM_VERSION == "E6" and key == "both_halves"
        r = evaluate(
            frames,
            axis,
            source="offline",
            step=STEP,
            position_count=720,
            synthetic=True,
            folder=out / "image_both_halves" if save else None,
            save_cloud=False,
        )
        v = r.report
        truth = TRUTHS["A_cylinder"]
        reports[key] = dict(
            errors_pct=[
                (v[k] / truth - 1) * 100 for k in ("height_mm3", "slices_mm3", "mesh_mm3")
            ],
            volume_cm3=v["volume_cm3"],
            points=v["points"],
            warnings=v["warnings"],
            height_digest=digest_array(r.grid.values),
            input_digest=digest_array(xyz),
            echoes=v.get("repeatability", {}).get("secondary_echo", {}),
            comparison=v.get("echo_sensitivity"),
        )
        print(ALGORITHM_VERSION, key, reports[key]["errors_pct"], v["warnings"], flush=True)
    write(out / (ALGORITHM_VERSION + ".json"), reports)


def main():
    import json

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--base", type=Path)
    cli.add_argument("--calibration", type=Path)
    cli.add_argument("--source", type=Path)
    args = cli.parse_args()
    out = args.out.resolve()
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if args.source:
        return worker(args.source, args.base, args.calibration, out)
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="e4_two_branches_") as t:
        base = Path(t)
        src, details = project(base, out)
        runs = {}
        for folder in [reference(base), ROOT]:
            env = dict(os.environ)
            env.pop("PYTHONPATH", None)
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    "--out",
                    str(out),
                    "--base",
                    str(base),
                    "--calibration",
                    str(src),
                    "--source",
                    str(folder),
                ],
                cwd=folder,
                env=env,
                check=True,
                timeout=180,
            )
        for version in ("E3", "E4"):
            runs[version] = json.loads((out / (version + ".json")).read_text("utf8"))
            for key in MODES:
                assert runs[version][key]["input_digest"] == details[key]["digest"]
        assert runs["E3"]["control"]["height_digest"] == runs["E4"]["control"]["height_digest"]
        assert not runs["E4"]["control"]["warnings"]
        for key in ("high", "low"):
            result = runs["E4"][key]
            assert result["warnings"] and result["echoes"]["laser_a"]["removed"] > 0
            assert max(map(abs, result["errors_pct"])) < 0.3
            assert all(
                abs(v) < abs(w)
                for v, w in zip(result["errors_pct"], runs["E3"][key]["errors_pct"])
            )
        uncertain = runs["E4"]["both_halves"]
        assert uncertain["echoes"]["laser_a"]["removed"] == 0 and uncertain["warnings"]
        assert uncertain["height_digest"] == runs["E3"]["both_halves"]["height_digest"]
        write(
            out / "image_echo.json",
            dict(
                synthetic=True,
                physical_io=False,
                description="Input is a projected cylinder and a second Gaussian stripe in the image, before Steger and triangulation. Both releases then fuse identical XYZ profiles.",
                apparent_height_mm=[83.0, 49.0],
                relative_intensity=[0.85, 0.72],
                patch_xy_mm=PATCH.tolist(),
                patch_radius_mm=RADIUS,
                step_deg=STEP,
                profiles=details,
                runs=runs,
            ),
        )


if __name__ == "__main__":
    main()

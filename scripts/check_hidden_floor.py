"""Counterexample for the optical simulator. Compare every bright frame, no hardware."""

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from optolab.validate_features import FeatureFrames, specimen


def compare():
    cv2.setNumThreads(1)
    blind = replace(specimen("blind", 0, shadow=True), depth=32.0)
    through = replace(blind, kind="through", depth=blind.height)
    scene = FeatureFrames(blind.seed, blind.phase)
    digest = hashlib.sha256()
    count = 0
    mismatch = 0
    maximum = 0
    for i in range(720):
        for channel in (0, 1):
            a = scene.lit_feature(blind, i * 0.5, channel)
            b = scene.lit_feature(through, i * 0.5, channel)
            digest.update(a)
            count += 1
            if not np.array_equal(a, b):
                mismatch += 1
                maximum = max(maximum, int(cv2.norm(a, b, cv2.NORM_INF)))
    return dict(
        synthetic=True,
        hardware=False,
        scope="Convex rim occlusion model. No sidewall reflections or scattering.",
        blind=asdict(blind),
        through=asdict(through),
        blind_cm3=blind.truth() / 1000,
        through_cm3=through.truth() / 1000,
        difference_cm3=(blind.truth() - through.truth()) / 1000,
        positions=720,
        pairs_compared=count,
        differing_pairs=mismatch,
        max_pixel_difference=maximum,
        blind_bright_frames_sha256=digest.hexdigest(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("请选择新的输出文件")
    data = compare()
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(data["pairs_compared"], data["differing_pairs"], data["difference_cm3"])

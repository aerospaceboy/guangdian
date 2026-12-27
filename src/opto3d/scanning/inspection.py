"""Short, stationary signal check. No geometric calibration or volume is inferred."""

from dataclasses import dataclass
from pathlib import Path
import cv2
import numpy as np

from opto3d.laser import LaserExtractionConfig, extract_dual_centerlines
from opto3d.utils.atomic import write_json
from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import save_lossless_image
from .calibrations import LASERS


def signal_counts(image, ridge):
    n = len(ridge.points_xy)
    if not n:
        return (0, 0)
    x, y = np.rint(ridge.points_xy).astype(int).T
    x = np.clip(x, 0, image.shape[1] - 1)
    y = np.clip(y, 0, image.shape[0] - 1)
    red = image[y, x, 2] if image.ndim == 3 else image[y, x]
    return n, int(np.count_nonzero(red >= 250))


def summarize_signals(rows):
    """Per-channel evidence. Do not let a strong stripe hide a weak partner."""
    stats = {}
    for channel in LASERS:
        observations = [(a, n, s) for k, a, (n, s) in rows if k == channel]
        if not observations:
            continue
        angles, counts, saturated = np.array(observations, dtype=float).T
        if not np.all((counts > 0) & (saturated >= 0) & (saturated <= counts)):
            raise ValueError("扫描光条诊断记录无效")
        ratios = saturated / counts
        stats[channel] = dict(
            frames=len(counts),
            points=int(counts.sum()),
            median_points=float(np.median(counts)),
            minimum_points=int(counts.min()),
            weakest_angle_deg=float(angles[np.argmin(counts)]),
            saturated_fraction=float(saturated.sum() / counts.sum()),
            worst_saturated_fraction=float(ratios.max()),
            worst_saturated_angle_deg=float(angles[np.argmax(ratios)]),
            clipped_frames=int(np.sum(ratios > 0.05)),
            weak_frames=int(np.sum(counts < 40)),
        )
    return stats


def signal_notes(stats):
    notes = []
    for key, label in zip(LASERS, ("左", "右")):
        if key not in stats:
            continue
        q = stats[key]
        if q["frames"] < 1:
            raise ValueError("光条诊断的工位数无效")
        if q["weak_frames"]:
            notes.append(
                f"{label}光条有 {q['weak_frames']} 个工位不足 40 点，检查 {q['weakest_angle_deg']:g}° 附近遮挡"
            )
        if q["saturated_fraction"] > 0.05 or q["clipped_frames"] / q["frames"] >= 0.05:
            notes.append(
                f"{label}光条饱和，检查 {q['worst_saturated_angle_deg']:g}° 附近曝光和反射"
            )
    return notes


@dataclass
class Inspection:
    preview: np.ndarray
    folder: Path
    stats: dict
    notes: list[str]


def inspect_signals(triplet, config_dir, folder):
    cfg = LaserExtractionConfig.from_dict(load_yaml_config(Path(config_dir) / "laser_stage1.yaml"))
    pair = extract_dual_centerlines(triplet.left, triplet.right, triplet.dark, cfg)
    gray = cv2.cvtColor(triplet.dark, cv2.COLOR_BGR2GRAY)
    overlay = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    stats = {}
    notes = []
    for channel, tag, im, signal, color in zip(
        LASERS, ("左", "右"), (triplet.left, triplet.right), pair, ((205, 216, 0), (30, 151, 255))
    ):
        n = len(signal.points_xy)
        high = 0.0
        if n:
            x, y = np.rint(signal.points_xy).astype(int).T
            x = np.clip(x, 0, im.shape[1] - 1)
            y = np.clip(y, 0, im.shape[0] - 1)
            high = signal_counts(im, signal)[1] / n
            marks = np.zeros(im.shape[:2], np.uint8)
            marks[y, x] = 1
            overlay[cv2.dilate(marks, np.ones((3, 3), np.uint8)) != 0] = color
        stats[channel] = dict(
            points=n,
            threshold=float(signal.threshold_used),
            saturated_fraction=high,
            median_intensity=float(np.median(signal.intensities)) if n else 0.0,
        )
        if n < 40:
            notes.append(f"{tag}光条有效点少，检查通道、曝光或遮挡")
        elif high > 0.05:
            notes.append(f"{tag}光条饱和点偏多，可降低曝光后复查")
    save_lossless_image(overlay, folder / "overlay.png")
    write_json(folder / "signal.json", dict(channels=stats, notes=notes))
    return Inspection(overlay, folder, stats, notes)

"""Stage 1 offline debugging script for laser ON/OFF differential and centerline extraction."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.laser.extractor import (
    LaserExtractionConfig,
    extract_laser_centerline,
    render_debug_panel,
    render_overlay,
    save_points_csv,
)
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import load_image, save_lossless_image
from opto3d.utils.logging_setup import setup_logging


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage 1 laser ON/OFF differential & centerline extractor.")
    parser.add_argument("--on", required=True, help="Path to laser-ON lossless image (PNG/BMP).")
    parser.add_argument("--off", default=None, help="Optional path to laser-OFF lossless image (PNG/BMP).")
    parser.add_argument("--config", default="config/laser_stage1.yaml", help="Laser extraction YAML config.")
    parser.add_argument("--method", choices=["steger", "centroid"], default=None, help="Override extraction method.")
    parser.add_argument(
        "--scan-axis",
        choices=["horizontal_scan", "vertical_scan", "all_ridge"],
        default=None,
        help="Override scan axis (all_ridge is rotation-invariant for Steger).",
    )
    parser.add_argument("--prefix", default=None, help="Output file name prefix.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging("stage1_laser_diff")

    cfg_raw = load_yaml_config(args.config)
    cfg = LaserExtractionConfig.from_dict(cfg_raw)
    if args.method:
        cfg.method = args.method
    if args.scan_axis:
        cfg.scan_axis = args.scan_axis

    on_path = Path(args.on)
    img_on = load_image(on_path)
    img_off = load_image(args.off) if args.off else None

    result = extract_laser_centerline(img_on, img_off, cfg)
    logger.info(
        "Extraction done | method=%s | threshold=%.2f | points=%d",
        result.method,
        result.threshold_used,
        len(result.points_xy),
    )

    out_cfg = cfg_raw.get("output", {})
    out_dir = resolve_project_path(out_cfg.get("results_dir", "data/results"))
    prefix = args.prefix or f"{on_path.stem}_{result.method}"

    if out_cfg.get("save_overlay_png", True):
        overlay_path = out_dir / f"{prefix}_overlay.png"
        save_lossless_image(render_overlay(img_on, result), overlay_path)
        logger.info("Saved overlay -> %s", overlay_path)

    if out_cfg.get("save_debug_panel_png", True):
        panel_path = out_dir / f"{prefix}_debug_panel.png"
        save_lossless_image(render_debug_panel(img_on, result), panel_path)
        logger.info("Saved debug panel -> %s", panel_path)

    if out_cfg.get("save_points_csv", True):
        csv_path = out_dir / f"{prefix}_centerline.csv"
        save_points_csv(result.points_xy, result.intensities, csv_path)
        logger.info("Saved points CSV -> %s", csv_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Entry script for Stage 1 real-time Hikrobot camera capture and lossless saving."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.camera.live_viewer import run_live_viewer
from opto3d.camera.mvs_sdk import MvsSdkError, enumerate_cameras
from opto3d.utils.logging_setup import setup_logging


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Opto3D Stage 1 Hikrobot live camera capture.")
    parser.add_argument("--camera-config", default="config/camera_default.yaml", help="Camera YAML config path.")
    parser.add_argument("--laser-config", default="config/laser_stage1.yaml", help="Laser YAML config path.")
    parser.add_argument("--device-index", type=int, default=None, help="Camera index from enumeration.")
    parser.add_argument("--serial", type=str, default=None, help="Specific camera serial number.")
    parser.add_argument("--list-only", action="store_true", help="Only list connected cameras and exit.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging("stage1_camera")

    if args.list_only:
        devices = enumerate_cameras()
        logger.info("Discovered %d Hikrobot camera(s).", len(devices))
        for dev in devices:
            print(f"[{dev.index}] {dev.transport} | {dev.model_name} | SN={dev.serial_number}")
        return 0

    try:
        run_live_viewer(
            camera_config_path=args.camera_config,
            laser_config_path=args.laser_config,
            device_index=args.device_index,
            serial_number=args.serial,
            logger=logger,
        )
        return 0
    except MvsSdkError as exc:
        logger.error("Camera SDK error: %s", exc)
        return 2
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

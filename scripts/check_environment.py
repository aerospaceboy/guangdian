"""Stage 1 offline environment and Hikrobot MVS SDK diagnostic script."""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.camera.mvs_sdk import MvsSdkError, enumerate_cameras, get_sdk_version, resolve_mv_import_dir


def main() -> int:
    print("=" * 68)
    print("Opto3D Stage 1 - Local Environment & Hikrobot MVS SDK Check")
    print("=" * 68)
    print(f"OS            : {platform.platform()}")
    print(f"Python        : {sys.executable} ({sys.version.split()[0]})")
    print(f"Project Root  : {ROOT}")
    print(f"MVCAM_RUNENV  : {os.getenv('MVCAM_COMMON_RUNENV', '<NOT SET>')}")

    print("\n[Python Packages]")
    required = ["numpy", "cv2", "scipy", "yaml", "pytest"]
    optional_later = ["open3d", "PySide6", "serial"]

    missing_required: list[str] = []
    for pkg in required:
        try:
            mod = __import__(pkg)
            print(f"  [OK] {pkg:<10} version={getattr(mod, '__version__', 'installed')}")
        except Exception:
            missing_required.append(pkg)
            print(f"  [MISSING] {pkg:<10} (required for Stage 1)")

    for pkg in optional_later:
        try:
            mod = __import__(pkg)
            print(f"  [OK] {pkg:<10} version={getattr(mod, '__version__', 'installed')} (Stage 2-6)")
        except Exception:
            print(f"  [--] {pkg:<10} not installed yet (needed in Stage 2-6)")

    print("\n[Hikrobot MVS SDK]")
    try:
        mv_dir = resolve_mv_import_dir()
        raw_ver, ver_str = get_sdk_version(mv_dir)
        print(f"  [OK] MvImport dir : {mv_dir}")
        print(f"  [OK] SDK Version  : {ver_str} (0x{raw_ver:08X})")
        devices = enumerate_cameras(mv_dir)
        print(f"  [INFO] Connected cameras found: {len(devices)}")
        for dev in devices:
            print(
                f"         [{dev.index}] {dev.transport} | Model={dev.model_name} | "
                f"SN={dev.serial_number} | Name={dev.user_defined_name}"
            )
        if not devices:
            print("  [NOTE] 0 cameras currently detected (plug in USB3.0 camera and close MVS GUI before capture).")
    except MvsSdkError as exc:
        print(f"  [FAIL] MVS SDK error: {exc}")
        return 2

    if missing_required:
        print(f"\n[RESULT] Stage 1 required packages missing: {missing_required}")
        return 1

    print("\n[RESULT] Stage 1 software & MVS SDK environment check PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Run the E2 regression suite in a process dedicated to offline verification.

No serial/MVS enumeration, live SolidWorks or programmer calls are required.
--evidence writes a JUnit summary and optional synthetic geometry timings.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {
    "test_camera_sdk_probe.py": "MVS / live camera",
    "test_solidworks_parametric.py": "COM / SolidWorks",
}


def guard():
    def deny(*args, **kwargs):
        raise AssertionError("Offline verification attempted physical I/O")

    def audit(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise AssertionError(f"Network access disabled in offline test: {event}")

    sys.addaudithook(audit)
    import serial
    import serial.tools.list_ports as ports
    import opto3d.camera as camera
    from opto3d.camera import hik_camera, mvs_sdk

    ports.comports = deny
    serial.Serial.open = deny
    for module in (camera, hik_camera, mvs_sdk):
        for name in ("enumerate_cameras", "get_sdk_version", "load_mvs_sdk"):
            if hasattr(module, name):
                setattr(module, name, deny)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="Also exercise the legacy E desktop with its virtual devices",
    )
    parser.add_argument(
        "--software-only", action="store_true", help="Omit the large CAD file audit"
    )
    opts = parser.parse_args()
    os.environ.update(
        QT_QPA_PLATFORM="offscreen", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PIP_NO_INDEX="1"
    )
    os.environ.pop("PYTEST_ADDOPTS", None)
    os.environ.pop("OPTO3D_VALIDATION_DIR", None)
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
    extra = ROOT / "build/opto2-libs"
    if extra.is_dir():
        sys.path.append(str(extra))
    args = ["-v", "-ra", "--tb=short", "--durations=12", "-p", "no:cacheprovider"]
    if opts.evidence:
        evidence = opts.evidence.resolve()
        evidence.mkdir(parents=True, exist_ok=True)
        args.append("--junitxml=" + str(evidence / "pytest.xml"))
        os.environ["OPTO3D_VALIDATION_DIR"] = str(evidence / "geometry")
    os.chdir(ROOT)
    excluded = dict(EXCLUDED)
    if (
        opts.software_only
        or not (ROOT / "cad/fixed_optics_v3_5_clean/scripts/release_audit.py").is_file()
    ):
        excluded["test_v35_release.py"] = "CAD artifacts outside software bundle"
    if opts.software_only or not (ROOT / "hardware/RevF_精简版/SHA256SUMS.txt").is_file():
        excluded["test_rev_f_board.py"] = "PCB manufacturing files outside software bundle"
    files = [p for p in sorted(Path("tests").glob("test_*.py")) if p.name not in excluded]
    if not files:
        parser.error("No tests found")
    if opts.legacy:
        files.append(Path("hardware/opto_switch/pc/test_capture.py"))
    print("Intentionally excluded:", excluded, flush=True)
    guard()
    import pytest

    return pytest.main(args + list(map(str, files)))


if __name__ == "__main__":
    raise SystemExit(main())

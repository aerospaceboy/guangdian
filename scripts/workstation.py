"""V3.5 desktop entry point. Launching this program never opens a device."""

from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import os

if not getattr(sys, "frozen", False):
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "src"))
    if (root / "build/opto2-libs/reportlab").is_dir():
        sys.path.append(str(root / "build/opto2-libs"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Disable all equipment access")
    mode.add_argument(
        "--virtual",
        action="store_true",
        help="Exercise the full virtual calibration and acquisition path",
    )
    parser.add_argument("--workspace", type=Path, help="Separate scan and calibration directory")
    parser.add_argument("--cpu", action="store_true", help="Run this process without CUDA")
    mode.add_argument(
        "--acceptance",
        action="store_true",
        help="Run offline UI, reporting and competition acceptance",
    )
    mode.add_argument(
        "--virtual-test", action="store_true", help="Run isolated virtual equipment acceptance"
    )
    mode.add_argument(
        "--contest-test",
        action="store_true",
        help="Calibrate the virtual instrument, then acquire and replay three independent specimens",
    )
    mode.add_argument(
        "--self-test", action="store_true", help="Run the offline application smoke test and exit"
    )
    mode.add_argument(
        "--check-sdk",
        action="store_true",
        help="Read SDK version without opening or enumerating devices",
    )
    options = parser.parse_args(argv)
    if options.cpu:
        os.environ["OPTO3D_COMPUTE"] = "cpu"
    from opto3d.scanning.workbench import default_workspace

    workdir = (options.workspace or default_workspace()).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        handlers=[
            RotatingFileHandler(
                workdir / "workstation.log", maxBytes=2_000_000, backupCount=2, encoding="utf8"
            )
        ],
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if options.check_sdk:
        from opto3d.camera import get_sdk_version
        from opto3d.utils.atomic import write_json

        try:
            _, sdk = get_sdk_version()
            write_json(workdir / "sdk_check.json", dict(ok=True, sdk=sdk))
            return 0
        except Exception as exc:
            write_json(workdir / "sdk_check.json", dict(ok=False, error=str(exc)))
            return 2
    virtual_check = options.virtual_test or options.contest_test
    verify = options.acceptance or virtual_check
    if options.self_test or verify:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt5.QtCore import Qt, QTimer
    from PyQt5.QtWidgets import QApplication
    from opto3d.desktop.window import Window

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    if verify:
        from opto3d.scanning.analysis import next_directory

        workdir = next_directory(
            workdir,
            (
                "三件验收"
                if options.contest_test
                else "虚拟验收" if options.virtual_test else "快速验收"
            ),
        )
        workdir.mkdir(parents=True)
    w = Window(
        workdir,
        offline=options.offline or options.self_test or options.acceptance,
        virtual=options.virtual or virtual_check,
    )
    if options.self_test or verify:
        w.resize(1140, 786)
    w.show()
    if verify:
        from opto3d.desktop.selftest import Exercise

        exercise = Exercise(w, workdir, contest=options.contest_test)
    if options.self_test:
        from opto3d.utils.atomic import write_json
        from opto3d.laser._native import backend, verified_features

        def poll():
            if w.task is not None:
                QTimer.singleShot(100, poll)
                return
            success = bool(w.last and w.last.report["synthetic"] and not w.last.report["warnings"])
            write_json(
                workdir / "self_test.json",
                dict(
                    ok=success,
                    pixel_backend=backend(),
                    verified_pixels=verified_features(),
                    source="synthetic",
                    message=w.msg.text(),
                    report=w.last.report if w.last else None,
                ),
            )
            w.grab().save(str(workdir / "self_test.png"))
            w.close()

        QTimer.singleShot(5, w.run_demo.click)
        QTimer.singleShot(300, poll)
    rc = app.exec()
    if verify:
        return 0 if exercise.ok else 2
    if options.self_test and (not w.last or w.last.report["warnings"]):
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

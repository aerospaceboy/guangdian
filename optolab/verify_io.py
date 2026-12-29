"""Verify full E6 PNG recording, replay, P1 comparison and imported archives offline."""

from pathlib import Path
import argparse
import json
import hashlib
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import cv2
import numpy as np

from .precision import recompute
from .signals import measure_folder
from .validation import Frames, prepare, OBJECTS
from opto3d.scanning.capture import record
from opto3d.scanning.analysis import replay
from opto3d.scanning.devices import Controller, Cancel
from opto3d.scanning.calibrations import CalibrationStore
from opto3d.station.training import VirtualBoard
from opto3d.utils.atomic import write_json


class OfflineCamera:
    serial = "SIMULATOR"
    synthetic = True
    case = "ellipse"

    def __init__(self):
        self.count = 0
        self.scene = Frames(349811, phase=42.125)
        self.scene.dark.fill(22)

    def frame(self):
        position, index = divmod(self.count, 3)
        if not index:
            t = position * 0.5
            self.images = (
                self.scene.dark,
                self.scene.lit(self.case, t, 0),
                self.scene.lit(self.case, t, 1),
            )
        self.count += 1
        return SimpleNamespace(
            frame_num=self.count, image_bgr=self.images[index], exposure_time_us=2000.0, gain_db=0.0
        )


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(out, archived):
    from verify_offline import guard

    guard()
    cv2.setNumThreads(1)
    out.mkdir(parents=True, exist_ok=False)
    report = dict(synthetic=True, devices=False, archives=[])
    with TemporaryDirectory(prefix="optolab_png_") as tmp:
        home = Path(tmp)
        prepare(home, prepare_only=True)
        store = CalibrationStore(home / "synthetic-only")
        board = VirtualBoard(diagnostics=True)
        device = Controller(board, Cancel())
        device.identify()
        assert device.check_revision() == "E6"
        cam = OfflineCamera()
        rec = record(cam, device, home / "扫描", step=0.5, fmt="png", calibration=store)
        assert cam.count == 2160 and board.position == 1440
        original = digest(rec.path)
        print("Recorded image files", cam.count, flush=True)
        old = replay(rec.path, rec.path.parent / "calibration", save_cloud=False)
        print("Replayed E6", old.report["volume_cm3"], flush=True)
        result = recompute(rec.path)
        for k in (
            "points",
            "height_mm3",
            "mesh_mm3",
            "slices_mm3",
            "missing_fraction",
            "warnings",
            "signal_quality",
        ):
            assert old.report[k] == result.base.report[k], k
        assert np.array_equal(old.grid.values, result.base.grid.values, equal_nan=True)
        assert original == digest(rec.path)
        truth = OBJECTS["ellipse"][0] / 1000
        print("Compared P1 and P2", result.boundary.previous_cm3, result.candidate_cm3, flush=True)
        rows, advice = measure_folder(rec.path)
        assert len(rows) == 720 and advice.index is None
        report.update(
            png_frames=cam.count,
            baseline_matches=True,
            manifest_unchanged=True,
            comparison=result.record(),
            truth_cm3=truth,
            angle_count=len(rows),
            baseline_error_pct=100 * (old.report["volume_cm3"] / truth - 1),
            candidate_error_pct=100 * (result.candidate_cm3 / truth - 1),
        )
        # Deliberately change a disposable, synthetic frame after recording.
        path = rec.path.parent / "0000_a.png"
        path.write_bytes((path.parent / "0000_b.png").read_bytes())
        try:
            recompute(rec.path)
        except ValueError as exc:
            assert "校验" in str(exc)
            report["altered_frame_refused"] = True
        else:
            raise AssertionError("Replaced light image accepted")
    if archived:
        for path in sorted(archived.glob("*/scan.csv")):
            original = json.loads((path.parent / "reference.json").read_text("utf8"))
            assert original["synthetic"]
            trial = recompute(path)
            assert not trial.images and not trial.shifts and trial.base.report["synthetic"]
            assert all(trial.base.report[k] == v for k, v in original["expected"].items())
            report["archives"].append(
                dict(
                    case=original["case"],
                    base_cm3=trial.base.report["volume_cm3"],
                    candidate_cm3=trial.candidate_cm3,
                    reason=trial.reason,
                    unchanged=True,
                )
            )
        assert len(report["archives"]) == 3
    write_json(out / "io.json", report)
    print("Verified", report["baseline_error_pct"], report["candidate_error_pct"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--samples", type=Path)
    opts = cli.parse_args()
    if not __debug__:
        cli.error("Enable assertions")
    check(opts.out, opts.samples)

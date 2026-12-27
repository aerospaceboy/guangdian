"""Isolated full-turn test with the board's actual C sequence and a simulated camera.

No serial imports or real devices. A full 0.5-degree BMP run uses 10.1 GB
temporarily. Use --export-sample with CSV to retain an isolated replay set.
"""

import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from verify_image_scan import Simulator, run as calibration_run
from opto3d.scanning.devices import Controller, Cancel
from opto3d.scanning.capture import record, storage_bytes
from opto3d.scanning.calibrations import CalibrationStore
from opto3d.scanning.analysis import evaluate, replay
from opto3d.simulation import ALL_TARGETS, TRUTHS
from opto3d.utils.atomic import write_json


class VirtualCamera:
    synthetic = True
    serial = "SIMULATOR"

    def __init__(self, step, case, sign, return_radius=None, stress="none"):
        self.step, self.case, self.sign = step, case, sign
        self.scene = Simulator(return_radius)
        self.count = 0
        self.stress = stress
        self.random = np.random.default_rng(316125)

    def inject(self, angle):
        dark, left, right = self.images
        if self.stress == "glare" and 35 <= abs(angle) < 75:
            # Clip one channel only for a small arc. The other remains nominal.
            left[:, :, 2] = cv2.convertScaleAbs(left[:, :, 2], alpha=1.9, beta=-20)
        if self.stress == "offset":
            # The shifted stripe remains sharp and correctly exposed. A
            # conventional signal check alone would accept these frames.
            right[1:] = right[:-1].copy()
            right[0] = dark[0]
        if self.stress == "dark_patch":
            # Eccentric nonreflecting patch on a real solid top. The expected
            # response is unknown height, not zero or a fitted circular hole.
            if self.case != "A_cylinder":
                raise ValueError("dark_patch needs A_cylinder")
            a = np.linspace(0, 2 * np.pi, 80)
            t = np.deg2rad(angle)
            x, y = 14 + 8 * np.cos(a), -5 + 8 * np.sin(a)
            uv = self.scene.project(
                np.c_[
                    x * np.cos(t) - y * np.sin(t),
                    y * np.cos(t) + x * np.sin(t),
                    np.full_like(x, 65),
                ]
            )
            for frame in (left, right):
                cv2.fillConvexPoly(frame, np.rint(uv).astype("int32"), (22, 22, 22))
        if self.stress == "noise":
            for frame in (dark.copy(), left, right):
                # Monochrome bounded read noise, varying independently per exposure.
                delta = self.random.integers(-5, 6, size=frame.shape[:2], dtype=np.int16)
                for i in range(3):
                    frame[:, :, i] = cv2.add(frame[:, :, i], delta, dtype=cv2.CV_8U)
                if frame is not left and frame is not right:
                    self.images = (frame, left, right)

    def frame(self):
        i, member = divmod(self.count, 3)
        if not member:
            self.images = self.scene.triplet(i * self.step * self.sign, self.case)
            self.inject(i * self.step * self.sign)
        self.count += 1
        return SimpleNamespace(
            frame_num=self.count,
            image_bgr=self.images[member],
            exposure_time_us=2000.0,
            gain_db=0.0,
        )


class Stdio:
    def __init__(self, p):
        self.p = p
        self.log = []

    def write(self, msg):
        self.log.append(msg.strip().decode())
        n = self.p.stdin.write(msg)
        self.p.stdin.flush()
        return n

    def read(self, n):
        data = self.p.stdout.read(n)
        if not data:
            raise IOError("virtual controller stopped")
        return data

    def total(self):
        self.write(b"PULSES\n")
        return int(self.p.stdout.readline())


def test_session(folder, step, case, sign, fmt, return_radius=None, stress="none"):
    source = ROOT / "firmware/bluepill"
    for k in ["sequence.h", "controller.h", "mock_io.h", "test_protocol.c"]:
        shutil.copyfile(source / k, folder / k)
    subprocess.run(
        ["gcc", "-std=c11", "-Wall", "-Werror", "test_protocol.c", "-o", "host.exe"],
        cwd=folder,
        check=True,
    )
    calibration = calibration_run(
        folder, step, case, sign, prepare_only=True, return_radius=return_radius
    )
    store = CalibrationStore(folder / "synthetic-only")
    camera = VirtualCamera(step, case, sign, return_radius, stress)
    start = perf_counter()
    with subprocess.Popen(
        [str(folder / "host.exe")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=folder
    ) as process:
        try:
            port = Stdio(process)
            ctl = Controller(port, Cancel())
            assert ctl.identify() == "E1"
            assert ctl.verify_link()["firmware"] == "E2"
            assert ctl.check_laser_status() == "E6"
            ctl.probe_drive()
            assert port.total() == 0
            rec = record(camera, ctl, folder / "扫描", step=step, fmt=fmt, calibration=store)
            pulses = port.total()
            assert pulses == 14400
            assert port.log[:3] == ["ID?", "STAT?", "BOARD?"] and all(
                cmd.startswith("ECHO ") for cmd in port.log[3:8]
            )
            assert port.log[8:] == [
                "LSTAT?",
                "DIAG?",
                "MOTOR?",
                "PULSES",
                f"START {int(4*step)}",
            ] + [
                "A",
                "OFF",
                "B",
                "OFF",
                "STEP",
            ] * int(
                360 / step
            ) + [
                "DIAG?",
                "PULSES",
            ]
            assert rec.info["controller_record"] == ctl.last_job.raw
            assert ctl.last_job.pulses == pulses and ctl.last_job.steps == int(360 / step)
            assert len(rec.profiles) == 2 * int(360 / step), rec.info
        finally:
            process.stdin.close()
            process.wait(timeout=5)
    live = evaluate(
        rec.profiles,
        rec.rig.axis,
        source=rec.path.name,
        step=step,
        synthetic=True,
        position_count=rec.info["positions"],
        extra=rec.info,
        folder=folder / "first",
    )
    combined = perf_counter() - start
    replayed = replay(rec.path, rec.path.parent / "calibration", folder=folder / "second")
    fields = ["height_mm3", "slices_mm3", "mesh_mm3", "points", "missing_fraction"]
    for field in fields:
        assert live.report[field] == replayed.report[field], field
    for field in (
        "signal_quality",
        "warnings",
        "channel_agreement",
        "repeatability",
        "depressions",
    ):
        assert live.report[field] == replayed.report[field], field
    assert live.report.get("echo_sensitivity") == replayed.report.get("echo_sensitivity")
    for item in (live, replayed):
        assert (item.folder / item.report["section_file"]).is_file()
        assert item.report["acquisition"]["controller"] == "E6"
        assert len(item.report["acquisition"]["manifest_sha256"]) == 64
    assert all(v["frames"] == int(360 / step) for v in live.report["signal_quality"].values())
    assert len(live.report["signal_quality"]) == 2
    if stress == "glare":
        assert any("左光条饱和" in msg for msg in live.report["warnings"])
        assert live.report["signal_quality"]["laser_b"]["clipped_frames"] == 0
    if stress == "offset":
        assert any("中位高差" in w for w in live.report["warnings"])
        assert not live.report["correction"]["applied"]
        assert not any(v["clipped_frames"] for v in live.report["signal_quality"].values())
    if stress == "dark_patch":
        assert live.report["missing_fraction"] > 0.004
        assert any("缺测" in msg for msg in live.report["warnings"])
        assert abs(live.report["height_mm3"] - TRUTHS[case]) < live.report["missing_bound_mm3"]
    if (
        case in TRUTHS
        and stress in ("none", "noise")
        and step <= 0.5
        and (return_radius is None or return_radius >= 95)
    ):
        assert not live.report["warnings"], live.report["warnings"]
        assert (
            max(abs(100 * (live.report[k] / TRUTHS[case] - 1)) for k in fields[:3])
            < dict(A=0.3, B=0.5, C=0.8)[case[0]]
        )
    assert live.report["synthetic"] and replayed.report["synthetic"]
    for name in ["cloud.ply", "height.png"]:
        assert (live.folder / name).read_bytes() == (replayed.folder / name).read_bytes()
    originals = [p for p in rec.path.parent.glob("*." + fmt) if p != rec.path]
    assert camera.count == 3 * int(360 / step)
    assert len(originals) == (1 if fmt == "npz" else (2 if fmt == "csv" else 3) * int(360 / step))
    return dict(
        simulation=True,
        physical_devices=False,
        case=case,
        step=step,
        source="Production controller.h and sequence.h with mock I/O and projected synthetic BGR frames",
        stress=stress,
        sign=sign,
        frames=camera.count,
        total_pulses=pulses,
        raw_bytes=sum(p.stat().st_size for p in originals),
        virtual_acquisition_and_processing_s=combined,
        calibration=calibration,
        live=live.report,
        replay_s=replayed.report["elapsed_s"],
        truth_mm3=ALL_TARGETS[case],
        errors_pct=[100 * (live.report[k] / ALL_TARGETS[case] - 1) for k in fields[:3]],
        replay_identical=True,
    )


def export_sample(source, destination, report):
    """Keep synthetic replay data separate from the camera and active calibration."""
    destination.mkdir(parents=True, exist_ok=False)
    scan = source / "扫描"
    meta = json.loads((scan / "session.json").read_text("utf8"))
    if not meta.get("synthetic") or meta["format"] != "csv":
        raise ValueError("Only simulated profile data can be exported here")
    profiles = destination / "profiles"
    profiles.mkdir()
    calibration = destination / "calibration"
    calibration.mkdir()
    (calibration / "calib_axis.yaml").write_text(
        "# SYNTHETIC ONLY. 仅用于离线样例，禁止用作实机标定。\n"
        + (scan / "calibration/calib_axis.yaml").read_text("utf8"),
        "utf8",
    )
    with (scan / "scan.csv").open(encoding="utf-8-sig", newline="") as src, (
        destination / "scan.csv"
    ).open("x", encoding="utf-8-sig", newline="") as dst:
        rows = csv.DictReader(src)
        writer = csv.DictWriter(dst, fieldnames=rows.fieldnames)
        writer.writeheader()
        for row in rows:
            name = row["csv"]
            shutil.copyfile(scan / name, profiles / name)
            row["csv"] = "profiles/" + name
            writer.writerow(row)
    # The exported metric sample contains only the axis and no camera intrinsics
    # or laser planes. Replace the full snapshot digest by the axis-only digest.
    import hashlib

    meta.pop("calibration_id", None)
    if "manifest_sha256" in meta:
        meta["manifest_sha256"] = hashlib.sha256(
            (destination / "scan.csv").read_bytes()
        ).hexdigest()
    meta.update(
        case=report["case"],
        data_origin="synthetic image projection",
        axis_sha256=hashlib.sha256((calibration / "calib_axis.yaml").read_bytes()).hexdigest(),
    )
    write_json(destination / "session.json", meta)
    shutil.copyfile(source / "first/height.png", destination / "参考高度图.png")
    write_json(destination / "reference.json", report)
    sample = replay(destination / "scan.csv", calibration)
    for k in ("height_mm3", "mesh_mm3", "slices_mm3", "points"):
        assert sample.report[k] == report["live"][k]
    assert sample.report["synthetic"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--step", type=float, choices=(0.25, 0.5, 1), default=0.5)
    p.add_argument("--case", choices=list(ALL_TARGETS), default="B_pockets")
    p.add_argument("--format", choices=["bmp", "png", "csv", "npz"], default="npz")
    p.add_argument("--reverse", action="store_true")
    p.add_argument(
        "--stress", choices=("none", "glare", "dark_patch", "noise", "offset"), default="none"
    )
    p.add_argument("--return-radius", type=float, default=None)
    p.add_argument("--export-sample", type=Path, help="Create a new synthetic profile directory")
    args = p.parse_args()
    if args.export_sample and (args.format != "csv" or args.export_sample.exists()):
        p.error("--export-sample needs --format csv and a new destination")
    root = ROOT / "data/results"
    root.mkdir(exist_ok=True, parents=True)
    if shutil.disk_usage(root).free < storage_bytes(args.step, fmt=args.format) + 1_000_000_000:
        raise OSError("disk space")
    with tempfile.TemporaryDirectory(prefix="station_loop_", dir=root) as tmp:
        result = test_session(
            Path(tmp),
            args.step,
            args.case,
            -1 if args.reverse else 1,
            args.format,
            args.return_radius,
            args.stress,
        )
        if args.export_sample:
            export_sample(Path(tmp), args.export_sample, result)
    write_json(args.output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

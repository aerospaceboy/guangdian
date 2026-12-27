"""E-board collection. No file compression, rendering or disk waits while lit."""

from __future__ import annotations

import csv
import hashlib
from io import StringIO
import shutil
import uuid
from contextlib import nullcontext
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from datetime import datetime
import numpy as np

from opto3d import ALGORITHM_VERSION
from opto3d.utils.atomic import write_json
from opto3d.utils.image_io import save_lossless_image
from opto3d.station.cloud import LiveCloud
from opto3d.station.correction import fingerprint
from .devices import Controller, Triplet, Stopped
from . import bundle
from .inspection import summarize_signals
from .manifest import reconstruct
from .calibrations import CalibrationStore, LASERS, Rig


def storage_bytes(step, width=1440, height=1080, *, fmt="bmp"):
    """Allow room for the incompressible case, results and file-system overhead."""
    if step not in (0.25, 0.5, 1):
        raise ValueError("无效步距")
    per_position = 1_000_000 if fmt in ("csv", "npz") else 3 * (width * height * 3 + 128_000)
    return int(360 / step) * per_position + 240_000_000


def _noop(*args):
    pass


@dataclass
class Recording:
    path: Path
    info: dict
    profiles: list
    rig: Rig | None


def _save(folder, name, im):
    digest = hashlib.sha256()
    save_lossless_image(im, folder / name, digest=digest)
    return digest.hexdigest()


def _save_profile(path, profile):
    """Round-trip binary64 coordinates through the existing profile CSV format."""
    with StringIO(newline="") as stream:
        np.savetxt(
            stream,
            profile.points_mm,
            delimiter=",",
            fmt="%.17g",
            header="x_mm,y_mm,z_mm",
            comments="",
        )
        raw = stream.getvalue().encode("ascii")
    with path.open("xb") as f:
        if f.write(raw) != len(raw):
            raise OSError(f"截面写入不完整 · {path.name}")
    return hashlib.sha256(raw).hexdigest()


def _write_three(pool, folder, names, triplet, check):
    futures = [
        pool.submit(_save, folder, name, image)
        for name, image in zip(names, (triplet.dark, triplet.left, triplet.right))
    ]
    checksums = []
    for f in futures:
        check()
        checksums.append(f.result())
    check()
    return checksums


def photograph(camera, controller, folder):
    """Save one stationary triplet for a plane pose or empty table, never STEP."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    frames = controller.stationary(camera)
    check = controller.cancel.check
    names = ("off.bmp", "a.bmp", "b.bmp")
    with ThreadPoolExecutor(3) as pool:
        checksums = _write_three(pool, folder, names, frames, check)
    write_json(
        folder / "triplet.json",
        dict(
            status="complete",
            acquisition_algorithm=ALGORITHM_VERSION,
            images_sha256=dict(zip(names, checksums)),
            serial=camera.serial,
            synthetic=bool(getattr(camera, "synthetic", False)),
            frame_numbers=frames.frame_numbers,
            exposure_us=frames.exposure_us,
            gain_db=frames.gain_db,
        ),
    )
    return frames


def record(
    camera,
    controller: Controller,
    folder,
    *,
    step=0.5,
    fmt="bmp",
    calibration: CalibrationStore | None = None,
    axis_run=False,
    progress=_noop,
    preview=_noop,
    chord_probe=None,
    on_cloud=None,
):
    """Capture an entire turn. Success requires completed writes and a final DONE.

    The CPU reconstructs at most two pending angles. Each triplet is written
    before commanding its move. Failed analysis preserves the complete raw scan.
    """
    compact = fmt in ("csv", "npz")
    packed = fmt == "npz"
    if compact and (not calibration or axis_run):
        raise ValueError("仅保存截面需要完整标定，不能用于原图采集或转轴标定")
    if fmt not in ("bmp", "png", "csv", "npz"):
        raise ValueError("不支持的保存格式")
    start = perf_counter()
    check = controller.cancel.check
    check()
    folder = Path(folder)
    required = storage_bytes(step, fmt=fmt)
    if calibration:
        calibration.check_serial(camera.serial)
    folder.parent.mkdir(exist_ok=True, parents=True)
    if shutil.disk_usage(folder.parent).free < required:
        raise OSError(f"请预留至少 {required/1e9:.1f} GB 可用空间")
    folder.mkdir(exist_ok=False)
    total = int(360 / step)
    info = dict(
        run_id=uuid.uuid4().hex,
        acquisition_algorithm=ALGORITHM_VERSION,
        started_at=datetime.now().isoformat(timespec="seconds"),
        status="incomplete",
        serial=camera.serial,
        controller=controller.revision,
        motor_mv=controller.mv,
        step_deg=step,
        positions=total,
        completed=0,
        format=fmt,
        mode="axis" if axis_run else ("measure" if calibration else "raw"),
        angle_source="relative_commands",
        synthetic=bool(getattr(camera, "synthetic", False)),
    )
    if info["synthetic"] and hasattr(camera, "case"):
        info["case"] = str(camera.case)
    metadata = folder / "session.json"
    write_json(metadata, info)
    partial = folder / "incomplete.csv"
    final = folder / "scan.csv"
    rig = (
        calibration.snapshot(folder / "calibration", need_axis=not axis_run)
        if calibration
        else None
    )
    points = []
    live = None
    if rig and not axis_run:
        info["calibration_id"] = fingerprint(folder / "calibration")
        if on_cloud:
            live = LiveCloud(rig.axis, total, on_cloud)
    jobs = deque()
    extraction_error = None

    def accumulate(pair):
        points.extend(pair)
        if live:
            for p in pair:
                live.push(p)

    def collect():
        nonlocal extraction_error
        check()
        f = jobs.popleft()
        try:
            pair = f.result()
            if extraction_error is None:
                accumulate(pair)
        except (ValueError, RuntimeError) as error:
            extraction_error = str(error)
            points.clear()

    time_grab = time_save = time_move = 0.0
    try:
        with (
            partial.open("x", encoding="utf-8-sig", newline="") as fh,
            (
                zipfile.ZipFile(folder / bundle.INCOMPLETE, mode="x") if packed else nullcontext()
            ) as pack,
            ThreadPoolExecutor(3, thread_name_prefix="save") as writer_pool,
            ThreadPoolExecutor(1, thread_name_prefix="reconstruct") as analyzer,
        ):
            writer = csv.writer(fh)
            paths = ["npz_key"] if packed else ["csv"] if compact else ["on", "off"]
            digest_fields = (
                [] if packed else ["file_sha256"] if compact else ["file_sha256", "off_sha256"]
            )
            writer.writerow(
                [
                    "angle_deg",
                    "laser_id",
                    *paths,
                    "on_frame",
                    "off_frame",
                    "exposure_us",
                    "gain_db",
                    "elapsed_ms",
                    *digest_fields,
                ]
            )
            with controller.turn(step):
                for i in range(total):
                    check()
                    clock = perf_counter()
                    frames = controller.triplet(camera)
                    after = perf_counter()
                    time_grab += after - clock
                    if i == 0:
                        info.update(exposure_us=frames.exposure_us, gain_db=frames.gain_db)
                    elif (
                        frames.exposure_us != info["exposure_us"]
                        or frames.gain_db != info["gain_db"]
                    ):
                        raise RuntimeError("曝光或增益中途变化")
                    if jobs and (len(jobs) >= 2 or jobs[0].done()):
                        collect()
                    angle = i * step
                    signatures = [[], []]
                    if compact:
                        pair = reconstruct(angle, frames.left, frames.right, frames.dark, rig)
                        accumulate(pair)
                        if packed:
                            check()
                            names = bundle.add_pair(pack, i, pair)
                        else:
                            names = [f"{i:04d}_a.csv", f"{i:04d}_b.csv"]
                            for j, (name, profile) in enumerate(zip(names, pair)):
                                check()
                                signatures[j] = [_save_profile(folder / name, profile)]
                    elif rig and extraction_error is None:
                        jobs.append(
                            analyzer.submit(
                                reconstruct,
                                angle,
                                frames.left,
                                frames.right,
                                frames.dark,
                                rig,
                                chord_probe=chord_probe,
                            )
                        )
                    if not compact:
                        background = f"{i:04d}_off.{fmt}"
                        names = [f"{i:04d}_a.{fmt}", f"{i:04d}_b.{fmt}"]
                        dark_hash, left_hash, right_hash = _write_three(
                            writer_pool, folder, [background, *names], frames, check
                        )
                        signatures = [[left_hash, dark_hash], [right_hash, dark_hash]]
                    n0, na, nb = frames.frame_numbers
                    for laser, name, n, hashes in zip(LASERS, names, (na, nb), signatures):
                        files = [name] if compact else [name, background]
                        writer.writerow(
                            [
                                f"{angle:.2f}",
                                laser,
                                *files,
                                n,
                                n0,
                                frames.exposure_us,
                                frames.gain_db,
                                round((after - start) * 1000, 2),
                                *hashes,
                            ]
                        )
                    fh.flush()
                    moved = perf_counter()
                    time_save += moved - after
                    check()
                    controller.advance(i == total - 1)
                    time_move += perf_counter() - moved
                    info["completed"] = i + 1
                    progress("capture", i + 1, total)
                    preview(frames.left)
            if info["controller"] == "E6":
                info["controller_record"] = controller.last_job.raw
            while jobs:
                collect()
            if live:
                live.flush()
        check()
        info["manifest_sha256"] = bundle.sha256_file(partial)
        if packed:
            info["profiles_sha256"] = bundle.sha256_file(folder / bundle.INCOMPLETE)
            check()
            (folder / bundle.INCOMPLETE).replace(folder / bundle.ARCHIVE)
        if not axis_run and points:
            info["signal_quality"] = summarize_signals(
                [
                    (p.laser_id, p.angle_deg, p.signal_counts)
                    for p in points
                    if p.signal_counts is not None
                ]
            )
        info.update(
            status="complete",
            elapsed_s=round(perf_counter() - start, 4),
            frame_time_s=round(time_grab, 4),
            write_and_queue_s=round(time_save, 4),
            motion_time_s=round(time_move, 4),
            analysis_error=extraction_error,
        )
        write_json(metadata, info)
        partial.replace(final)
        return Recording(final, info, points, rig)
    except BaseException as e:
        info.update(
            status="stopped" if isinstance(e, Stopped) else "failed",
            error=str(e),
            elapsed_s=round(perf_counter() - start, 4),
        )
        try:
            write_json(metadata, info)
        except OSError:
            pass
        raise

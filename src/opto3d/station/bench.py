"""Explicit non-scanning commands for E2. The offline adapter has no port enumeration."""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import numpy as np

from opto3d.calibration.camera_calib import load_camera_calibration
from opto3d.scanning.analysis import next_directory
from opto3d.scanning.calibrations import validate_camera
from opto3d.scanning.devices import controller_link
from opto3d.utils.image_io import save_lossless_image
from .rotation import AngleCamera, annotate, check_rotation
from .training import MarkerCamera, VirtualBoard, virtual_link


@dataclass
class BenchResult:
    text: str
    values: dict
    image: np.ndarray | None = None
    folder: Path | None = None


class Bench:
    operations = frozenset(
        ("board", "jog", "angle_target", "rotation", "motor_status", "diagnostics")
    )

    def __init__(self, offline):
        self.virtual = VirtualBoard(diagnostics=True) if offline else None

    def run(self, op, opts, station, cancel, progress, preview):
        if op not in self.operations:
            raise ValueError("未知联调请求")
        simulated = station.offline or station.virtual
        if simulated != (self.virtual is not None):
            raise RuntimeError("设备模式变化，请重新启动工作站")
        prefix = "模拟 · " if simulated else ""
        cancel.check()
        if op in ("jog", "rotation") and not simulated and not opts.get("protected"):
            raise RuntimeError("请先核实机械空间、独立急停和防护")
        if op in ("rotation", "angle_target"):
            cam = MarkerCamera(self.virtual) if simulated else station.camera
            if cam is None:
                raise RuntimeError("请先手动打开相机")
            calib = (
                cam.camera
                if simulated
                else load_camera_calibration(station.store.current / "calib_camera.yaml")
            )
            validate_camera(calib)
            if not simulated:
                station.store.check_serial(cam.serial)
            if op == "angle_target":
                img = cam.frame().image_bgr
                pose = AngleCamera(calib).detect(img)
                overlay = annotate(img, pose)
                return BenchResult(
                    prefix
                    + f"识别 {pose.counts} 个标记，重投影误差 {pose.error_px:.3f} px。未转动。",
                    dict(markers=pose.counts, error_px=pose.error_px, synthetic=simulated),
                    overlay,
                )
        with (
            virtual_link(self.virtual, cancel)
            if simulated
            else controller_link(opts["port"], cancel)
        ) as ctl:
            # This command never asks the MCU to sample the battery or contact the driver.
            link = ctl.verify_link(5 if op == "board" else 1)
            link["synthetic"] = simulated
            if op == "board":
                tag = "模拟通信" if simulated else "裸板 USB 通信"
                return BenchResult(
                    f"{tag}验证通过 · E2 协议 · 5/5 次应答一致 · 中位 {link['median_ms']:.2f} ms",
                    link,
                )
            if op == "diagnostics":
                record = ctl.diagnostics()
                if record is None:
                    return BenchResult(
                        prefix + "当前固件没有 E6 停机记录。裸板通信仍可单独检查。", link
                    )
                link.update(firmware="E6", controller_record=record.raw)
                return BenchResult(prefix + record.describe(), link)
            ctl.identify()
            link["firmware"] = ctl.check_laser_status()
            link["millivolts"] = ctl.mv
            state = ctl.probe_drive()
            if op == "motor_status":
                return BenchResult(
                    prefix
                    + f"固件 {ctl.revision} · 电机端约 {ctl.mv/1000:.2f} V · {state} · 仅查询，未转动",
                    link,
                )
            if op == "jog":
                deg = opts["jog_deg"]
                ctl.jog(deg)
                link.update(degrees=deg, pulses=round(deg * 40))
                return BenchResult(
                    prefix
                    + f"驱动已到位 · 指令 {deg:+g}° / {abs(link['pulses'])} 脉冲。台面实际角度需用标靶复核。",
                    link,
                )
            folder = next_directory(
                station.output / ("演示" if simulated else "回转检查"), "转台"
            )
            last = []

            def display(frame):
                last[:] = [frame]
                preview(frame)

            metrics = check_rotation(
                cam,
                ctl,
                calib,
                folder,
                step=opts["rotation_step"],
                cycles=opts.get("cycles", 2),
                progress=progress,
                preview=display,
                simulation=simulated,
            )
        title = "往返" if metrics["test"] == "short_return" else "单圈"
        text = (
            f"{prefix}{title}闭合最大 {metrics['peak_closure_deg']:.3f}° · 同向极差 {metrics['repeatability_range_deg']:.3f}°"
            f" · 换向差 {metrics['directional_difference_deg']:.3f}°"
        )
        if metrics["warnings"]:
            text += " · 需复核"
        from .reporting import rotation_report

        rotation_report(metrics, folder)
        return BenchResult(text, metrics, image=last[0], folder=folder)

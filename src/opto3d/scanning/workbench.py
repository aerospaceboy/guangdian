"""One operator workspace. Separate calibration, raw sessions and computed results."""

from __future__ import annotations

from pathlib import Path
import json
import sys
import shutil
import hashlib
import logging
import numpy as np

from opto3d import ALGORITHM_VERSION
from opto3d.calibration.axis_calib import calibrate_axis
from opto3d.utils.atomic import write_json
from opto3d.utils.config_loader import project_root
from .alignment import (
    empty_platform,
    fit_cylinder,
    fit_planes,
    triplet_paths,
    CylinderProbe,
    check_pose,
    RejectedPose,
)
from .analysis import evaluate, next_directory, replay, simulate
from .calibrations import CalibrationStore, Rig, check_origin, optical_fingerprint
from .capture import photograph, record
from .devices import open_controller, Cancel, ScanCamera
from .inspection import inspect_signals
from opto3d.station.bench import Bench
from opto3d.station.competition import Contest, EXAMPLES
from opto3d.station.correction import (
    ScaleStore,
    read_table,
    fit_scale,
    demonstration,
    template,
    fingerprint,
    export_validation,
)
from opto3d.station.reporting import plate
from opto3d.station.training import TrainingCamera, training_connection


def default_workspace():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "测量数据"
    return project_root() / "data/results/workstation"


class Workbench:
    """Run requests serially on one worker. No device is touched by construction."""

    def __init__(self, workspace, *, offline=False, virtual=False):
        if offline and virtual:
            raise ValueError("请选择一种离线模式")
        self.virtual = bool(virtual)
        self.root = Path(workspace).resolve()
        if self.virtual:
            self.root = self.root / "虚拟整机"
        self.output = self.root
        self.preferences = self.root / "preferences.json"
        if self.preferences.exists():
            try:
                folder = Path(json.loads(self.preferences.read_text("utf8"))["output"])
                if folder.is_absolute() and folder.is_dir():
                    self.output = folder
            except (OSError, TypeError, KeyError, ValueError):
                pass
        if self.virtual:
            base = self.root / "虚拟基础"
            base.mkdir(parents=True, exist_ok=True)
            for filename in ("calib_camera.yaml", "calib_stage2.yaml", "laser_stage1.yaml"):
                if not (base / filename).exists():
                    shutil.copyfile(project_root() / "config" / filename, base / filename)
            self.store = CalibrationStore(self.root / "标定版本", base)
        else:
            self.store = CalibrationStore(self.root / "标定版本")
        self.offline = offline
        self.bench = Bench(offline or self.virtual)
        self.scales = ScaleStore(self.root)
        self.cloud_callback = None
        self.pending_model = None
        self.round_error = ""
        try:
            self.contest = Contest(self.root, self.offline or self.virtual)
            if self.contest.running and not offline:
                frozen = self.contest.data["settings"]
                if (
                    frozen["step"] not in (0.25, 0.5)
                    or frozen["format"] not in ("csv", "npz", "bmp", "png")
                    or not 50 <= frozen["exposure"] <= 30000
                ):
                    raise ValueError("上次比赛设置不完整")
        except (ValueError, OSError, TypeError, KeyError) as exc:
            self.contest = None
            self.round_error = str(exc)
        self.camera = None
        self.state = self.root / "calibration_session.json"
        self.poses = None
        self.empty = None
        if self.state.exists():
            try:
                meta = json.loads(self.state.read_text("utf8"))
                for key in ("poses", "empty"):
                    name = meta.get(key)
                    if (
                        name
                        and Path(name).name == name
                        and name not in (".", "..")
                        and (self.root / "标定采集" / name).is_dir()
                    ):
                        setattr(self, key, self.root / "标定采集" / name)
            except (OSError, ValueError, TypeError, AttributeError):
                # An interrupted local session must not invalidate calibrated versions.
                self.poses = self.empty = None

    def _remember(self):
        write_json(
            self.state,
            {
                key: p.name if p else None
                for key, p in (("poses", self.poses), ("empty", self.empty))
            },
        )

    def _new(self, category, tag):
        return next_directory(self.output / category, tag)

    def set_output(self, path):
        """Redirect large datasets without relocating or losing the active calibration."""
        if self.contest and self.contest.running:
            raise ValueError("本轮计时尚未结束，不能更换保存位置")
        path = Path(path).resolve()
        if not path.is_dir():
            raise ValueError("保存目录不可用")
        write_json(self.preferences, {"output": str(path)})
        self.output = path

    def status(self):
        state = self.store.status()
        try:
            model = None if self.offline or self.virtual else self.scales.load()
            scale = f"已启用 · {model['factor']:.7f}" if model else "未启用"
            if model and model["signature"]["algorithm"] != ALGORITHM_VERSION:
                scale = "旧版补偿不适用，请重新验证"
        except (KeyError, TypeError, ValueError, OSError):
            scale = "补偿文件异常，请停用"
        return dict(
            ready=state.ready,
            calibration=state.message,
            planes=state.planes,
            pose_count=len(triplet_paths(self.poses)) if self.poses else 0,
            empty=bool(self.empty and (self.empty / "triplet.json").exists()),
            camera=self.camera.serial if self.camera else "",
            exposure=self.camera.exposure if self.camera else None,
            scale=scale,
            competition=self.contest.snapshot() if self.contest else None,
            round_error=self.round_error,
        )

    def close_camera(self):
        if self.camera is not None:
            camera, self.camera = self.camera, None
            camera.close()

    def _round_settings(self, options):
        if self.offline:
            return dict(step=0.5, simulation=True, algorithm=ALGORITHM_VERSION)
        if not self.camera or not options.get("protected") or not options.get("port"):
            raise ValueError("请先打开相机、选择下位机并确认防护")
        if options["step"] not in (0.25, 0.5):
            raise ValueError("现场计时请选择 0.5° 或 0.25°")
        self.store.check_serial(self.camera.serial)
        Rig.load(self.store.current)
        correction = self.scales.load()
        return dict(
            algorithm=ALGORITHM_VERSION,
            step=options["step"],
            serial=self.camera.serial,
            port=options["port"],
            exposure=self.camera.exposure,
            format=options["format"],
            calibration=fingerprint(self.store.current),
            correction=hashlib.sha256(json.dumps(correction, sort_keys=True).encode()).hexdigest(),
        )

    def _timed(self, op, options, cancel, progress, preview):
        run = self.contest
        if run is None:
            raise ValueError(self.round_error)
        if op == "round_end":
            run.finish("timeout" if run.snapshot()["remaining_s"] <= 0 else "aborted")
            return "计时已结束，保留所有已完成工件与尝试记录。"
        settings = self._round_settings(options)
        if op == "round_start":
            run.start(self.output / "比赛记录", settings)
            return "600 秒计时已开始。每次换件后手动启动下一件。"
        if op not in ("round_piece", "round_retry", "round_auto"):
            raise ValueError("未知计时任务")
        if op == "round_auto" and not self.offline:
            raise ValueError("自动三件仅限离线演练")
        run.check()
        cancel.deadline_check = run.check
        try:
            while run.running:
                cancel.check()
                number = run.begin_piece(settings, op == "round_retry")
                progress("piece", number, 3)
                try:
                    if self.offline:
                        result = simulate(
                            EXAMPLES[number - 1],
                            0.5,
                            folder=next_directory(run.folder, f"模拟{number}"),
                            check=cancel.check,
                            progress=progress,
                            on_cloud=self.cloud_callback,
                        )
                    else:
                        args = dict(options, round_folder=run.folder)
                        if self.virtual:
                            args["case"] = EXAMPLES[number - 1]
                        result = self._perform("measure", args, cancel, progress, preview)
                    cancel.check()
                    run.accept(result)
                except BaseException as exc:
                    run.fail(str(exc))
                    raise
                if op != "round_auto":
                    break
            return result
        finally:
            cancel.deadline_check = None
            if run.running and run.snapshot()["remaining_s"] <= 0:
                run.finish("timeout")

    def execute(self, op, options, cancel: Cancel, progress, preview):
        cancel.check()
        if op.startswith("round_"):
            return self._timed(op, options, cancel, progress, preview)
        if (
            self.contest
            and self.contest.running
            and op not in ("open", "close", "probe", "board", "motor_status")
        ):
            raise RuntimeError("请先完成或结束本轮计时")
        if op in self.bench.operations:
            return self.bench.run(op, options, self, cancel, progress, preview)
        if op == "target_pdf":
            path = self._new("联调资料", "角度标靶").with_suffix(".pdf")
            plate(path)
            return str(path)
        if op == "scale_demo":
            self.pending_model = None
            model = demonstration()
            audit = export_validation(self._new("演示", "模拟补偿验证"), model)
            return dict(model, audit_folder=str(audit))
        if self.virtual and op.startswith("scale_"):
            raise RuntimeError("虚拟整机不能操作实测补偿")
        if op == "scale_template":
            path = self._new("联调资料", "标准件模板").with_suffix(".csv")
            return str(template(path))
        if op == "scale_fit" and not self.offline:
            self.pending_model = None
            records, scope = read_table(options["path"])
            model = fit_scale(records, scope)
            if scope["algorithm"] != ALGORITHM_VERSION:
                raise ValueError("标准件报告与当前算法版本不同，请重新采集验证")
            if scope["calibration_id"] != fingerprint(self.store.current):
                raise ValueError("标准件与现用标定不匹配")
            audit = export_validation(self._new("标准件", "补偿验证"), model)
            self.pending_model = model
            return dict(model, audit_folder=str(audit))
        if op == "scale_on" and not self.offline:
            if not self.pending_model or self.pending_model["signature"][
                "calibration_id"
            ] != fingerprint(self.store.current):
                raise ValueError("请先用当前标定的标准件记录验证")
            self.scales.enable(self.pending_model)
            self.pending_model = None
            return "已启用标准件补偿。原始主值会保留。"
        if op == "scale_off" and not self.offline:
            self.scales.disable()
            self.pending_model = None
            return "补偿已停用。不会更改已完成的测量。"
        return self._perform(op, options, cancel, progress, preview)

    def _connection(self, name, cancel):
        if self.virtual:
            if name != "虚拟 E2":
                raise ValueError("虚拟整机拒绝打开物理端口")
            return training_connection(self.bench.virtual, cancel)
        if self.offline:
            raise RuntimeError("离线模式禁止打开端口")
        return open_controller(name, cancel)

    def _perform(self, op, options, cancel: Cancel, progress, preview):
        check = cancel.check
        check()
        if self.offline and op not in {"simulate", "replay"}:
            raise RuntimeError("离线模式不会访问设备或更改实物标定")
        if op == "simulate":
            return simulate(
                options["case"],
                options["step"],
                folder=self._new("演示", "模拟"),
                on_cloud=self.cloud_callback,
                check=check,
                progress=progress,
            )
        if op == "replay":
            manifest = Path(options["path"])
            snapshot = manifest.parent / "calibration"
            cfg = snapshot if snapshot.is_dir() else self.store.current
            return replay(
                manifest,
                cfg,
                folder=self._new("复算", "回放"),
                check=check,
                progress=progress,
                on_cloud=self.cloud_callback,
                correction=None if self.offline or self.virtual else self.scales.load(),
            )
        if op == "new_batch":
            self.poses = next_directory(self.root / "标定采集", "标定板")
            self.poses.mkdir(parents=True)
            self._remember()
            return "已新建标定组，旧图和当前标定保留"
        if op == "planes":
            if not self.poses:
                raise ValueError("请先采集标定板")
            for pose in triplet_paths(self.poses):
                check_origin(json.loads((pose / "triplet.json").read_text("utf8")), self.virtual)
            planes = fit_planes(self.poses, self.store.current, check, progress)
            check()
            serial = json.loads((triplet_paths(self.poses)[0] / "triplet.json").read_text("utf8"))[
                "serial"
            ]
            self.store.publish_planes(planes, serial=serial)
            self.empty = None
            self._remember()
            left, right = planes["laser_a"], planes["laser_b"]
            worst = max(
                [*left.held_out_rmse_mm.values(), *right.held_out_rmse_mm.values()], default=None
            )
            review = f"留出复核最大 {worst:.4f} mm。" if worst is not None else ""
            return (
                f"双光平面已保存，左右误差 {left.rmse_mm:.4f} / {right.rmse_mm:.4f} mm。"
                f"{review}请重新拍空盘并标定转轴。"
            )
        if op == "npz":
            with np.load(options["path"], allow_pickle=False) as data:
                if "origin_json" in data.files:
                    origin = json.loads(data["origin_json"].item())
                    serial = check_origin(origin, self.virtual)
                    self.store.check_serial(serial)
                    if origin.get("optics") != optical_fingerprint(self.store.current):
                        raise ValueError("转轴观测与当前相机及双光平面不匹配")
                else:
                    # Preserve existing independently measured, three-array
                    # archives. Respect the session marker on older exports.
                    session = Path(options["path"]).parent / "session.json"
                    if session.is_file():
                        serial = check_origin(json.loads(session.read_text("utf8")), self.virtual)
                        self.store.check_serial(serial)
                axis = calibrate_axis(
                    data["angles_deg"], data["tracks_mm"], data["platform_mm"], toward_camera=True
                )
            check()
            self.store.publish_axis(axis)
            return f"已导入转轴，拟合误差 {axis.fit_rmse_mm:.4f} mm"
        if op == "open":
            if self.camera:
                raise RuntimeError("相机已打开")
            cam = TrainingCamera(self.bench.virtual) if self.virtual else ScanCamera()
            try:
                cam.open(options["exposure"])
                frame = cam.frame()
                check()
            except BaseException:
                cam.close()
                raise
            self.camera = cam
            preview(frame.image_bgr)
            return f"相机已打开 · {cam.serial} · {cam.exposure:.0f} μs"
        if op == "close":
            self.close_camera()
            return "相机已关闭"
        if op == "exposure":
            if not self.camera:
                raise RuntimeError("请先打开相机")
            check()
            self.camera.adjust_exposure(options["exposure"])
            frame = self.camera.frame()
            preview(frame.image_bgr)
            return f"当前曝光 {self.camera.exposure:.1f} μs，预览已更新"
        if op == "probe":
            with self._connection(options["port"], cancel) as ctl:
                return (
                    ("模拟 · " if self.virtual else "")
                    + f"下位机 {ctl.revision} · 电机端约 {ctl.mv/1000:.2f} V · {ctl.probe_drive()}"
                    if ctl.mv is not None
                    else "检测到原版 D 固件。静态拍摄时需接入就绪的电机驱动。"
                )
        if op not in ("pose", "empty", "axis", "measure", "raw", "inspect"):
            raise ValueError("未知任务")
        if not self.camera:
            raise RuntimeError("请先手动打开相机")
        if not options.get("protected"):
            raise RuntimeError("请先确认硬件防护和急停状态")
        if op == "pose" and not self.poses:
            self.execute("new_batch", {}, cancel, progress, preview)
        if op in ("empty", "axis", "measure"):
            self.store.check_serial(self.camera.serial)
            rig = Rig.load(self.store.current, need_axis=op == "measure")
        probe = None
        if op == "axis":
            if not self.empty:
                raise ValueError("请先采集空盘")
            meta = json.loads((self.empty / "triplet.json").read_text("utf8"))
            check_origin(meta, self.virtual)
            if "optics" in meta and meta["optics"] != optical_fingerprint(self.store.current):
                raise ValueError("空盘与现用标定不匹配，请重新拍摄空盘")
            if meta.get("serial") != self.camera.serial:
                raise ValueError("实际相机与空盘数据不匹配，请重新采集")
            baseline = empty_platform(self.empty, rig)
            probe = CylinderProbe(baseline, rig.camera)
        if op == "pose" and triplet_paths(self.poses):
            previous = triplet_paths(self.poses)[0]
            if (
                json.loads((previous / "triplet.json").read_text("utf8"))["serial"]
                != self.camera.serial
            ):
                raise ValueError("相机已更换，请新建标定组")
        model = self.scales.load() if op == "measure" and not self.virtual else None
        if self.virtual:
            index = len(triplet_paths(self.poses)) if self.poses else 0
            self.camera.plan(op, index, options.get("case", "B_pockets"))
        with self._connection(options["port"], cancel) as ctl:
            if op == "inspect":
                dest = self._new("试拍", "双路")
                frames = photograph(self.camera, ctl, dest)
                check()
                return inspect_signals(frames, self.store.current, dest)
            if op in ("pose", "empty"):
                path = (
                    next_directory(self.poses, "姿态")
                    if op == "pose"
                    else next_directory(self.root / "标定采集", "空盘")
                )
                triplet = photograph(self.camera, ctl, path)
                check()
                if op == "empty":
                    CylinderProbe(empty_platform(path, rig), rig.camera)
                    marker = path / "triplet.json"
                    meta = json.loads(marker.read_text("utf8"))
                    write_json(marker, dict(meta, optics=optical_fingerprint(self.store.current)))
                    self.empty = path
                    self._remember()
                    return "空盘已保存，请固定偏心圆柱"
                try:
                    rmse, counts = check_pose(triplet, self.store.current)
                except (ValueError, RuntimeError) as exc:
                    # Preserve bad pictures for inspection without counting them as calibration views.
                    (path / "triplet.json").rename(path / "rejected.json")
                    raise RejectedPose(f"未计入本组，原图已保留 · {exc}") from exc
                preview(triplet.left)
                return f"当前姿态已保存 · 重投影 {rmse:.3f} px · 左右 {counts[0]} / {counts[1]} 点"
            # Axis estimation needs full-turn coverage, not fine area integration.
            step = 1.0 if op == "axis" else options["step"]
            fmt = options["format"]
            if self.virtual and (op in ("axis", "raw") or fmt == "bmp"):
                fmt = "png"
            rec = record(
                self.camera,
                ctl,
                (
                    next_directory(options["round_folder"], op)
                    if options.get("round_folder")
                    else self._new("标定采集" if op == "axis" else "扫描", op)
                ),
                step=step,
                fmt="bmp" if op == "axis" and fmt in ("csv", "npz") else fmt,
                calibration=None if op == "raw" else self.store,
                axis_run=op == "axis",
                progress=progress,
                preview=preview,
                chord_probe=probe,
                on_cloud=self.cloud_callback,
            )
        if op == "raw":
            return f"已完成 {rec.info['positions']} 个角度，清单保存在 {rec.path}"
        if rec.info["analysis_error"]:
            raise ValueError(f"原图已保留，不能计算 · {rec.info['analysis_error']} · {rec.path}")
        if op == "axis":
            progress("axis", 0, 0)
            fit = fit_cylinder(rec.profiles, baseline, check)
            check()
            optics = optical_fingerprint(rec.path.parent / "calibration")
            if optics != optical_fingerprint(self.store.current):
                raise ValueError("采集中标定已改变，本次转轴不生效")
            fit.save_observations(
                rec.path.parent / "axis.npz",
                origin=dict(serial=self.camera.serial, synthetic=self.virtual, optics=optics),
            )
            check()
            self.store.publish_axis(fit.axis)
            return (
                f"转轴已保存 · {len(fit.angles)} 个工位 · 径向残差 {fit.axis.radial_rmse_mm:.4f} mm"
            )
        return evaluate(
            rec.profiles,
            rec.rig.axis,
            source=rec.path.name,
            synthetic=rec.info["synthetic"],
            step=step,
            position_count=rec.info["positions"],
            progress=progress,
            check=check,
            extra=rec.info,
            folder=rec.path.parent / "result",
            correction=model,
        )

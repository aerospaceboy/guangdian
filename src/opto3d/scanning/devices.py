"""Explicit, single-owner camera and E-board access. Importing never opens a device."""

from __future__ import annotations

from contextlib import contextmanager, suppress
from threading import Event, Lock
from time import monotonic
import secrets
from dataclasses import dataclass
import numpy as np

from opto3d.camera import HikCamera
from opto3d.camera.frame_counter import follows
from opto3d.utils.config_loader import load_yaml_config
from .diagnostics import JobRecord


class Stopped(RuntimeError):
    """The operator interrupted acquisition. Partial scans must not be committed."""


class Cancel:
    """Cooperative cancellation with a priority abort while a scan is armed."""

    def __init__(self):
        self.event = Event()
        self._lock = Lock()
        self._abort = None
        self.deadline_check = None

    def request(self):
        self.event.set()
        with self._lock:
            if self._abort is not None:
                self._abort()

    def check(self):
        if self.deadline_check is not None:
            self.deadline_check()
        if self.event.is_set():
            raise Stopped("已停止，本次未完成的数据不用于测量")

    @contextmanager
    def armed(self, abort):
        with self._lock:
            self.check()
            self._abort = abort
        try:
            yield
        except BaseException:
            abort()
            raise
        finally:
            with self._lock:
                self._abort = None


def available_ports():
    from serial.tools.list_ports import comports

    return sorted(p.device for p in comports() if (p.vid, p.pid) == (0x0483, 0x5740))


@contextmanager
def controller_link(name, cancel):
    """Open an explicitly selected CDC endpoint. No handshake or actuation here."""
    import serial

    cancel.check()
    if not name or name not in available_ports():
        raise RuntimeError("未找到选择的 STM32 串口，请检查电源开关和 USB 数据线")
    with serial.Serial(name, 115200, timeout=0.020, write_timeout=0.1) as port:
        port.reset_input_buffer()
        yield Controller(port, cancel)


@contextmanager
def open_controller(name, cancel):
    with controller_link(name, cancel) as ctl:
        ctl.identify()
        ctl.check_revision()
        yield ctl


@dataclass(frozen=True)
class Triplet:
    dark: np.ndarray
    left: np.ndarray
    right: np.ndarray
    frame_numbers: tuple[int, int, int]
    exposure_us: float
    gain_db: float


class ScanCamera:
    """One selected MV-CS016-10UC with fixed geometry and manual exposure."""

    def __init__(self):
        self.device = None
        self.serial = ""
        self.exposure = 0.0

    def open(self, exposure_us=2000, serial_number=None):
        if self.device is not None:
            raise RuntimeError("相机已经打开")
        if not 50 <= exposure_us <= 30000:
            raise ValueError("扫描曝光应在 50 至 30000 μs 之间")
        settings = load_yaml_config("config/camera_default.yaml")
        cfg = settings["camera"]
        cam = HikCamera(
            mv_import_dir=settings["sdk"]["mv_import_dir"] or None,
            bayer_cvt_quality=settings["sdk"]["bayer_cvt_quality"],
        )
        try:
            info = cam.open(serial_number=serial_number or None)
            if info.model_name != cfg["expected_model"]:
                raise RuntimeError(f"相机型号与标定不匹配 · {info.model_name}")
            cam.configure_from_dict(
                dict(
                    cfg,
                    exposure_auto=False,
                    gain_auto=False,
                    exposure_time_us=exposure_us,
                    gain_db=0.0,
                )
            )
            if cam.get_resolution() != (1440, 1080):
                raise RuntimeError("相机分辨率与 V3.5 标定不符")
            self.exposure = cam.get_exposure_time().current
            if abs(self.exposure - exposure_us) > max(0.02 * exposure_us, 10):
                raise RuntimeError("相机曝光设置未生效")
            cam.start_software_trigger()
            self.serial = info.serial_number
            self.device = cam
        except BaseException:
            cam.close()
            raise

    def frame(self):
        if self.device is None:
            raise RuntimeError("请先手动打开相机")
        f = self.device.trigger_frame(125)
        if f.image_bgr.shape != (1080, 1440, 3) or f.image_bgr.dtype != np.uint8:
            raise RuntimeError("相机返回的图像格式已变化")
        return f

    def adjust_exposure(self, exposure_us):
        """Apply exposure between tasks and clear buffered frames before preview."""
        if self.device is None or not 50 <= exposure_us <= 30000:
            raise ValueError("请先打开相机并选择 50 至 30000 μs")
        cam = self.device
        try:
            cam.stop_grabbing()
            cam.set_exposure_auto(False)
            actual = cam.set_exposure_time(exposure_us)
            if not np.isfinite(actual) or abs(actual - exposure_us) > max(10, exposure_us * 0.02):
                raise RuntimeError("曝光设置与相机读回值不一致")
            cam.start_software_trigger()
            self.exposure = actual
        except Exception:
            self.close()
            raise

    def close(self):
        if self.device is not None:
            dev, self.device = self.device, None
            dev.close()


JOG_STEPS = (0.25, 0.5, 1.0, 5.0, 15.0)


class Controller:
    """Newline protocol. A command has exactly one reply and is never retransmitted."""

    def __init__(self, port, cancel: Cancel):
        self.port = port
        self.cancel = cancel
        self._writes = Lock()
        self._aborted = False
        self._remaining = 0
        self.version = None
        self.mv = None
        self.link_checked = False
        self._feedback = None
        self.last_job = None
        self._last_frame = None

    def _ask(self, cmd, expected="OK", timeout=0.6):
        message = (cmd + "\n").encode("ascii")
        deadline = monotonic() + timeout
        with self._writes:
            self.cancel.check()
            if self._aborted:
                raise Stopped("本次控制会话已中止，请重新连接")
            if self.port.write(message) != len(message):
                raise IOError("下位机串口写入不完整")
        response = bytearray()
        while monotonic() < deadline:
            self.cancel.check()
            ch = self.port.read(1)
            if ch == b"\n":
                self.cancel.check()
                reply = response.decode("ascii", errors="replace").removesuffix("\r")
                if reply == "LASER":
                    self.version = self.mv = None
                    self._feedback = None
                    self.link_checked = False
                    raise IOError(
                        "激光供电故障已锁定，请断电检查两路模组、线序和 U2，排障后重新上电"
                    )
                if expected is None or reply == expected:
                    return reply
                errors = {
                    "VOLT": "供电异常，请检查电池和采样电压",
                    "MOTOR": "电机未到位、报警或通信异常",
                    "ORDER": "控制板命令顺序错误，请检查固件或扫描时序",
                    "ABORT": "下位机已中止",
                }
                raise IOError(f"{errors.get(reply,'下位机应答异常')} · {cmd} / {reply!r}")
            response.extend(ch)
            if len(response) > 40:
                raise IOError("下位机应答过长")
        raise TimeoutError(f"等待下位机超时 · {cmd}")

    def verify_link(self, count=5):
        """E2 loopback without a voltage read, UART request or output command."""
        if self._remaining or not 1 <= count <= 20:
            raise RuntimeError("USB 自检仅限待机状态")
        self.link_checked = False
        self._ask("BOARD?", "OP3D-E2")
        return self._echo(count)

    def _echo(self, count):
        self.link_checked = False
        elapsed = []
        for _ in range(count):
            token = secrets.token_hex(4).upper()
            start = monotonic()
            self._ask("ECHO " + token, token)
            elapsed.append((monotonic() - start) * 1000)
        self.link_checked = True
        return {
            "firmware": self.revision,
            "protocol": "E2",
            "echoes": count,
            "median_ms": float(np.median(elapsed)),
            "max_ms": max(elapsed),
        }

    def identify(self):
        self._feedback = None
        self.last_job = None
        self.version = None
        self.mv = None
        self._ask("ID?", "OP3D-D")
        status = self._ask("STAT?", None)
        if status == "ORDER":
            # D firmware rejects unknown commands while idle and does not move.
            self.version = "D"
        elif status.startswith("E1 ") and status[3:].isdigit():
            self.mv = int(status[3:])
            if not 10800 <= self.mv <= 13000:
                raise IOError(f"电机端电压异常 · {self.mv/1000:.2f} V")
            self.version = "E1"
        else:
            raise IOError(f"无法确认控制板状态 · {status!r}")
        return self.version

    @property
    def revision(self):
        if self._feedback and self.link_checked:
            return self._feedback
        return "E2" if self.link_checked else self.version

    def check_revision(self):
        # STAT? intentionally retains its E1 response for older host software.
        if self._remaining:
            raise RuntimeError("不能在采集中检查固件版本")
        self._feedback = None
        self.link_checked = False
        if self.version == "E1":
            reply = self._ask("BOARD?", None)
            if reply not in ("OP3D-E2", "ORDER"):
                raise IOError(f"控制板版本确认失败 · {reply}")
            if reply == "OP3D-E2":
                self._echo(1)
                # E5 preserves the original passive USB handshake. Check the
                # additional status only on a powered, positively identified
                # controller. An idle E2 returns ORDER to this read-only query.
                self.check_laser_status()
        return self.revision

    def check_laser_status(self):
        if not self.link_checked or self.version != "E1" or self._remaining:
            raise RuntimeError("请先确认供电和空闲状态")
        self._feedback = None
        try:
            reply = self._ask("LSTAT?", None)
            if reply not in ("ORDER", "E5 READY"):
                raise IOError(f"激光供电状态应答异常 · {reply!r}")
            if reply == "E5 READY":
                # E6 retains the E5 handshake for older clients. E5 rejects
                # an unrecognised idle command with ORDER and cannot move.
                record = self.diagnostics()
                if record and record.laser_latched:
                    raise IOError("激光供电故障已锁定，请断电排查")
                self._feedback = "E6" if record else "E5"
        except (OSError, Stopped):
            self.version = self.mv = None
            self.link_checked = False
            raise
        return self.revision

    def diagnostics(self):
        """Passive on E6, including after a latched fault. Never retry a motion."""
        if not self.link_checked or self._remaining:
            raise RuntimeError("读取停机记录需要空闲控制板和 USB 自检")
        line = self._ask("DIAG?", None)
        if self._feedback != "E6" and (
            line == "ORDER" or (line == "VOLT" and self.version is None)
        ):
            return None
        try:
            return JobRecord.parse(line)
        except ValueError as exc:
            raise IOError(str(exc)) from exc

    def _confirm(self, mode, pulses, steps):
        if self._feedback != "E6":
            return
        self.last_job = None
        record = self.diagnostics()
        try:
            self.last_job = record.require(mode, pulses, steps)
        except ValueError as exc:
            raise IOError(str(exc)) from exc

    def _abort(self):
        with self._writes:
            if not self._aborted:
                self._aborted = True
                with suppress(Exception):
                    self.port.write(b"!\n")

    def probe_drive(self):
        if self.version != "E1" or self._remaining:
            raise RuntimeError("仅在已确认供电的控制板待机时可查询电机")
        reply = self._ask("MOTOR?", None)
        messages = {
            "NO_REPLY": "电机无应答，请核对 TTL 线序、驱动固件、波特率和地址",
            "FAULT": "驱动报警，请断能检查",
            "DISABLED": "驱动未使能",
            "BUSY": "驱动尚未到位",
            "VOLT": "电压异常",
        }
        if reply != "READY":
            raise IOError(messages.get(reply, f"无法确认驱动状态 · {reply}"))
        return "电机已使能并到位"

    def jog(self, degrees):
        """One bounded relative move. Never infer position or automatically retry."""
        if (
            not self.link_checked
            or self.version != "E1"
            or self._remaining
            or self.mv is None
            or not 10800 <= self.mv <= 13000
        ):
            raise RuntimeError("点动需要 E2、E5 或 E6 固件、正常供电和空闲状态")
        if isinstance(degrees, bool) or abs(degrees) not in JOG_STEPS:
            raise ValueError("点动仅支持正反向 0.25、0.5、1、5 或 15 度")
        with self.cancel.armed(self._abort):
            self._ask(f"JOG {int(degrees*4):+d}", timeout=1.35)
            self._confirm("+" if degrees > 0 else "-", round(abs(degrees) * 40), 1)
            self.cancel.check()

    @contextmanager
    def turn(self, step):
        if self.version is None:
            raise RuntimeError("请先确认下位机身份")
        if step not in (0.25, 0.5, 1):
            raise ValueError("无效步距")
        with self.cancel.armed(self._abort):
            self.last_job = None
            self._last_frame = None
            self._ask(f"START {int(4*step)}")
            self._remaining = int(360 / step)
            yield
            if self._remaining:
                raise Stopped("转台采集提前结束")
            self._confirm("S", 14400, int(360 / step))

    def advance(self, last):
        if self._remaining <= 0 or bool(last) != (self._remaining == 1):
            raise ValueError("步进命令与整圈工位数不一致")
        self._ask("STEP", "DONE" if last else "OK", 1.25)
        self._remaining -= 1

    def _lit(self, cam, channel):
        start = monotonic()
        self._ask(channel, timeout=0.13)
        # E5 acknowledges only after the output settling interval. Keep
        # the host-side delay on legacy firmware and unnegotiated links.
        if not self._feedback:
            self.cancel.event.wait(0.004)
        self.cancel.check()
        if monotonic() - start >= 0.15:
            raise TimeoutError("开光确认超时")
        frame = cam.frame()
        self.cancel.check()
        self._ask("OFF", timeout=0.16)
        if monotonic() - start > 0.17:
            raise TimeoutError("取帧或关光应答过慢，已中止")
        return frame

    def triplet(self, cam):
        self.cancel.check()
        dark = cam.frame()
        if not follows(self._last_frame, dark.frame_num):
            raise RuntimeError("暗场帧号不连续，已停止本次采集")
        if (
            not np.isfinite([dark.exposure_time_us, dark.gain_db]).all()
            or dark.exposure_time_us <= 0
        ):
            raise RuntimeError("暗场曝光或增益异常")
        left = self._lit(cam, "A")
        if not follows(dark.frame_num, left.frame_num):
            raise RuntimeError("左光帧号不连续，已停止本次采集")
        right = self._lit(cam, "B")
        numbers = (dark.frame_num, left.frame_num, right.frame_num)
        if not follows(left.frame_num, right.frame_num):
            raise RuntimeError("右光帧号不连续，已停止本次采集")
        self._last_frame = right.frame_num
        for f in (left, right):
            if (
                f.image_bgr.shape != dark.image_bgr.shape
                or f.exposure_time_us != dark.exposure_time_us
                or f.gain_db != dark.gain_db
            ):
                raise RuntimeError("同一角度的三张图像参数不一致")
        return Triplet(
            dark.image_bgr,
            left.image_bgr,
            right.image_bgr,
            numbers,
            float(dark.exposure_time_us),
            float(dark.gain_db),
        )

    def stationary(self, cam):
        """A dedicated pair cycle on E1, or the D cycle terminated BEFORE STEP."""
        if self.version is None:
            raise RuntimeError("请先确认下位机身份")
        with self.cancel.armed(self._abort):
            self._last_frame = None
            self._ask("POSE" if self.version == "E1" else "START 4")
            pair = self.triplet(cam)
            if self.version == "D":
                self._abort()
            else:
                self._confirm("P", 0, 0)
            self.cancel.check()
            return pair

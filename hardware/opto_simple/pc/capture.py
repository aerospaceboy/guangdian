"""Rev D point-and-stop scan. Importing this file opens no devices."""

from contextlib import suppress
import csv
from datetime import datetime
from pathlib import Path
import shutil
import time

import cv2


class Stopped(RuntimeError):
    pass


def match_ports():
    from serial.tools.list_ports import comports

    return sorted(p.device for p in comports() if (p.vid, p.pid) == (0x0483, 0x5740))


def open_port(name):
    import serial

    if not name or name not in match_ports():
        raise RuntimeError("下位机串口已断开，请检查开关和数据线")
    dev = serial.Serial(name, 115200, timeout=0.025, write_timeout=0.15)
    try:
        dev.reset_input_buffer()
        return dev
    except BaseException:
        dev.close()
        raise


class Camera:
    """One MVS camera. A fresh software trigger for every preview and scan exposure."""

    def __init__(self):
        self.device = None
        self.previous = None

    def open(self):
        from opto3d.camera import HikCamera

        self.device = cam = HikCamera()
        info = cam.open()
        if info.model_name != "MV-CS016-10UC":
            raise RuntimeError(f"相机型号与标定不符，检测到 {info.model_name}")
        cam.configure_from_dict(
            dict(
                width=1440,
                height=1080,
                exposure_auto=False,
                gain_auto=False,
                exposure_time_us=2000.0,
                gain_db=0,
            )
        )
        if cam.get_resolution() != (1440, 1080):
            raise RuntimeError("图像尺寸与相机标定不符")
        mv = cam._cam
        for key, value in (
            ("TriggerSelector", "FrameStart"),
            ("TriggerSource", "Software"),
            ("TriggerMode", "On"),
        ):
            if mv.MV_CC_SetEnumValueByString(key, value) != 0:
                raise RuntimeError(f"相机设置失败  {key} = {value}")
        cam.start_grabbing()
        if mv.MV_CC_ClearImageBuffer() != 0:
            raise RuntimeError("相机缓存清理失败")

    def frame(self):
        if self.device._cam.MV_CC_SetCommandValue("TriggerSoftware") != 0:
            raise RuntimeError("相机软件触发失败")
        f = self.device.grab_frame(125)
        if f is None or f.frame_num == self.previous or f.image_bgr.shape != (1080, 1440, 3):
            raise RuntimeError("采集超时、帧号重复或图像尺寸异常")
        self.previous = f.frame_num
        return f.image_bgr

    def close(self):
        if self.device is not None:
            self.device.close()
            self.device = None


def write_image(path, image):
    ok, buf = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    if not ok:
        raise RuntimeError("保存图像失败")
    path.write_bytes(buf.tobytes())


def acquire(camera, port, stop, quarter_steps, folder, progress=lambda *args: None):
    """Exclusive use of camera/port. Never retry a motion or resume a partial turn."""
    if quarter_steps not in (1, 2, 4):
        raise ValueError("无效步距")
    folder = Path(folder)
    count = 1440 // quarter_steps
    active = False

    def check():
        if stop.is_set():
            raise Stopped("已中止，本次数据不用于计算")

    def request(cmd, expected="OK"):
        check()
        data = (cmd + "\n").encode("ascii")
        if port.write(data) != len(data):
            raise RuntimeError("串口写入失败")
        deadline = time.monotonic() + (1.25 if cmd == "STEP" else 0.6)
        reply = bytearray()
        while time.monotonic() < deadline:
            check()
            ch = port.read(1)
            if ch == b"\n":
                text = reply.decode("ascii", errors="replace").strip()
                if text != expected:
                    reason = {
                        "VOLT": "电压异常，请检查电池和分压采样",
                        "MOTOR": "驱动无应答、未到位或报警",
                        "ORDER": "命令顺序异常，已终止",
                    }.get(text, "下位机应答异常")
                    raise RuntimeError(f"{reason}  [{text}]")
                return
            reply.extend(ch)
            if len(reply) > 40:
                raise RuntimeError("下位机应答过长")
        raise TimeoutError(f"下位机应答超时  {cmd}")

    def grab(channel):
        start = time.monotonic()
        request(channel)
        if stop.wait(0.004):
            check()
        frame = camera.frame()
        check()
        if time.monotonic() - start > 0.16:
            raise TimeoutError("取帧过慢，无法确认激光状态")
        request("OFF")
        return frame

    request("ID?", "OP3D-D")
    folder.mkdir(parents=True, exist_ok=False)
    partial = folder / "incomplete.csv"
    try:
        with partial.open("x", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["angle_deg", "laser_id", "on", "off"])
            active = True
            request(f"START {quarter_steps}")
            for i in range(count):
                check()
                dark = camera.frame()
                a = grab("A")
                b = grab("B")
                names = [f"{i:04d}_{k}.png" for k in ("off", "a", "b")]
                for name, frame in zip(names, (dark, a, b)):
                    check()
                    write_image(folder / name, frame)
                for tag, name in zip(("laser_a", "laser_b"), names[1:]):
                    writer.writerow([f"{i*quarter_steps/4:.2f}", tag, name, names[0]])
                fh.flush()
                request("STEP", "DONE" if i == count - 1 else "OK")
                progress(i + 1, count, a)
            active = False
        check()
        partial.rename(folder / "scan.csv")
        return folder / "scan.csv"
    finally:
        if active:
            with suppress(Exception):
                port.write(b"!\n")


def new_folder(root, quarter_steps):
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    # Worst-case uncompressible RGB frame plus file system / PNG overhead.
    free_required = 1440 // quarter_steps * 3 * 4_800_000 + 200_000_000
    if shutil.disk_usage(root).free < free_required:
        raise OSError(f"磁盘剩余空间需至少 {free_required/1e9:.1f} GB")
    return root / datetime.now().strftime("%Y%m%d_%H%M%S_%f")

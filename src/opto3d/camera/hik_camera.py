"""Stage 1 Hikrobot industrial camera wrapper (MV-CS016-10UC)."""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from opto3d.camera.mvs_sdk import (
    CameraDeviceInfo,
    MvsSdkError,
    decode_c_char_array,
    load_mvs_sdk,
)


@dataclass(frozen=True)
class FloatRange:
    """Current value and valid range of a camera float node."""

    current: float
    minimum: float
    maximum: float


@dataclass
class CapturedFrame:
    """Single decoded frame and its acquisition metadata."""

    image_bgr: np.ndarray
    width: int
    height: int
    frame_num: int
    pixel_type: int
    host_timestamp: float
    exposure_time_us: float
    gain_db: float


class HikCamera:
    """Minimal, reliable wrapper around Hikrobot MVS SDK for Stage 1 capture."""

    def __init__(
        self,
        mv_import_dir: str | Path | None = None,
        bayer_cvt_quality: int = 1,
    ) -> None:
        self._sdk = load_mvs_sdk(mv_import_dir)
        self._bayer_cvt_quality = int(bayer_cvt_quality)
        self._sdk_initialized = False
        self._cam: Any = None
        self._is_open = False
        self._is_grabbing = False
        self._device_info: CameraDeviceInfo | None = None
        self._convert_buffer: ctypes.Array | None = None
        self._convert_buffer_size = 0
        self._triggered = False
        self._trigger_settings: tuple[float, float] | None = None
        self._last_trigger_frame: int | None = None

    @property
    def device_info(self) -> CameraDeviceInfo | None:
        return self._device_info

    @property
    def is_open(self) -> bool:
        return self._is_open

    @property
    def is_grabbing(self) -> bool:
        return self._is_grabbing

    def open(self, device_index: int = 0, serial_number: str | None = None) -> CameraDeviceInfo:
        """Initialize SDK, locate the target camera, and open it exclusively."""
        if self._is_open:
            raise MvsSdkError("Camera is already open.")

        ret = self._sdk.MvCamera.MV_CC_Initialize()
        if ret != 0:
            raise MvsSdkError("MV_CC_Initialize failed", ret)
        self._sdk_initialized = True

        try:
            device_list = self._sdk.MV_CC_DEVICE_INFO_LIST()
            layer_mask = self._sdk.MV_USB_DEVICE | self._sdk.MV_GIGE_DEVICE
            ret = self._sdk.MvCamera.MV_CC_EnumDevices(layer_mask, device_list)
            if ret != 0:
                raise MvsSdkError("MV_CC_EnumDevices failed", ret)
            if device_list.nDeviceNum == 0:
                raise MvsSdkError(
                    "No Hikrobot camera detected. Check USB3.0 cable and make sure Hikrobot MVS client is closed."
                )

            selected_idx = self._select_device_index(device_list, device_index, serial_number)
            raw_dev_info = ctypes.cast(
                device_list.pDeviceInfo[selected_idx],
                ctypes.POINTER(self._sdk.MV_CC_DEVICE_INFO),
            ).contents

            self._cam = self._sdk.MvCamera()
            ret = self._cam.MV_CC_CreateHandle(raw_dev_info)
            if ret != 0:
                raise MvsSdkError("MV_CC_CreateHandle failed", ret)

            ret = self._cam.MV_CC_OpenDevice(self._sdk.MV_ACCESS_Exclusive, 0)
            if ret != 0:
                raise MvsSdkError(
                    "MV_CC_OpenDevice failed (ensure camera is not already opened in MVS client)",
                    ret,
                )
            self._is_open = True

            # Set optimal packet size for GigE cameras; ignored for USB3.
            if raw_dev_info.nTLayerType == self._sdk.MV_GIGE_DEVICE:
                packet_size = self._cam.MV_CC_GetOptimalPacketSize()
                if int(packet_size) > 0:
                    self._cam.MV_CC_SetIntValue("GevSCPSPacketSize", int(packet_size))

            # Continuous acquisition mode (TriggerMode = Off)
            ret = self._cam.MV_CC_SetEnumValue("TriggerMode", self._sdk.MV_TRIGGER_MODE_OFF)
            if ret != 0:
                raise MvsSdkError("Failed to set TriggerMode=Off", ret)

            # Set Bayer interpolation quality (0=fast, 1=balanced, 2=optimal)
            self._cam.MV_CC_SetBayerCvtQuality(self._bayer_cvt_quality)

            self._device_info = self._extract_device_info(selected_idx, raw_dev_info)
            return self._device_info
        except Exception:
            self.close()
            raise

    def configure_from_dict(self, cam_cfg: dict[str, Any]) -> None:
        """Apply Stage 1 camera configuration (full ROI, manual exposure/gain, optional FPS)."""
        self._require_open()

        if "width" in cam_cfg and "height" in cam_cfg:
            self.set_roi(
                width=int(cam_cfg["width"]),
                height=int(cam_cfg["height"]),
                offset_x=int(cam_cfg.get("offset_x", 0)),
                offset_y=int(cam_cfg.get("offset_y", 0)),
            )

        if not cam_cfg.get("exposure_auto", False):
            self.set_exposure_auto(False)
        if not cam_cfg.get("gain_auto", False):
            self.set_gain_auto(False)

        if "exposure_time_us" in cam_cfg:
            self.set_exposure_time(float(cam_cfg["exposure_time_us"]))
        if "gain_db" in cam_cfg:
            self.set_gain(float(cam_cfg["gain_db"]))

        if cam_cfg.get("acquisition_frame_rate_enable", False):
            self._cam.MV_CC_SetBoolValue("AcquisitionFrameRateEnable", True)
            if "acquisition_frame_rate" in cam_cfg:
                self._cam.MV_CC_SetFloatValue(
                    "AcquisitionFrameRate", float(cam_cfg["acquisition_frame_rate"])
                )

    def set_roi(self, width: int, height: int, offset_x: int = 0, offset_y: int = 0) -> tuple[int, int]:
        """Set camera sensor ROI (resets offsets to 0 first so full 1440x1080 always succeeds)."""
        self._require_open()
        if self._is_grabbing:
            raise MvsSdkError("Cannot change ROI while grabbing.")

        # Reset offsets first so Width/Height expansion is not blocked by prior ROI offsets
        self._cam.MV_CC_SetIntValue("OffsetX", 0)
        self._cam.MV_CC_SetIntValue("OffsetY", 0)

        ret_w = self._cam.MV_CC_SetIntValue("Width", int(width))
        if ret_w != 0:
            raise MvsSdkError(f"Failed to set Width={width}", ret_w)
        ret_h = self._cam.MV_CC_SetIntValue("Height", int(height))
        if ret_h != 0:
            raise MvsSdkError(f"Failed to set Height={height}", ret_h)

        if offset_x > 0:
            ret_ox = self._cam.MV_CC_SetIntValue("OffsetX", int(offset_x))
            if ret_ox != 0:
                raise MvsSdkError(f"Failed to set OffsetX={offset_x}", ret_ox)
        if offset_y > 0:
            ret_oy = self._cam.MV_CC_SetIntValue("OffsetY", int(offset_y))
            if ret_oy != 0:
                raise MvsSdkError(f"Failed to set OffsetY={offset_y}", ret_oy)

        return self.get_resolution()

    def set_exposure_auto(self, enabled: bool) -> None:
        self._require_open()
        # 0 = Off, 2 = Continuous in GenICam / Hikrobot MVS
        value = 2 if enabled else 0
        ret = self._cam.MV_CC_SetEnumValue("ExposureAuto", value)
        if ret != 0:
            raise MvsSdkError(f"Failed to set ExposureAuto={value}", ret)

    def set_gain_auto(self, enabled: bool) -> None:
        self._require_open()
        value = 2 if enabled else 0
        ret = self._cam.MV_CC_SetEnumValue("GainAuto", value)
        if ret != 0:
            raise MvsSdkError(f"Failed to set GainAuto={value}", ret)

    def get_exposure_time(self) -> FloatRange:
        return self._get_float_node("ExposureTime")

    def set_exposure_time(self, exposure_us: float) -> float:
        """Set manual exposure time in microseconds, clamped to hardware limits."""
        self._require_open()
        bounds = self.get_exposure_time()
        clamped = float(np.clip(exposure_us, bounds.minimum, bounds.maximum))
        ret = self._cam.MV_CC_SetFloatValue("ExposureTime", clamped)
        if ret != 0:
            raise MvsSdkError(f"Failed to set ExposureTime={clamped}", ret)
        return self.get_exposure_time().current

    def get_gain(self) -> FloatRange:
        return self._get_float_node("Gain")

    def set_gain(self, gain_db: float) -> float:
        """Set manual gain in dB, clamped to hardware limits."""
        self._require_open()
        bounds = self.get_gain()
        clamped = float(np.clip(gain_db, bounds.minimum, bounds.maximum))
        ret = self._cam.MV_CC_SetFloatValue("Gain", clamped)
        if ret != 0:
            raise MvsSdkError(f"Failed to set Gain={clamped}", ret)
        return self.get_gain().current

    def get_resolution(self) -> tuple[int, int]:
        """Return active sensor ROI (width, height)."""
        self._require_open()
        st_w = self._sdk.MVCC_INTVALUE()
        st_h = self._sdk.MVCC_INTVALUE()
        ret_w = self._cam.MV_CC_GetIntValue("Width", st_w)
        ret_h = self._cam.MV_CC_GetIntValue("Height", st_h)
        if ret_w != 0 or ret_h != 0:
            raise MvsSdkError("Failed to query Width/Height", ret_w or ret_h)
        return int(st_w.nCurValue), int(st_h.nCurValue)

    def start_grabbing(self) -> None:
        self._require_open()
        if self._is_grabbing:
            return
        ret = self._cam.MV_CC_StartGrabbing()
        if ret != 0:
            raise MvsSdkError("MV_CC_StartGrabbing failed", ret)
        self._is_grabbing = True

    def start_software_trigger(self) -> None:
        """Select one FrameStart per software trigger, with fixed gain/exposure."""
        self._require_open()
        if self._is_grabbing:
            raise MvsSdkError("Stop grabbing before changing trigger mode")
        for node, key in (
            ("AcquisitionMode","Continuous"),
            ("TriggerSelector","FrameStart"),
            ("TriggerSource","Software"),
            ("TriggerMode","On"),
        ):
            ret = self._cam.MV_CC_SetEnumValueByString(node, key)
            if ret != 0:
                raise MvsSdkError(f"Setting {node}={key} failed", ret)
        self._trigger_settings = (self.get_exposure_time().current, self.get_gain().current)
        self.start_grabbing()
        ret = self._cam.MV_CC_ClearImageBuffer()
        if ret != 0:
            self.stop_grabbing()
            raise MvsSdkError("Camera buffer clear failed", ret)
        self._last_trigger_frame = None
        self._triggered = True

    def trigger_frame(self, timeout_ms: int = 125) -> CapturedFrame:
        if not self._triggered or not self._is_grabbing:
            raise MvsSdkError("Software trigger has not been armed")
        ret = self._cam.MV_CC_SetCommandValue("TriggerSoftware")
        if ret != 0:
            raise MvsSdkError("Camera software trigger failed", ret)
        frame = self.grab_frame(timeout_ms)
        if frame is None:
            raise MvsSdkError("相机软件触发未在限时内返回新帧")
        prev = self._last_trigger_frame
        if prev is not None and not (
            frame.frame_num == prev + 1 or
            (prev in (65535, 4294967295) and frame.frame_num in (0, 1))
        ):
            raise MvsSdkError(f"相机帧序异常 · {prev} → {frame.frame_num}")
        self._last_trigger_frame = frame.frame_num
        return frame

    def stop_grabbing(self) -> None:
        self._triggered = False
        self._trigger_settings = None
        if self._cam is not None and self._is_grabbing:
            self._cam.MV_CC_StopGrabbing()
            self._is_grabbing = False

    def grab_frame(self, timeout_ms: int = 1000) -> CapturedFrame | None:
        """Acquire one frame and decode it to an 8-bit BGR numpy array."""
        self._require_open()
        if not self._is_grabbing:
            raise MvsSdkError("Camera is not grabbing. Call start_grabbing() first.")

        st_out = self._sdk.MV_FRAME_OUT()
        ctypes.memset(ctypes.byref(st_out), 0, ctypes.sizeof(st_out))

        ret = self._cam.MV_CC_GetImageBuffer(st_out, int(timeout_ms))
        if ret != 0 or not st_out.pBufAddr:
            return None

        try:
            info = st_out.stFrameInfo
            width = int(info.nWidth)
            height = int(info.nHeight)
            pixel_type = int(info.enPixelType)
            frame_num = int(info.nFrameNum)
            frame_len = int(info.nFrameLen)
            if self._triggered and (int(getattr(info,"nLostPacket",0)) or
                                    width<=0 or height<=0 or frame_len<width*height):
                raise MvsSdkError(f"相机返回不完整的帧 · {frame_num}")
            bgr = self._decode_to_bgr(st_out.pBufAddr, frame_len, width, height, pixel_type)
            host_ts = time.time()
        finally:
            self._cam.MV_CC_FreeImageBuffer(st_out)

        # Software-triggered acquisitions fix both nodes before the first frame.
        # Do not make two USB control round trips while a laser is on.
        exposure, gain = self._trigger_settings or (
            self.get_exposure_time().current, self.get_gain().current
        )
        return CapturedFrame(
            image_bgr=bgr,
            width=width,
            height=height,
            frame_num=frame_num,
            pixel_type=pixel_type,
            host_timestamp=host_ts,
            exposure_time_us=exposure,
            gain_db=gain,
        )

    def close(self) -> None:
        """Safely stop grabbing, close device, destroy handle, and finalize SDK."""
        try:
            self.stop_grabbing()
        finally:
            if self._cam is not None:
                if self._is_open:
                    self._cam.MV_CC_CloseDevice()
                    self._is_open = False
                self._cam.MV_CC_DestroyHandle()
                self._cam = None
            self._convert_buffer = None
            self._convert_buffer_size = 0
            if self._sdk_initialized:
                self._sdk.MvCamera.MV_CC_Finalize()
                self._sdk_initialized = False

    def __enter__(self) -> "HikCamera":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _require_open(self) -> None:
        if not self._is_open or self._cam is None:
            raise MvsSdkError("Camera is not open.")

    def _get_float_node(self, node_name: str) -> FloatRange:
        self._require_open()
        st_float = self._sdk.MVCC_FLOATVALUE()
        ctypes.memset(ctypes.byref(st_float), 0, ctypes.sizeof(st_float))
        ret = self._cam.MV_CC_GetFloatValue(node_name, st_float)
        if ret != 0:
            raise MvsSdkError(f"MV_CC_GetFloatValue('{node_name}') failed", ret)
        return FloatRange(
            current=float(st_float.fCurValue),
            minimum=float(st_float.fMin),
            maximum=float(st_float.fMax),
        )

    def _select_device_index(self, device_list: Any, device_index: int, serial_number: str | None) -> int:
        if serial_number:
            for idx in range(device_list.nDeviceNum):
                raw = ctypes.cast(
                    device_list.pDeviceInfo[idx],
                    ctypes.POINTER(self._sdk.MV_CC_DEVICE_INFO),
                ).contents
                info = self._extract_device_info(idx, raw)
                if info.serial_number == serial_number:
                    return idx
            raise MvsSdkError(f"Camera with serial number '{serial_number}' not found.")

        if device_index < 0 or device_index >= device_list.nDeviceNum:
            raise MvsSdkError(
                f"Requested device_index={device_index} out of range (detected {device_list.nDeviceNum})."
            )
        return device_index

    def _extract_device_info(self, idx: int, raw: Any) -> CameraDeviceInfo:
        if raw.nTLayerType == self._sdk.MV_USB_DEVICE:
            usb = raw.SpecialInfo.stUsb3VInfo
            return CameraDeviceInfo(
                index=idx,
                transport="USB3",
                model_name=decode_c_char_array(usb.chModelName),
                serial_number=decode_c_char_array(usb.chSerialNumber),
                user_defined_name=decode_c_char_array(usb.chUserDefinedName),
            )
        gige = raw.SpecialInfo.stGigEInfo
        return CameraDeviceInfo(
            index=idx,
            transport="GigE",
            model_name=decode_c_char_array(gige.chModelName),
            serial_number=decode_c_char_array(gige.chSerialNumber),
            user_defined_name=decode_c_char_array(gige.chUserDefinedName),
        )

    def _decode_to_bgr(
        self,
        src_ptr: Any,
        src_len: int,
        width: int,
        height: int,
        pixel_type: int,
    ) -> np.ndarray:
        """Convert Hikrobot raw frame buffer (e.g., BayerRG8) into an owned BGR8 numpy array."""
        if pixel_type == self._sdk.PixelType_Gvsp_BGR8_Packed:
            raw = np.ctypeslib.as_array(ctypes.cast(src_ptr, ctypes.POINTER(ctypes.c_ubyte)), shape=(src_len,))
            return raw[: width * height * 3].reshape((height, width, 3)).copy()

        if pixel_type == self._sdk.PixelType_Gvsp_RGB8_Packed:
            raw = np.ctypeslib.as_array(ctypes.cast(src_ptr, ctypes.POINTER(ctypes.c_ubyte)), shape=(src_len,))
            rgb = raw[: width * height * 3].reshape((height, width, 3))
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

        if pixel_type == self._sdk.PixelType_Gvsp_Mono8:
            raw = np.ctypeslib.as_array(ctypes.cast(src_ptr, ctypes.POINTER(ctypes.c_ubyte)), shape=(src_len,))
            gray = raw[: width * height].reshape((height, width))
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        # Default path (including BayerRG8 on MV-CS016-10UC): convert via Hikrobot SDK ISP
        bgr_size = width * height * 3
        if self._convert_buffer is None or self._convert_buffer_size < bgr_size:
            self._convert_buffer = (ctypes.c_ubyte * bgr_size)()
            self._convert_buffer_size = bgr_size

        st_cvt = self._sdk.MV_CC_PIXEL_CONVERT_PARAM_EX()
        ctypes.memset(ctypes.byref(st_cvt), 0, ctypes.sizeof(st_cvt))
        st_cvt.nWidth = width
        st_cvt.nHeight = height
        st_cvt.pSrcData = src_ptr
        st_cvt.nSrcDataLen = src_len
        st_cvt.enSrcPixelType = pixel_type
        st_cvt.enDstPixelType = self._sdk.PixelType_Gvsp_BGR8_Packed
        st_cvt.pDstBuffer = self._convert_buffer
        st_cvt.nDstBufferSize = self._convert_buffer_size

        ret = self._cam.MV_CC_ConvertPixelTypeEx(st_cvt)
        if ret != 0:
            # Fallback for BayerRG8 via OpenCV if SDK converter returns error
            if pixel_type == self._sdk.PixelType_Gvsp_BayerRG8:
                raw = np.ctypeslib.as_array(
                    ctypes.cast(src_ptr, ctypes.POINTER(ctypes.c_ubyte)), shape=(src_len,)
                )
                bayer = raw[: width * height].reshape((height, width))
                return cv2.cvtColor(bayer, cv2.COLOR_BayerBG2BGR)
            raise MvsSdkError(f"MV_CC_ConvertPixelTypeEx failed for pixel_type=0x{pixel_type:X}", ret)

        arr = np.ctypeslib.as_array(self._convert_buffer, shape=(self._convert_buffer_size,))
        return arr[:bgr_size].reshape((height, width, 3)).copy()

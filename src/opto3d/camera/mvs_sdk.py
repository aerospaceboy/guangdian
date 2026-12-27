"""Hikrobot MVS SDK dynamic loader and device enumeration helpers."""

from __future__ import annotations

import ctypes
import importlib
import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Iterator
from functools import lru_cache


class MvsSdkError(RuntimeError):
    """Raised when a Hikrobot MVS SDK operation fails."""

    def __init__(self, message: str, error_code: int | None = None) -> None:
        self.error_code = error_code
        if error_code is not None:
            message = f"{message} (ret=0x{error_code & 0xFFFFFFFF:08X})"
        super().__init__(message)


@dataclass(frozen=True)
class CameraDeviceInfo:
    """Metadata describing a discovered Hikrobot camera."""

    index: int
    transport: str
    model_name: str
    serial_number: str
    user_defined_name: str
    ip_address: str = ""


def resolve_mv_import_dir(configured_dir: str | Path | None = None) -> Path:
    """Locate Hikrobot's Python MvImport directory."""
    candidates: list[Path] = []
    if configured_dir:
        candidates.append(Path(configured_dir))

    env_root = os.getenv("MVCAM_COMMON_RUNENV")
    if env_root:
        candidates.append(Path(env_root) / "Samples" / "Python" / "MvImport")

    # Standard fallback installation paths on Windows
    candidates.extend(
        [
            Path(r"F:\MVS\MVS\Development\Samples\Python\MvImport"),
            Path(r"C:\Program Files (x86)\MVS\Development\Samples\Python\MvImport"),
            Path(r"C:\Program Files\MVS\Development\Samples\Python\MvImport"),
        ]
    )

    for cand in candidates:
        if (cand / "MvCameraControl_class.py").exists():
            return cand

    searched = ", ".join(str(p) for p in candidates)
    raise MvsSdkError(
        f"Cannot locate Hikrobot MvImport directory containing MvCameraControl_class.py. Searched: {searched}"
    )


@lru_cache(maxsize=1)
def _windows_runtime():
    """Register just the installed MVS runtime for this process, not the whole PATH.

    The bundled ctypes wrapper can make vendor code miss its winmode branch.
    Keep the AddDllDirectory handle alive for SDK libraries loaded on demand.
    """
    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return None
    arch = "Win64_x64" if sys.maxsize > 2**32 else "Win32_i86"
    candidates = []
    if os.getenv("OPTO3D_MVS_RUNTIME"):
        candidates.append(Path(os.environ["OPTO3D_MVS_RUNTIME"]))
    for key in ("CommonProgramFiles(x86)", "CommonProgramFiles"):
        if os.getenv(key):
            candidates.append(Path(os.environ[key]) / "MVS" / "Runtime" / arch)
    candidates.extend(
        Path(p) for p in os.getenv("PATH","").split(os.pathsep)
        if Path(p).name.lower() == arch.lower() and "mvs" in p.lower()
    )
    for path in candidates:
        if path.is_absolute() and (path/"MvCameraControl.dll").is_file():
            return os.add_dll_directory(str(path))
    return None


def load_mvs_sdk(mv_import_dir: str | Path | None = None) -> ModuleType:
    """Import and return Hikrobot's MvCameraControl_class module."""
    import_dir = resolve_mv_import_dir(mv_import_dir)
    import_dir_str = str(import_dir)
    if import_dir_str not in sys.path:
        sys.path.insert(0, import_dir_str)

    try:
        _windows_runtime()
        return importlib.import_module("MvCameraControl_class")
    except Exception as exc:
        raise MvsSdkError(f"Failed to import MvCameraControl_class from {import_dir}: {exc}") from exc


def decode_c_char_array(char_array: ctypes.Array) -> str:
    """Safely decode a null-terminated ctypes char/ubyte array."""
    raw = memoryview(char_array).tobytes()
    null_pos = raw.find(b"\x00")
    if null_pos != -1:
        raw = raw[:null_pos]
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace").strip()


@contextmanager
def sdk_session(mv_import_dir: str | Path | None = None) -> Iterator[ModuleType]:
    """Context manager that initializes and finalizes the Hikrobot MVS SDK."""
    sdk = load_mvs_sdk(mv_import_dir)
    ret = sdk.MvCamera.MV_CC_Initialize()
    if ret != 0:
        raise MvsSdkError("MV_CC_Initialize failed", ret)
    try:
        yield sdk
    finally:
        sdk.MvCamera.MV_CC_Finalize()


def format_sdk_version(version_int: int) -> str:
    """Format Hikrobot integer version (0xAABBCCDD) into dotted string."""
    major = (version_int >> 24) & 0xFF
    minor = (version_int >> 16) & 0xFF
    patch = (version_int >> 8) & 0xFF
    build = version_int & 0xFF
    return f"{major}.{minor}.{patch}.{build}"


def get_sdk_version(mv_import_dir: str | Path | None = None) -> tuple[int, str]:
    """Return the raw integer and human-readable Hikrobot MVS SDK version."""
    with sdk_session(mv_import_dir) as sdk:
        raw = int(sdk.MvCamera.MV_CC_GetSDKVersion())
        return raw, format_sdk_version(raw)


def _format_ipv4(ip_int: int) -> str:
    return ".".join(str((ip_int >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def enumerate_cameras(
    mv_import_dir: str | Path | None = None,
    include_gige: bool = True,
    include_usb: bool = True,
) -> list[CameraDeviceInfo]:
    """Enumerate currently connected Hikrobot cameras without opening them."""
    with sdk_session(mv_import_dir) as sdk:
        layer_mask = 0
        if include_usb:
            layer_mask |= sdk.MV_USB_DEVICE
        if include_gige:
            layer_mask |= sdk.MV_GIGE_DEVICE

        device_list = sdk.MV_CC_DEVICE_INFO_LIST()
        ret = sdk.MvCamera.MV_CC_EnumDevices(layer_mask, device_list)
        if ret != 0:
            raise MvsSdkError("MV_CC_EnumDevices failed", ret)

        devices: list[CameraDeviceInfo] = []
        for idx in range(device_list.nDeviceNum):
            dev_info = ctypes.cast(
                device_list.pDeviceInfo[idx],
                ctypes.POINTER(sdk.MV_CC_DEVICE_INFO),
            ).contents

            if dev_info.nTLayerType == sdk.MV_USB_DEVICE:
                info = dev_info.SpecialInfo.stUsb3VInfo
                devices.append(
                    CameraDeviceInfo(
                        index=idx,
                        transport="USB3",
                        model_name=decode_c_char_array(info.chModelName),
                        serial_number=decode_c_char_array(info.chSerialNumber),
                        user_defined_name=decode_c_char_array(info.chUserDefinedName),
                    )
                )
            elif dev_info.nTLayerType == sdk.MV_GIGE_DEVICE:
                info = dev_info.SpecialInfo.stGigEInfo
                devices.append(
                    CameraDeviceInfo(
                        index=idx,
                        transport="GigE",
                        model_name=decode_c_char_array(info.chModelName),
                        serial_number=decode_c_char_array(info.chSerialNumber),
                        user_defined_name=decode_c_char_array(info.chUserDefinedName),
                        ip_address=_format_ipv4(int(info.nCurrentIp)),
                    )
                )
        return devices

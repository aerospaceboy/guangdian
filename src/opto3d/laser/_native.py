"""Optional exact accelerator. The pure NumPy path remains the reference."""

from __future__ import annotations
import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import os
from pathlib import Path
import sys
import cv2
import numpy as np


@lru_cache(maxsize=1)
def library():
    if os.environ.get("OPTO3D_DISABLE_NATIVE") == "1":
        return None
    name = "opto3d_pixels_v5.dll" if os.name == "nt" else "libopto3d_pixels_v5.so"
    if getattr(sys, "frozen", False):
        folder = Path(sys._MEIPASS)
    else:
        folder = Path(__file__).resolve().parents[3] / "build/optics"
    path = folder / name
    if not path.is_file() and not getattr(sys, "frozen", False):
        # Developers with the E4 library can still use its unchanged pixel ABI.
        path = folder / name.replace("_v5", "_v4")
    if not path.is_file():
        return None
    try:
        lib = ct.CDLL(str(path))
        lib.opt_version.argtypes = []
        lib.opt_version.restype = ct.c_int
        version = lib.opt_version()
        if version not in (40, 41):
            return None
        lib.opt_difference.argtypes = [ct.c_void_p] * 3 + [
            ct.c_size_t,
            ct.c_float,
            ct.c_void_p,
            ct.c_void_p,
            ct.c_int,
        ]
        lib.opt_difference.restype = None
        lib.opt_sections.argtypes = [ct.c_void_p] * 3 + [
            ct.c_size_t,
            ct.c_int,
            ct.c_int,
            ct.c_int,
            ct.c_float,
            ct.c_void_p,
            ct.c_void_p,
        ]
        lib.opt_sections.restype = ct.c_int
        if hasattr(lib, "opt_components"):
            lib.opt_components.argtypes = [
                ct.c_void_p,
                ct.c_int,
                ct.c_int,
                ct.c_float,
                ct.c_int,
                ct.c_void_p,
            ]
            lib.opt_components.restype = ct.c_int
        if hasattr(lib, "opt_prepare"):
            lib.opt_prepare.argtypes = (
                [ct.c_void_p] * 3 + [ct.c_int] * 4 + [ct.c_float] + [ct.c_void_p] * 4
            )
            lib.opt_prepare.restype = ct.c_int
        if hasattr(lib, "opt_ridges"):
            lib.opt_ridges.argtypes = [ct.c_void_p] * 3 + [ct.c_int] * 3 + [ct.c_void_p] * 2
            lib.opt_ridges.restype = ct.c_int
        return lib, version
    except (OSError, AttributeError):
        return None


def backend():
    lib = library()
    return "numpy" if lib is None else ("ssse3" if lib[1] == 41 else "scalar")


def _stripe_lib(image):
    h = library()
    if (
        h
        and hasattr(h[0], "opt_components")
        and image.ndim == 2
        and image.dtype == np.float32
        and image.flags.c_contiguous
        and image.flags.aligned
        and 65536 <= image.size <= 2**24
    ):
        return h[0]


def components(image, threshold, minimum):
    lib = _stripe_lib(image)
    if (
        lib
        and type(minimum) is int
        and type(threshold) in (float, int)
        and 0 <= threshold < 256
    ):
        mask = np.zeros(image.shape, np.uint8)
        if lib.opt_components(
            image.ctypes.data,
            image.shape[1],
            image.shape[0],
            threshold,
            min(image.size + 1, max(1, minimum)),
            mask.ctypes.data,
        ):
            return mask


_WORKERS = min(6, max(1, (os.cpu_count() or 1) - 2))
_POOL = ThreadPoolExecutor(_WORKERS, thread_name_prefix="opto-pixels")


def _run_prepare(lib, images, dark, k, alpha, parts):
    h, w = dark.shape[:2]
    maps = [np.empty((h, w), np.float32) for _ in images]
    counts = np.empty((parts, len(images), 256), np.uint32)
    second = len(images) == 2
    args = (
        images[0].ctypes.data,
        images[1].ctypes.data if second else None,
        dark.ctypes.data,
        w,
        h,
    )
    outputs = (
        alpha,
        k.ctypes.data,
        maps[0].ctypes.data,
        maps[1].ctypes.data if second else None,
    )

    def process(i, owners=(images, dark, k, maps)):
        # Hold references to all arrays until every C call has completed.
        return lib.opt_prepare(
            *args, i * h // parts, (i + 1) * h // parts, *outputs, counts[i].ctypes.data
        )

    ok = [process(0)] if parts == 1 else list(_POOL.map(process, range(parts)))
    if all(ok):
        return maps, counts.sum(axis=0, dtype=np.float64)


@lru_cache(maxsize=16)
def _verified_kernel(lib, width, alpha, optimized, ipp):
    # OpenCV builds can use different accumulation orders. Probe the same
    # width, both channels, frame edges and worker seams before dispatch.
    k = cv2.getGaussianKernel(5, 1.2, cv2.CV_32F)
    dark, a, b = np.random.default_rng(457).integers(0, 256, (3, 47, width, 3), dtype=np.uint8)
    actual = _run_prepare(lib, (a, b), dark, k, alpha, 3)
    if actual is None:
        return None

    def signal(im):
        blue, green, red = cv2.split(im)
        return np.maximum(red - np.float32(alpha) * cv2.max(blue, green), 0.0)

    bg = signal(dark)
    for image, values, hist in zip((a, b), *actual):
        reference = cv2.GaussianBlur(np.maximum(signal(image) - bg, 0), (5, 5), 1.2)
        if not np.array_equal(values, reference) or not np.array_equal(
            hist, np.bincount(reference.astype(np.uint8).ravel(), minlength=256)
        ):
            return None
    return k


def prepare(images, dark, config):
    handle = library()
    if not handle or not hasattr(handle[0], "opt_prepare") or dark is None:
        return None
    alpha = config.red_dominance_alpha
    if (
        config.channel_mode != "red_dominance"
        or config.gaussian_ksize != 5
        or config.gaussian_sigma != 1.2
        or not 0 <= alpha <= 1
        or dark.ndim != 3
        or dark.shape[2] != 3
        or len(images) not in (1, 2)
        or min(dark.shape[:2]) < 256
        or max(dark.shape[:2]) > 4096
        or dark.shape[1] % 16
        or dark.size < 3 * 512 * 512
        or any(
            im.dtype != np.uint8 or im.shape != dark.shape or not im.flags.c_contiguous
            for im in (dark, *images)
        )
    ):
        return None
    lib = handle[0]
    k = _verified_kernel(lib, dark.shape[1], float(alpha), cv2.useOptimized(), _use_ipp())
    if k is not None:
        return _run_prepare(lib, images, dark, k, alpha, _WORKERS)


def _use_ipp():
    return bool(getattr(getattr(cv2, "ipp", None), "useIPP", lambda: False)())


def verified_features():
    """Probe installed binary and arithmetic, independent of current camera access."""
    handle = library()
    result = dict(base=backend(), strips=False, sparse_derivatives=False, components=False)
    if handle:
        lib = handle[0]
        modes = cv2.useOptimized(), _use_ipp()
        result.update(
            strips=hasattr(lib, "opt_prepare")
            and _verified_kernel(lib, 1440, 0.9, *modes) is not None,
            sparse_derivatives=hasattr(lib, "opt_ridges")
            and _verified_derivatives(lib, *modes) is not None,
            components=hasattr(lib, "opt_components"),
        )
    return result


def _sparse(lib, image, mask, kernels):
    n = cv2.countNonZero(mask)
    if not n or n > 262144:
        return None
    ij = np.empty((2, n), np.int32)
    out = np.empty((5, n), np.float32)
    ok = lib.opt_ridges(
        image.ctypes.data,
        mask.ctypes.data,
        kernels.ctypes.data,
        image.shape[1],
        image.shape[0],
        n,
        ij.ctypes.data,
        out.ctypes.data,
    )
    if ok:
        return (*ij, *out)


@lru_cache(maxsize=8)
def _verified_derivatives(lib, optimized, ipp):
    from .extractor import _derivatives, _ridge_bands

    k = np.stack(_derivatives(3.0))
    rng = np.random.default_rng(9314)
    # Include the four borders, SIMD tails and a different ROI alignment
    # for each 64-row band. A different OpenCV implementation is valid.
    a = rng.uniform(0, 255, (197, 211)).astype(np.float32)
    mask = (rng.uniform(size=a.shape) < 0.085).astype(np.uint8)
    mask[[0, 63, 64, 127, 128, -1], :] = 1
    mask[64:128, :29] = 0
    mask[128:192, :61] = 0
    mask[128:192, 188:] = 0
    arrays = _sparse(lib, a, mask, k)
    if arrays is None:
        return None
    expected = [np.concatenate(parts) for parts in zip(*_ridge_bands(a, mask, 3.0))]
    if all(np.array_equal(x, y) for x, y in zip(arrays, expected)):
        return k


def ridges(image, mask, sigma):
    handle = library()
    if (
        not handle
        or not hasattr(handle[0], "opt_ridges")
        or sigma != 3.0
        or image.dtype != np.float32
        or mask.dtype != np.uint8
        or image.shape != mask.shape
        or image.ndim != 2
        or min(image.shape) < 32
        or max(image.shape) > 4096
        or not (image.flags.aligned and image.flags.c_contiguous and mask.flags.c_contiguous)
    ):
        return None
    k = _verified_derivatives(handle[0], cv2.useOptimized(), _use_ipp())
    if k is not None:
        return _sparse(handle[0], image, mask, k)


def differences(images, dark, alpha, maps, *, vectorized=True):
    handle = library()
    if not handle or dark is None or len(images) not in (1, 2) or len(maps) != len(images):
        return False
    if (
        not 0 <= alpha <= 1
        or dark.ndim != 3
        or dark.shape[2] != 3
        or any(
            p.dtype != np.uint8 or p.shape != dark.shape or not p.flags.c_contiguous
            for p in (dark, *images)
        )
        or any(
            q.dtype != np.float32
            or q.shape != dark.shape[:2]
            or not (q.flags.c_contiguous and q.flags.aligned and q.flags.writeable)
            for q in maps
        )
    ):
        return False
    second = len(images) == 2
    handle[0].opt_difference(
        images[0].ctypes.data,
        images[1].ctypes.data if second else None,
        dark.ctypes.data,
        dark.size // 3,
        float(alpha),
        maps[0].ctypes.data,
        maps[1].ctypes.data if second else None,
        int(vectorized),
    )
    return True


def sections(on, dark, u, v, signs, alpha, vertical):
    handle = library()
    if (
        not handle
        or not 0 <= alpha <= 1
        or on.ndim != 3
        or on.shape[2] != 3
        or on.shape != dark.shape
        or on.dtype != np.uint8
        or dark.dtype != np.uint8
        or not on.flags.c_contiguous
        or not dark.flags.c_contiguous
    ):
        return None
    coords = np.ascontiguousarray(np.column_stack((u, v, signs)), dtype=np.int32)
    if coords.shape != (len(u), 3):
        return None
    values = np.empty((len(u), 2, 17), np.float32)
    red = np.empty(values.shape, np.uint8)
    if not handle[0].opt_sections(
        on.ctypes.data,
        dark.ctypes.data,
        coords.ctypes.data,
        len(u),
        on.shape[1],
        on.shape[0],
        int(vertical),
        float(alpha),
        values.ctypes.data,
        red.ctypes.data,
    ):
        return None
    return values, red

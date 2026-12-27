"""Optional CUDA driver binding for a small set of precompiled Opto3D kernels.

No toolkit, torch, network or runtime compiler in the measurement program.
One private context is shared under a lock; its lifetime is independent of
other GPU libraries. All data allocations are scoped to the current operation.
"""

from __future__ import annotations
import atexit
from contextlib import contextmanager
import ctypes as c
from pathlib import Path
import os
import sys
from threading import RLock

import numpy as np

P, I, U, S, D = c.c_void_p, c.c_int, c.c_uint, c.c_size_t, c.c_double
PP = c.POINTER(P)
_lock = RLock()
_driver = None
_error = None


class Unavailable(RuntimeError):
    pass


def _checked(result, func, args):
    if result:
        raise Unavailable(f"{func.__name__} returned CUDA error {result}")
    return result


def module_path():
    base = (
        Path(sys._MEIPASS)
        if getattr(sys, "frozen", False)
        else (Path(__file__).resolve().parents[3] / "build/optics")
    )
    return base / "opto3d_spatial.ptx"


class Driver:
    def __init__(self):
        module = module_path()
        if c.sizeof(P) != 8 or not module.is_file():
            raise Unavailable("No 64-bit CUDA module")
        if os.name == "nt":
            self.dll = c.WinDLL("nvcuda.dll", winmode=0x800)  # System32 only
        else:
            self.dll = c.CDLL("libcuda.so.1")

        def bind(name, *args):
            fn = getattr(self.dll, "cu" + name)
            fn.argtypes, fn.restype, fn.errcheck = args, I, _checked
            return fn

        bind("Init", U)(0)
        device = I()
        bind("DeviceGet", c.POINTER(I), I)(c.byref(device), 0)
        attr = bind("DeviceGetAttribute", c.POINTER(I), I, I)

        def attribute(k):
            number = I()
            attr(c.byref(number), k, device)
            return number.value

        if (attribute(75), attribute(76)) < (7, 5) or attribute(1) < 1024:
            raise Unavailable("Compute capability 7.5 and 1024 threads/block required")
        desc = c.create_string_buffer(256)
        bind("DeviceGetName", P, I, I)(desc, len(desc), device)
        self.name = desc.value.decode("utf8", "replace")
        self.push = bind("CtxPushCurrent_v2", P)
        self.pop = bind("CtxPopCurrent_v2", PP)
        self.destroy = bind("CtxDestroy_v2", P)
        self.reserve = bind("MemAlloc_v2", PP, S)
        self.release = bind("MemFree_v2", P)
        self.to = bind("MemcpyHtoD_v2", P, P, S)
        self.back = bind("MemcpyDtoH_v2", P, P, S)
        self.zero = bind("MemsetD32_v2", P, U, S)
        self.launch = bind("LaunchKernel", P, U, U, U, U, U, U, U, P, PP, PP)
        self.info = bind("MemGetInfo_v2", c.POINTER(S), c.POINTER(S))
        self.ctx = P()
        bind("CtxCreate_v2", PP, U, I)(c.byref(self.ctx), 2, device)
        try:
            try:
                self.module = P()
                bind("ModuleLoadData", PP, c.c_char_p)(
                    c.byref(self.module), module.read_bytes()
                )
                lookup = bind("ModuleGetFunction", PP, P, c.c_char_p)
                self.kernels = {}
                for name in (
                    "count_cells",
                    "prefix",
                    "add_blocks",
                    "order_cells",
                    "paired",
                    "conflicts",
                    "mean_eight",
                    "nearest_xy",
                ):
                    addr = P()
                    lookup(c.byref(addr), self.module, name.encode())
                    self.kernels[name] = addr
            finally:
                self.pop(c.byref(P()))
        except BaseException:
            self.close()
            raise
        atexit.register(self.close)

    def close(self):
        if self.ctx:
            self.destroy(self.ctx)
            self.ctx = P()


def get_driver():
    global _driver, _error
    with _lock:
        if _error:
            raise Unavailable(_error)
        if _driver is None:
            try:
                _driver = Driver()
            except (Unavailable, OSError, AttributeError) as err:
                _error = str(err)
                raise Unavailable(_error) from err
        return _driver


class Workspace:
    def __init__(self, api):
        self.api = api
        self.buffers = []
        self.sizes = {}

    def alloc(self, size, *, zero=False):
        if size <= 0 or size > 512 * 1024**2:
            raise Unavailable("Invalid CUDA buffer size")
        ptr = P()
        self.api.reserve(c.byref(ptr), size)
        self.buffers.append(ptr)
        self.sizes[ptr.value] = size
        if zero:
            self.api.zero(ptr, 0, size // 4)
        return ptr

    def upload(self, data):
        ptr = self.alloc(data.nbytes)
        self.copy(ptr, data)
        return ptr

    def copy(self, ptr, data):
        if not data.flags.c_contiguous or data.nbytes > self.sizes.get(ptr.value, -1):
            raise ValueError("Invalid GPU upload layout or buffer size")
        self.api.to(ptr, data.ctypes.data, data.nbytes)

    def pull(self, ptr, size, dtype):
        if size < 0 or size * np.dtype(dtype).itemsize > self.sizes.get(ptr.value, -1):
            raise ValueError("Invalid GPU readback size")
        data = np.empty(size, dtype)
        self.api.back(data.ctypes.data, ptr, data.nbytes)
        return data

    def call(self, name, n, *params, block=128):
        args = [
            x if isinstance(x, P) else D(x) if isinstance(x, float) else I(x) for x in params
        ]
        values = (P * len(args))(*(c.addressof(a) for a in args))
        self.api.launch(
            self.api.kernels[name],
            (n + block - 1) // block,
            1,
            1,
            block,
            1,
            1,
            0,
            None,
            values,
            None,
        )


@contextmanager
def workspace(required):
    with _lock:
        api = get_driver()
        api.push(api.ctx)
        w = Workspace(api)
        try:
            free, total = S(), S()
            api.info(c.byref(free), c.byref(total))
            if free.value < required + 256 * 1024**2:
                raise Unavailable("Insufficient free GPU memory")
            yield w
        finally:
            try:
                failed = None
                for ptr in reversed(w.buffers):
                    try:
                        api.release(ptr)
                    except Unavailable as exc:
                        failed = exc
                if failed is not None and sys.exc_info()[0] is None:
                    raise failed
            finally:
                api.pop(c.byref(P()))

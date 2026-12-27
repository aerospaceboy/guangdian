"""Compile Opto3D kernels to PTX offline. Only the build machine needs NVRTC."""

from __future__ import annotations

import argparse
import ctypes as ct
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
PTX = "opto3d_spatial_v6.ptx"


def nvrtc():
    explicit = os.getenv("OPTO3D_NVRTC")
    if explicit:
        return Path(explicit).resolve(strict=True)
    candidates = [
        Path(sys.prefix) / "Lib/site-packages/torch/lib",
        Path(sys.prefix) / "Lib/site-packages/nvidia/cuda_nvrtc/bin",
        Path(sys.prefix) / "Library/bin",
    ]
    if os.getenv("CUDA_PATH"):
        candidates.append(Path(os.environ["CUDA_PATH"]) / "bin")
    for base in candidates:
        for path in sorted(base.glob("nvrtc64_*.dll"), reverse=True):
            if path.stem.endswith(".alt"):
                continue
            return path
    raise FileNotFoundError("Set OPTO3D_NVRTC to the full path of the NVRTC library")


def compile_ptx(source: bytes, path: Path) -> bytes:
    # NVRTC's builtins are resolved from its own directory on Windows.
    if os.name == "nt":
        with os.add_dll_directory(str(path.parent)):
            lib = ct.WinDLL(str(path))
            major, minor = ct.c_int(), ct.c_int()
            if lib.nvrtcVersion(ct.byref(major), ct.byref(minor)) != 0:
                raise RuntimeError("Cannot query NVRTC version")
            extra = path.with_name(f"nvrtc-builtins64_{major.value}{minor.value}.dll")
            if extra.is_file():
                lib._builtins = ct.WinDLL(str(extra))
            return _compile(lib, source)
    return _compile(ct.CDLL(str(path)), source)


def _compile(lib, source):
    p, s, i = ct.c_void_p, ct.c_char_p, ct.c_int

    def bind(fn, *args):
        func = getattr(lib, "nvrtc" + fn)
        func.argtypes = args
        func.restype = i
        return func

    def check(status):
        if status:
            raise RuntimeError(f"NVRTC failure {status}")

    prog = p()

    def retrieve(key):
        size = ct.c_size_t()
        check(bind("Get" + key + "Size", p, ct.POINTER(ct.c_size_t))(prog, ct.byref(size)))
        buf = ct.create_string_buffer(size.value)
        check(bind("Get" + key, p, p)(prog, buf))
        return buf.value

    check(
        bind("CreateProgram", ct.POINTER(p), s, s, i, p, p)(
            ct.byref(prog), source, b"spatial.cu", 0, None, None
        )
    )
    try:
        # Preserve binary64 multiply/add ordering at hard distance boundaries.
        options = (s * 3)(b"--gpu-architecture=compute_75", b"--std=c++14", b"--fmad=false")
        rc = bind("CompileProgram", p, i, ct.POINTER(s))(prog, len(options), options)
        if rc:
            raise RuntimeError(retrieve("ProgramLog").decode("utf8", errors="replace"))
        return retrieve("PTX")
    finally:
        check(bind("DestroyProgram", ct.POINTER(p))(ct.byref(prog)))


def build(output=None):
    folder = Path(output) if output else ROOT / "build/optics"
    folder.mkdir(exist_ok=True, parents=True)
    code = compile_ptx((ROOT / "native/spatial.cu").read_bytes(), nvrtc())
    if any(
        b".entry " + name not in code for name in (b"nearest_xy", b"mean_eight", b"sample_grid")
    ):
        raise RuntimeError("Missing spatial kernels")
    with NamedTemporaryFile(dir=folder, delete=False) as f:
        tmp = Path(f.name)
        f.write(code)
    try:
        tmp.replace(folder / PTX)
    finally:
        tmp.unlink(missing_ok=True)
    return folder / PTX


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path)
    print(build(cli.parse_args().output))

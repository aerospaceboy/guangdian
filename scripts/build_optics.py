"""Build the optional PC-only E6 image and geometry kernels."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import shutil
import os

ROOT = Path(__file__).resolve().parents[1]
NAME = "opto3d_pixels_v6.dll" if os.name == "nt" else "libopto3d_pixels_v6.so"


def build(output=None):
    source = ROOT / "native/optics.c"
    output = Path(output) if output else ROOT / "build/optics"
    output.mkdir(parents=True, exist_ok=True)
    flags = [
        "-std=c11",
        "-O3",
        "-fno-strict-aliasing",
        "-ffp-contract=off",
        "-fno-fast-math",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-shared",
        "-fPIC",
    ]
    if os.name == "nt":
        flags += ["-static-libgcc", "-Wl,--no-insert-timestamp"]
    with TemporaryDirectory(prefix="pixels_") as tmp:
        sources = [
            source,
            source.with_name("stripes.c"),
            source.with_name("sensor.c"),
            source.with_name("ridges.c"),
            source.with_name("metrics.c"),
            source.with_name("echo.c"),
        ]
        for src in sources:
            shutil.copyfile(src, Path(tmp) / src.name)
        subprocess.run(
            ["gcc", *flags, *(s.name for s in sources), "-o", NAME], cwd=tmp, check=True
        )
        staged = output / (NAME + ".new")
        shutil.copyfile(Path(tmp) / NAME, staged)
        staged.replace(output / NAME)
    return output / NAME


if __name__ == "__main__":
    print(build())

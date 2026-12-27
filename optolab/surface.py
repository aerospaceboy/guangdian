"""Self-contained WebGL/2D inspection of the measured support, without interpolation."""

import base64
import json
import sys
import zlib

import numpy as np

from . import ROOT


def template_file():
    if getattr(sys, "frozen", False):
        return ROOT / "surface-template.html"
    return ROOT / "build/lab1/surface-template.html"


def write_surface(
    folder,
    first,
    second,
    domain_second,
    *,
    title,
    simulated,
    volumes,
    limit=0.2,
    precision=False,
    single=False
):
    """Full double-precision heights. Crop only the viewing window, never the stored data."""
    template = template_file()
    if not template.is_file():
        # A source checkout without the optional bundled renderer still
        # provides all numerical data and a printable HTML summary.
        return False
    if first.z.shape != second.shape or domain_second.shape != first.z.shape:
        raise ValueError("三维预览的高度和测量域不匹配")
    active = (first.z > 0.4) | (second > 0.4)
    j = np.flatnonzero(active.any(1))
    i = np.flatnonzero(active.any(0))
    if not len(i) or not len(j):
        return False
    margin = max(2, round(4 / first.pitch))
    left = max(0, int(i[0]) - margin)
    right = min(len(first.x), int(i[-1]) + margin + 1)
    low = max(0, int(j[0]) - margin)
    high = min(len(first.y), int(j[-1]) + margin + 1)
    region = np.s_[low:high, left:right]

    def encode(z, domain):
        layer = np.array(z[region], dtype="<f8", copy=True, order="C")
        layer[np.isnan(layer)] = -1.0
        layer[~domain[region]] = -2.0
        return base64.b64encode(zlib.compress(layer.tobytes(), 4)).decode("ascii")

    bounds = first.z[region]
    data = dict(
        title=title,
        simulated=bool(simulated),
        volumes=volumes,
        pitch=float(first.pitch),
        x=float(first.x[left]),
        y=float(first.y[low]),
        w=right - left,
        h=high - low,
        limit=float(limit),
        peak=float(max(np.nanmax(bounds), np.nanmax(second[region]))),
        precision=bool(precision),
        single=bool(single),
        a=encode(first.z, first.domain),
        b=None if single else encode(second, domain_second),
    )
    raw = (
        json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
    )
    html = template.read_text("utf8")
    if html.count("__SURFACE_DATA__") != 1:
        raise ValueError("三维页面模板版本不匹配")
    with (folder / "三维复核.html").open("x", encoding="utf8", newline="\n") as f:
        f.write(html.replace("__SURFACE_DATA__", raw))
    return True

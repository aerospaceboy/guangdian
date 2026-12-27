"""Subpixel checks for image-to-metric reconstruction.

A truncated stripe can turn the Hessian normal towards the contour. At
well-constrained straight ends, localize the measured half-intensity crossing
along the local tangent. Otherwise use a transverse photometric fit only when
it has a clear single maximum. The public Steger results are never mutated.
"""

from __future__ import annotations
import numpy as np
import cv2
from . import _native
from .extractor import LaserExtractionConfig, LaserExtractionResult


def _segments(p):
    # Compact occupancy raster, not a contour of a fully thresholded blob.
    # Dilating just the measured seed centers connects short gaps in the
    # sampling lattice, without merging parallel ridges several pixels apart.
    uv = np.rint(p).astype(np.int32)
    lo = uv.min(0)
    a = uv - lo
    w, h = a.max(0) + 1
    raster = np.zeros((h, w), np.uint8)
    u, v = a.T
    raster[v, u] = 1
    mask = cv2.dilate(raster, np.ones((3, 3), np.uint8))
    count, labels = cv2.connectedComponents(mask)
    if count <= 2:
        return [np.arange(len(p))]
    ids = labels[v, u]
    order = np.argsort(ids, kind="stable")
    return [s for s in np.split(order, np.flatnonzero(np.diff(ids[order])) + 1) if len(s) >= 14]


def _axis(points):
    center = points.mean(0)
    cov = (points - center).T @ (points - center)
    phi = 0.5 * np.arctan2(2 * cov[0, 1], cov[0, 0] - cov[1, 1])
    return np.array([np.cos(phi), np.sin(phi)])


def _straight_ends(p, diff, threshold, clipped):
    """Project only the terminal strip onto its supported interior tangent.

    The half-intensity must be measured in the image with a single downward
    crossing. No extension across missing data or multiple specular peaks.
    """
    out = p.copy()
    verified = np.zeros(len(p), bool)
    keep = np.ones(len(p), bool)
    for ids in _segments(p):
        q = p[ids]
        if len(q) < 14:
            continue
        approx = _axis(q)
        t0 = q @ approx
        if np.ptp(t0) < 20:
            continue
        for sign in (1, -1):
            t = t0 * sign
            inside = t.max() - t
            support = (inside > 5.5) & (inside < 19)
            if support.sum() < 6:
                continue
            stable = q[support]
            tangent = _axis(stable)
            if tangent @ approx * sign < 0:
                tangent = -tangent
            normal = np.array([-tangent[1], tangent[0]])
            if (tangent @ approx) * sign < 0.6:
                continue
            anchor = stable.mean(0)
            delta = q - anchor
            tc = delta @ tangent
            offset = delta @ normal
            # A tenth of a pixel is comparable to the measured camera residual.
            if np.max(abs(offset[support])) > 0.10:
                continue
            local = inside < 9.0
            if clipped[ids[local | support]].any():
                continue
            guess = tc[local].max()
            if np.max(abs(offset[local])) > 2:
                continue
            scan = np.arange(-15, 7, 0.125)
            xy = anchor + (guess + scan[:, None]) * tangent
            if np.any(xy < 1) or np.any(xy > [diff.shape[1] - 2, diff.shape[0] - 2]):
                continue
            h = cv2.remap(diff, xy[:, None, :].astype("f"), None, cv2.INTER_LINEAR).ravel()
            plateau = h[24:60]
            level = np.median(plateau)
            if np.ptp(plateau) > 0.35 * level:
                continue
            if level < max(28.0, threshold * 1.3) or h[-8:].mean() > 0.37 * level:
                continue
            half = level * 0.5
            cross = np.flatnonzero((h[:-1] >= half) & (h[1:] < half))
            if len(cross) != 1:
                continue
            j = cross[0]
            edge = guess + scan[j] + (h[j] - half) / (h[j] - h[j + 1]) * 0.125
            if abs(edge - guess) > 4:
                continue
            selected = local & (tc >= edge - 6.5)
            if not selected.any():
                continue
            last = np.flatnonzero(selected)[np.argmin(abs(tc[selected] - edge))]
            if abs(tc[last] - edge) > 1.2:
                continue
            taken = selected & (tc >= edge)
            keep[ids[taken]] = False
            keep[ids[last]] = True
            out[ids[selected]] = anchor + tc[selected, None] * tangent
            out[ids[last]] = anchor + edge * tangent
            verified[ids[local]] = True
    return out, keep, verified


def _samples(image, x, y, cfg):
    data = image[y, x]
    if image.ndim == 2:
        return data.astype(np.float32), data
    r = data[..., 2]
    if cfg.channel_mode == "red_channel":
        return r.astype(np.float32), r
    rest = np.maximum(data[..., 0], data[..., 1])
    return np.clip(r - np.float32(cfg.red_dominance_alpha) * rest, 0, 255), r


def _peaks(signal, red):
    """Fit log intensity = a + b*t + c*(t²-4), t=-3..3, about a nearby peak.

    These three columns are orthogonal with squared norms 7, 28 and 84.
    Peak residuals, concavity, width and clipping gate the estimated displacement.
    """
    peaks = signal[..., 4:13].argmax(-1) + 4
    t = np.arange(-3, 4)
    section = peaks[..., None] + t
    strip = np.take_along_axis(signal, section, axis=-1)
    clipped = (np.take_along_axis(red, section, axis=-1) >= 250).any(axis=-1)
    log = np.log(np.maximum(1, strip))
    x = t.astype(np.float32)
    quad = x * x - 4
    b = (log @ x) / 28
    c = (log @ quad) / 84
    center = b / np.maximum(0.002, -2 * c)
    residual = log - log.mean(-1, keepdims=True) - b[..., None] * x - c[..., None] * quad
    error2 = np.einsum("...i,...i->...", residual, residual) / 7
    # At least one background shoulder is required on both sides. Another
    # strong maximum or a flat-topped exposure makes relocation ambiguous.
    maxval = strip.max(-1)
    definite = (
        (strip.min(-1) > 10)
        & (maxval > 30)
        & (~clipped)
        & (error2 < 0.032**2)
        & (c < -0.012)
        & (c > -0.5)
        & (np.abs(center) < 0.90)
        & (signal[..., 0] < maxval * 0.75)
        & (signal[..., -1] < maxval * 0.75)
    )
    return peaks - 8 + center, definite


def refine_profile_pixels(on, dark, ridge: LaserExtractionResult, cfg: LaserExtractionConfig):
    """Refine only supported all-ridge seeds. Return original measurements elsewhere."""
    points = ridge.points_xy
    if (
        not 0 < len(points) <= 16384
        or cfg.method != "steger"
        or cfg.scan_axis != "all_ridge"
        or on.dtype != np.uint8
        or dark.dtype != np.uint8
    ):
        return points
    # The fixed rig uses the sensor's columns. For near-vertical stripes use
    # the transposed sensor instead. Pick one basis per profile, not per pixel.
    width, height = np.ptp(points, axis=0)
    vertical = height > 2 * width
    q = points[:, ::-1] if vertical else points
    x0, y0 = np.rint(points).astype(np.intp).T
    x0 = np.clip(x0, 0, on.shape[1] - 1)
    y0 = np.clip(y0, 0, on.shape[0] - 1)
    clipped = (on[y0, x0, 2] if on.ndim == 3 else on[y0, x0]) >= 250
    result, keep, verified = _straight_ends(points, ridge.diff_map, ridge.threshold_used, clipped)
    u, v = np.rint(q).astype(np.intp).T
    h, w = on.shape[:2][::-1] if vertical else on.shape[:2]
    inside = (~verified) & (u >= 1) & (u < w - 1) & (v >= 8) & (v < h - 8)
    if not inside.any():
        return result[keep]
    ids = np.flatnonzero(inside)
    u, v = u[ids], v[ids]
    dx, dy = q[ids, 0] - u, q[ids, 1] - v
    signs = np.where(dx < 0, -1, 1)
    samples = (
        _native.sections(on, dark, u, v, signs, cfg.red_dominance_alpha, vertical)
        if cfg.channel_mode == "red_dominance"
        else None
    )
    if samples is None:
        xs = np.stack((u, u + signs), axis=1)[..., None]
        ys = v[:, None, None] + np.arange(-8, 9)
        if vertical:
            xs, ys = ys, xs
        light, red = _samples(on, xs, ys, cfg)
        background, _ = _samples(dark, xs, ys, cfg)
        raw = light - background
    else:
        raw, red = samples
    peaks, ok = _peaks(raw, red)
    a, b = peaks.T
    # Re-evaluate on the same curve only, never bridge a step or a second peak.
    pair = ok[:, 1] & (np.abs(a - b) < 2.0)
    px = np.where(pair, dx, 0.0)
    py = a + (b - a) * np.abs(px)
    adjust = ok[:, 0] & (np.abs(py - dy) > 0.08) & (np.abs(py - dy) <= 4.25)
    output = result[:, ::-1] if vertical else result
    output[ids[adjust], 0] = u[adjust] + px[adjust]
    output[ids[adjust], 1] = v[adjust] + py[adjust]
    # Smoothing can create an above-threshold response in a wholly dark
    # column. Reject only when the raw neighborhood lacks supporting light.
    keep[ids] = raw[:, 0, 4:13].max(axis=1) >= max(3.0, 0.32 * ridge.threshold_used)
    out = output[keep]
    return out[:, ::-1].copy() if vertical else out

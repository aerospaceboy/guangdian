"""Photometric end correction for well-supported, curved profile termini."""

from __future__ import annotations
import cv2
import numpy as np
from opto3d.laser import metric


def _end(q, approx, side, diff, threshold, saturated, on, dark, cfg):
    signed = q @ approx * side
    proximity = signed.max() - signed
    inside = (proximity >= 4.0) & (proximity <= 22.0)
    if inside.sum() < 10 or saturated[proximity < 22.0].any():
        return None
    support = q[inside]
    direction = metric._axis(support)
    if direction @ approx * side < 0:
        direction = -direction
    if direction @ approx * side < 0.52:
        return None
    n = np.array([-direction[1], direction[0]])
    a = support.mean(0)
    u = (q - a) @ direction
    v = (q - a) @ n
    tip = u[proximity < 6.0].max()
    t = u - tip
    inner = (t < -3.5) & (t > -22) & (proximity < 27)
    if np.count_nonzero(inner) < 10 or np.ptp(t[inner]) < 11:
        return None

    # Scale the design matrix to make extrapolation errors measurable.
    def basis(x):
        x = (x + 12.0) / 9.0
        return np.column_stack((1.0 + x * 0, x, x * x))

    model = basis(t[inner])
    coeff, _, rank, singular = np.linalg.lstsq(model, v[inner], rcond=None)
    residual = v[inner] - model @ coeff
    if (
        rank != 3
        or singular[0] > 100 * singular[-1]
        or abs(coeff[2]) > 1.8
        or np.max(abs(residual)) > 0.35
        or np.sqrt(np.mean(residual**2)) > 0.11
    ):
        return None
    # Require measurable curvature in excess of the straight-end fit
    # tolerance and the statistical error of the quadratic coefficient.
    covariance = np.linalg.inv(model.T @ model)
    sigma2 = float(residual @ residual) / (len(residual) - 3)
    if abs(coeff[2]) <= max(0.10, 3 * np.sqrt(sigma2 * covariance[2, 2])):
        return None
    # Evaluate the local centre along the fitted curve. Do not extend
    # through an unmeasured edge, a clipped region or a second maximum.
    x = np.arange(-15.0, 7.01, 0.125)
    track = a + (tip + x[:, None]) * direction + (basis(x) @ coeff)[:, None] * n
    if track.min() < 1 or (track > [diff.shape[1] - 2, diff.shape[0] - 2]).any():
        return None
    h = cv2.remap(diff, track[:, None, :].astype("f"), None, cv2.INTER_LINEAR).ravel()
    plateau = h[16:64]
    level = np.median(plateau)
    if (
        level < max(threshold * 1.3, 24.0)
        or np.ptp(plateau) > 0.35 * level
        or h[-8:].mean() > 0.30 * level
    ):
        return None
    half = 0.5 * level
    cross = np.flatnonzero((h[1:] < half) & (h[:-1] >= half))
    if len(cross) != 1:
        return None
    # Both shoulders of the transition must be seen. Very steep edges
    # rely on the existing pixel-domain estimate. Reject non-monotone tails.
    j = cross[0]
    band = np.flatnonzero((h > 0.2 * level) & (h < 0.8 * level))
    if (
        len(band) * 0.125 < 3.0
        or np.ptp(band) + 1 != len(band)
        or np.max(np.diff(h[band])) > 0.025 * level
    ):
        return None
    edge = float(x[j] + 0.125 * (h[j] - half) / (h[j] - h[j + 1]))
    if abs(edge) > 3.75 or abs(edge) < 0.18:
        return None
    # Require a resolved fall-off in the original sensor samples too.
    # Preprocessing alone can otherwise create a false transition on an
    # abrupt column edge. Repeated interpolants are not independent evidence.
    raw = np.floor(track + 0.5).astype(np.int32)
    actual, red = metric._samples(on, raw[:, 0], raw[:, 1], cfg)
    background, _ = metric._samples(dark, raw[:, 0], raw[:, 1], cfg)
    strength = actual - background
    high = float(np.median(strength[16:64]))
    middle = (abs(x - edge) < 4.0) & (strength >= 0.16 * high) & (strength <= 0.84 * high)
    if (
        high < 30
        or red.max() >= 250
        or np.max(strength[-8:]) > 0.35 * high
        or len(np.unique(raw[middle], axis=0)) < 2
    ):
        return None
    nearest = (t > edge - 4.5) & (proximity < 8)
    if (
        not nearest.any()
        or np.max(abs(v[nearest] - basis(t[nearest]) @ coeff)) > 1.65
        or np.min(abs(t[nearest] - edge)) > 1.2
    ):
        return None
    keep = int(np.flatnonzero(nearest)[np.argmin(abs(t[nearest] - edge))])
    corrected = a + (tip + edge) * direction + float((basis(np.array([edge])) @ coeff)[0]) * n
    return keep, corrected, np.flatnonzero(nearest & (t >= edge)), edge


def refine(on, dark, ridge, cfg, *, trace=None, baseline=None):
    p = metric.refine_profile_pixels(on, dark, ridge, cfg) if baseline is None else baseline
    if cfg.scan_axis != "all_ridge" or cfg.method != "steger" or len(p) < 22 or len(p) > 16384:
        return p
    x, y = np.rint(p).astype(np.intp).T
    red = on if on.ndim == 2 else on[:, :, 2]
    clipped = red[np.clip(y, 0, on.shape[0] - 1), np.clip(x, 0, on.shape[1] - 1)] >= 250
    out = p.copy()
    keep = np.ones(len(p), bool)
    for ids in metric._segments(p):
        q = p[ids]
        if len(q) < 26:
            continue
        approx = metric._axis(q)
        if np.ptp(q @ approx) < 35:
            continue
        for side in (-1, 1):
            trial = _end(
                q, approx, side, ridge.diff_map, ridge.threshold_used, clipped[ids], on, dark, cfg
            )
            if trial is None:
                continue
            j, corrected, drop, dist = trial
            keep[ids[drop]] = False
            keep[ids[j]] = True
            out[ids[j]] = corrected
            if trace is not None:
                trace.append(dist)
    return out[keep]

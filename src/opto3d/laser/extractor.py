"""Laser ON/OFF differential imaging and subpixel centerline extraction (Stage 1)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter
from . import _native


@dataclass
class LaserExtractionConfig:
    """Configuration for Stage 1 laser differential & centerline extraction."""

    channel_mode: str = "red_dominance"  # "red_channel" or "red_dominance"
    red_dominance_alpha: float = 0.5
    gaussian_ksize: int = 5
    gaussian_sigma: float = 1.2
    min_abs_threshold: float = 20.0
    use_otsu: bool = True
    otsu_scale: float = 0.8
    min_component_area: int = 15
    scan_axis: str = (
        "horizontal_scan"  # "horizontal_scan" (vertical line) or "vertical_scan" (horizontal line)
    )
    method: str = "steger"  # "steger" or "centroid"
    steger_sigma: float = 1.8
    steger_min_response: float = 2.0
    centroid_half_window: int = 5
    min_peak_intensity: float = 25.0

    @classmethod
    def from_dict(cls, cfg: dict[str, Any]) -> "LaserExtractionConfig":
        prep = cfg.get("preprocessing", {})
        thresh = cfg.get("threshold", {})
        ext = cfg.get("extraction", {})
        return cls(
            channel_mode=str(prep.get("channel_mode", cls.channel_mode)),
            red_dominance_alpha=float(
                prep.get("red_dominance_alpha", cls.red_dominance_alpha)
            ),
            gaussian_ksize=int(prep.get("gaussian_ksize", cls.gaussian_ksize)),
            gaussian_sigma=float(prep.get("gaussian_sigma", cls.gaussian_sigma)),
            min_abs_threshold=float(
                thresh.get("min_abs_threshold", cls.min_abs_threshold)
            ),
            use_otsu=bool(thresh.get("use_otsu", cls.use_otsu)),
            otsu_scale=float(thresh.get("otsu_scale", cls.otsu_scale)),
            min_component_area=int(
                thresh.get("min_component_area", cls.min_component_area)
            ),
            scan_axis=str(ext.get("scan_axis", cls.scan_axis)),
            method=str(ext.get("method", cls.method)),
            steger_sigma=float(ext.get("steger_sigma", cls.steger_sigma)),
            steger_min_response=float(
                ext.get("steger_min_response", cls.steger_min_response)
            ),
            centroid_half_window=int(
                ext.get("centroid_half_window", cls.centroid_half_window)
            ),
            min_peak_intensity=float(
                ext.get("min_peak_intensity", cls.min_peak_intensity)
            ),
        )


@dataclass
class LaserExtractionResult:
    """Outputs of the Stage 1 laser differential and centerline extraction pipeline."""

    diff_map: np.ndarray  # float32 (H, W), >= 0
    mask: np.ndarray  # uint8 (H, W), 0 or 255
    points_xy: np.ndarray  # float64 (N, 2), subpixel (x, y) coordinates
    intensities: np.ndarray  # float64 (N,), signal strength at each extracted point
    threshold_used: float
    method: str


def _extract_red_signal(
    image_bgr: np.ndarray, channel_mode: str, alpha: float
) -> np.ndarray:
    """Extract red-laser response map from a BGR or grayscale image."""
    if image_bgr.ndim == 2:
        return image_bgr.astype(np.float32)

    if image_bgr.dtype == np.uint8:
        b, g, r = cv2.split(image_bgr)
        if channel_mode == "red_channel":
            return r.astype(np.float32)
        if channel_mode == "red_dominance":
            bg = cv2.max(g, b).astype(np.float32)
            bg *= np.float32(alpha)
            np.subtract(r, bg, out=bg)
            return np.clip(bg, 0, 255, out=bg)

    b = image_bgr[:, :, 0].astype(np.float32)
    g = image_bgr[:, :, 1].astype(np.float32)
    r = image_bgr[:, :, 2].astype(np.float32)

    if channel_mode == "red_channel":
        return r
    if channel_mode == "red_dominance":
        return np.clip(r - alpha * np.maximum(g, b), 0.0, 255.0)
    raise ValueError(f"Unsupported channel_mode: {channel_mode}")


def compute_laser_differential(
    laser_on_bgr: np.ndarray,
    laser_off_bgr: np.ndarray | None,
    config: LaserExtractionConfig,
) -> np.ndarray:
    """Compute background-suppressed laser response via ON-OFF differential and Gaussian smoothing."""
    return _differences((laser_on_bgr,), laser_off_bgr, config)[0]


def _differences(images, dark, config):
    """Compute independent ON−OFF responses, sharing only the dark signal.

    Short row blocks keep the BGR split and temporary float channels in cache.
    Smoothing and threshold selection still see the entire sensor frame.
    """
    shape = images[0].shape
    if any(im.shape != shape for im in images) or (
        dark is not None and dark.shape != shape
    ):
        raise ValueError("Image shape mismatch between laser frames and background.")
    if (
        len(shape) not in (2, 3)
        or (len(shape) == 3 and shape[2] != 3)
        or min(shape) == 0
    ):
        raise ValueError("Expected nonempty grayscale or BGR images")
    maps = [np.empty(shape[:2], np.float32) for _ in images]
    mode, alpha = config.channel_mode, config.red_dominance_alpha
    fast = (
        len(shape) == 3
        and mode == "red_dominance"
        and 0 <= alpha <= 1
        and all(im.dtype == np.uint8 for im in (*images, dark) if im is not None)
    )
    accelerated = fast and _native.differences(images, dark, alpha, maps)
    if fast and not accelerated:
        # For 8-bit samples and alpha >= 0 the signal never exceeds 255.
        def signal(im, dst):
            b, g, r = cv2.split(im)
            np.multiply(cv2.max(b, g), np.float32(alpha), out=dst)
            np.subtract(r, dst, out=dst)
            np.maximum(dst, 0, out=dst)

        rows = max(1, 65536 // shape[1])
        bg = np.empty((min(rows, shape[0]), shape[1]), np.float32)
        for y in range(0, shape[0], rows):
            sl = slice(y, y + rows)
            if dark is not None:
                signal(dark[sl], bg[: len(dark[sl])])
            for im, out in zip(images, maps):
                dst = out[sl]
                signal(im[sl], dst)
                if dark is not None:
                    dst -= bg[: len(dst)]
                    np.maximum(dst, 0, out=dst)
    elif not accelerated:
        bg = None if dark is None else _extract_red_signal(dark, mode, alpha)
        for im, dst in zip(images, maps):
            dst[:] = _extract_red_signal(im, mode, alpha)
            if bg is not None:
                dst -= bg
                np.clip(dst, 0, 255, out=dst)
    ksize = config.gaussian_ksize
    if ksize >= 3:
        if ksize % 2 == 0:
            ksize += 1
        for dst in maps:
            cv2.GaussianBlur(dst, (ksize, ksize), config.gaussian_sigma, dst=dst)
    return maps


def _otsu_level(diff_map, hist=None):
    """Use the whole sensor histogram, with the original OpenCV tie break.

    In [0,256) bins of unit width match truncation to uint8. Sums and first
    moments are exact here. A near tie is intentionally decided by OpenCV.
    """
    total = diff_map.size
    if diff_map.dtype == np.float32 and 65536 <= total <= 2**24:
        if hist is None:
            hist = cv2.calcHist([diff_map], [0], None, [256], [0, 256]).ravel().astype(np.float64)
        if hist.sum() == total:
            levels = np.flatnonzero(hist)
            if 1 < len(levels):
                mass = np.cumsum(hist[levels])
                first = np.cumsum(levels * hist[levels])
                lo = mass[:-1]
                hi = total - lo
                # OpenCV ignores vanishing probabilities. Do not substitute
                # our own convention for sparse degeneracies or equal maxima.
                if min(lo[0], hi[-1]) > total * np.finfo(np.float32).eps:
                    score = (first[-1] * lo - total * first[:-1]) ** 2 / (lo * hi)
                    best = int(np.argmax(score))
                    top = score[best]
                    score[best] = -1
                    if score.max() < top * (1 - 1e-9):
                        return float(levels[best])
    flags = cv2.THRESH_BINARY | cv2.THRESH_OTSU | getattr(cv2, "THRESH_DRYRUN", 0)
    return float(cv2.threshold(diff_map.astype(np.uint8), 0, 255, flags)[0])


def _build_adaptive_mask(
    diff_map: np.ndarray, config: LaserExtractionConfig, hist=None
) -> tuple[np.ndarray, float]:
    """Build a denoised binary ROI mask of the laser stripe."""
    if hist is None or not np.any(hist[int(np.clip(np.ceil(config.min_abs_threshold),0,256)):]):
        max_val = float(np.max(diff_map)) if diff_map.size > 0 else 0.0
    else:
        max_val = config.min_abs_threshold
    if max_val < config.min_abs_threshold:
        return np.zeros(diff_map.shape, dtype=np.uint8), config.min_abs_threshold

    threshold = config.min_abs_threshold
    if config.use_otsu:
        otsu_val = _otsu_level(diff_map, hist)
        threshold = max(config.min_abs_threshold, float(otsu_val) * config.otsu_scale)

    sparse = _native.components(diff_map, threshold, config.min_component_area)
    if sparse is not None:
        return sparse, float(threshold)
    raw_mask = np.greater_equal(diff_map, threshold).view(np.uint8)
    raw_mask *= 255

    # Remove tiny isolated salt-and-pepper blobs
    if config.min_component_area > 1:
        x0, y0, width, height = cv2.boundingRect(raw_mask)
        if not width:
            return raw_mask, float(threshold)
        roi = raw_mask[y0 : y0 + height, x0 : x0 + width]
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
            roi, connectivity=8
        )
        if num_labels > 1:
            invalid = (
                np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] < config.min_component_area)
                + 1
            )
            if len(invalid) > 128:
                keep = np.full(num_labels, 255, dtype=np.uint8)
                keep[0] = 0
                keep[invalid] = 0
                roi[:] = keep[labels]
            else:
                for idx in invalid:
                    x, y, w, h = stats[idx, :4]
                    roi[y : y + h, x : x + w][labels[y : y + h, x : x + w] == idx] = 0

    return raw_mask, float(threshold)


def _extract_centroid(
    diff_map: np.ndarray,
    mask: np.ndarray,
    config: LaserExtractionConfig,
) -> tuple[np.ndarray, np.ndarray]:
    """Subpixel gray-centroid centerline extraction along each scanline."""
    work_diff = diff_map if config.scan_axis == "horizontal_scan" else diff_map.T
    work_mask = mask if config.scan_axis == "horizontal_scan" else mask.T

    height, width = work_diff.shape
    half_w = max(1, int(config.centroid_half_window))
    pts: list[tuple[float, float]] = []
    strengths: list[float] = []

    for row in range(height):
        valid_cols = np.flatnonzero(work_mask[row])
        if valid_cols.size == 0:
            continue
        row_vals = work_diff[row]
        peak_col = int(valid_cols[int(np.argmax(row_vals[valid_cols]))])
        peak_val = float(row_vals[peak_col])
        if peak_val < config.min_peak_intensity:
            continue

        c0 = max(0, peak_col - half_w)
        c1 = min(width, peak_col + half_w + 1)
        weights = row_vals[c0:c1].astype(np.float64)
        total = float(np.sum(weights))
        if total <= 1e-9:
            continue

        coords = np.arange(c0, c1, dtype=np.float64)
        center = float(np.sum(coords * weights) / total)
        if config.scan_axis == "horizontal_scan":
            pts.append((center, float(row)))
        else:
            pts.append((float(row), center))
        strengths.append(peak_val)

    if not pts:
        return np.empty((0, 2), dtype=np.float64), np.empty((0,), dtype=np.float64)
    return np.asarray(pts, dtype=np.float64), np.asarray(strengths, dtype=np.float64)


@lru_cache(maxsize=8)
def _derivatives(sigma: float):
    """Correlation kernels with SciPy's default four-sigma support."""
    if not np.isfinite(sigma) or sigma <= 0:
        raise ValueError("steger_sigma must be positive")
    radius = int(4 * sigma + 0.5)
    x = np.arange(-radius, radius + 1, dtype=np.float64)
    g = np.exp(-0.5 * (x / sigma) ** 2)
    g /= g.sum()
    return tuple(
        a.astype(np.float32)
        for a in (g, x * g / sigma**2, (x * x / sigma**4 - 1 / sigma**2) * g)
    )


def _ridge_bands(diff, mask, sigma):
    """Convolve only stripe neighborhoods. Overlap is read-only, core rows are disjoint."""
    g, d, dd = _derivatives(sigma)
    h, w = mask.shape
    radius = len(g) // 2
    for y in range(0, h, 64):
        x, dy, width, height = cv2.boundingRect(mask[y : y + 64])
        if width == 0:
            continue
        top = y + dy
        y0, x0 = max(0, top - radius), max(0, x - radius)
        roi = diff[y0 : top + height + radius, x0 : x + width + radius]
        ys, xs = np.nonzero(mask[top : top + height, x : x + width])
        ys += top
        xs += x
        index = (ys - y0, xs - x0)
        derivatives = [
            cv2.sepFilter2D(roi, cv2.CV_32F, kx, ky, borderType=cv2.BORDER_REFLECT)[
                index
            ]
            for kx, ky in ((d, g), (g, d), (dd, g), (d, d), (g, dd))
        ]
        yield ys, xs, *derivatives


def _extract_steger(
    diff_map: np.ndarray,
    mask: np.ndarray,
    config: LaserExtractionConfig,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized Steger Hessian-ridge subpixel centerline extraction."""
    sigma = float(config.steger_sigma)
    if config.scan_axis == "all_ridge":
        img = np.asarray(diff_map, dtype=np.float32)
        sampled = _native.ridges(img, mask, sigma)
        if sampled is None:
            bands = list(_ridge_bands(img, mask, sigma))
            if not bands:
                return np.empty((0, 2)), np.empty(0)
            sampled = tuple(np.concatenate(a) for a in zip(*bands))
        ys, xs, gx, gy, hxx, hxy, hyy = sampled
    else:
        img = diff_map.astype(np.float64)
        ys, xs = np.nonzero(mask)
        if not ys.size:
            return np.empty((0, 2)), np.empty(0)
        gx, gy, hxx, hxy, hyy = (
            gaussian_filter(img, sigma, order=order)[ys, xs]
            for order in ((0, 1), (1, 0), (0, 2), (1, 1), (2, 0))
        )

    # Eigenvalues of symmetric 2x2 Hessian: bright ridge has strongly negative lambda_min
    trace = hxx + hyy
    delta = np.sqrt((hxx - hyy) ** 2 + 4.0 * (hxy**2))
    lam_min = 0.5 * (trace - delta)

    # Numerically stable eigenvector for lam_min
    a1 = hxy
    b1 = lam_min - hxx
    n1 = np.hypot(a1, b1)

    a2 = lam_min - hyy
    b2 = hxy
    n2 = np.hypot(a2, b2)

    use_first = n1 >= n2
    vx = np.where(use_first, a1, a2)
    vy = np.where(use_first, b1, b2)
    norm = np.where(use_first, n1, n2)

    valid_norm = norm > 1e-12
    nx = np.zeros_like(vx)
    ny = np.zeros_like(vy)
    nx[valid_norm] = vx[valid_norm] / norm[valid_norm]
    ny[valid_norm] = vy[valid_norm] / norm[valid_norm]

    denom = hxx * (nx**2) + 2.0 * hxy * nx * ny + hyy * (ny**2)
    valid_denom = (denom < -1e-9) & (-lam_min >= config.steger_min_response)

    t = np.zeros_like(denom)
    t[valid_denom] = (
        -(gx[valid_denom] * nx[valid_denom] + gy[valid_denom] * ny[valid_denom])
        / denom[valid_denom]
    )

    px = t * nx
    py = t * ny
    peak_intensity = img[ys, xs]

    keep = (
        valid_norm
        & valid_denom
        & (np.abs(px) <= 0.5)
        & (np.abs(py) <= 0.5)
        & (peak_intensity >= config.min_peak_intensity)
    )
    if not np.any(keep):
        return np.empty((0, 2), dtype=np.float64), np.empty((0,), dtype=np.float64)

    cand_x = xs[keep].astype(np.float64) + px[keep]
    cand_y = ys[keep].astype(np.float64) + py[keep]
    cand_resp = -lam_min[keep]
    cand_int = peak_intensity[keep]

    if config.scan_axis == "all_ridge":
        order = np.lexsort((cand_x, cand_y))
        points = np.column_stack((cand_x[order], cand_y[order]))
        return points.astype(np.float64), cand_int[order].astype(np.float64)

    # Deduplicate to one strongest ridge center per scanline for single-stripe profile
    scan_keys = ys[keep] if config.scan_axis == "horizontal_scan" else xs[keep]
    best_by_scan: dict[int, tuple[float, float, float, float]] = {}
    for k, x_val, y_val, resp_val, int_val in zip(
        scan_keys, cand_x, cand_y, cand_resp, cand_int
    ):
        key = int(k)
        prev = best_by_scan.get(key)
        if prev is None or resp_val > prev[2]:
            best_by_scan[key] = (
                float(x_val),
                float(y_val),
                float(resp_val),
                float(int_val),
            )

    ordered_keys = sorted(best_by_scan.keys())
    points = np.asarray(
        [(best_by_scan[k][0], best_by_scan[k][1]) for k in ordered_keys],
        dtype=np.float64,
    )
    intensities = np.asarray(
        [best_by_scan[k][3] for k in ordered_keys], dtype=np.float64
    )
    return points, intensities


def extract_laser_centerline(
    laser_on_bgr: np.ndarray,
    laser_off_bgr: np.ndarray | None = None,
    config: LaserExtractionConfig | None = None,
) -> LaserExtractionResult:
    """Run Stage 1 laser differential, adaptive masking, and subpixel centerline extraction."""
    cfg = config or LaserExtractionConfig()
    prepared = _native.prepare((laser_on_bgr,), laser_off_bgr, cfg)
    if prepared is not None:
        maps, hist = prepared
        return _extract_from_difference(maps[0], cfg, hist[0])
    diff_map = compute_laser_differential(laser_on_bgr, laser_off_bgr, cfg)
    return _extract_from_difference(diff_map, cfg)


def extract_dual_centerlines(
    left: np.ndarray,
    right: np.ndarray,
    dark: np.ndarray,
    config: LaserExtractionConfig | None = None,
) -> tuple[LaserExtractionResult, LaserExtractionResult]:
    """Process a stationary triplet. Each laser gets its own full-frame Otsu level."""
    cfg = config or LaserExtractionConfig()
    prepared = _native.prepare((left,right), dark, cfg)
    if prepared is not None:
        (a,b), hist = prepared
        return _extract_from_difference(a,cfg,hist[0]), _extract_from_difference(b,cfg,hist[1])
    a, b = _differences((left, right), dark, cfg)
    return _extract_from_difference(a, cfg), _extract_from_difference(b, cfg)


def _extract_from_difference(diff_map, cfg, hist=None):
    mask, threshold_used = _build_adaptive_mask(diff_map, cfg, hist)

    if cfg.method == "steger":
        points, intensities = _extract_steger(diff_map, mask, cfg)
    elif cfg.method == "centroid":
        points, intensities = _extract_centroid(diff_map, mask, cfg)
    else:
        raise ValueError(f"Unsupported extraction method: {cfg.method}")

    return LaserExtractionResult(
        diff_map=diff_map,
        mask=mask,
        points_xy=points,
        intensities=intensities,
        threshold_used=threshold_used,
        method=cfg.method,
    )


def render_overlay(
    laser_on_bgr: np.ndarray, result: LaserExtractionResult, label_y: int = 30
) -> np.ndarray:
    """Draw extracted subpixel laser centerline onto a copy of the source image."""
    overlay = (
        laser_on_bgr.copy()
        if laser_on_bgr.ndim == 3
        else cv2.cvtColor(laser_on_bgr, cv2.COLOR_GRAY2BGR)
    )
    for x, y in result.points_xy:
        cv2.circle(overlay, (int(round(x)), int(round(y))), 1, (0, 255, 0), -1)

    label = f"Method: {result.method} | Points: {len(result.points_xy)} | Thresh: {result.threshold_used:.1f}"
    cv2.putText(
        overlay,
        label,
        (14, label_y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.72,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        overlay,
        label,
        (14, label_y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.72,
        (0, 255, 0),
        2,
        cv2.LINE_AA,
    )
    return overlay


def render_debug_panel(
    laser_on_bgr: np.ndarray, result: LaserExtractionResult, max_panel_width: int = 1600
) -> np.ndarray:
    """Create a 2x2 diagnostic visualization panel for Stage 1 verification."""
    src = (
        laser_on_bgr.copy()
        if laser_on_bgr.ndim == 3
        else cv2.cvtColor(laser_on_bgr, cv2.COLOR_GRAY2BGR)
    )
    diff_u8 = np.clip(result.diff_map, 0.0, 255.0).astype(np.uint8)
    diff_heat = cv2.applyColorMap(diff_u8, cv2.COLORMAP_JET)
    mask_bgr = cv2.cvtColor(result.mask, cv2.COLOR_GRAY2BGR)
    overlay = render_overlay(src, result, label_y=60)

    def tag(img: np.ndarray, title: str) -> np.ndarray:
        out = img.copy()
        cv2.putText(
            out,
            title,
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (0, 0, 0),
            4,
            cv2.LINE_AA,
        )
        cv2.putText(
            out,
            title,
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        return out

    top = np.hstack(
        [tag(src, "1. Laser ON Raw"), tag(diff_heat, "2. Differential Red Map")]
    )
    bottom = np.hstack(
        [tag(mask_bgr, "3. Adaptive Mask"), tag(overlay, "4. Subpixel Centerline")]
    )
    panel = np.vstack([top, bottom])

    if panel.shape[1] > max_panel_width:
        scale = max_panel_width / float(panel.shape[1])
        panel = cv2.resize(
            panel, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
        )
    return panel


def save_points_csv(
    points_xy: np.ndarray, intensities: np.ndarray, csv_path: str | Path
) -> Path:
    """Save extracted subpixel laser coordinates to CSV."""
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["x_px", "y_px", "intensity"])
        for (x, y), val in zip(points_xy, intensities):
            writer.writerow([f"{x:.4f}", f"{y:.4f}", f"{val:.3f}"])
    return path

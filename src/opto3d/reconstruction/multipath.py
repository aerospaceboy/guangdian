"""Conservative repeated-stripe check for dense secondary reflections.

A neighbouring point alone cannot classify a return. Require another valid
height IN THE SAME IMAGE, a stable other half-turn of the same beam, and a
locally flat, fully observed patch in the other channel. Never synthesize Z.
"""

from __future__ import annotations

import cv2
import numpy as np
from opto3d.utils.spatial import index


def _supported(rows, cells, frame, dz, width):
    """Require the evidence in each connected patch and each height direction."""
    if rows.size < 12:
        return rows[:0]
    keep = np.zeros(rows.size, dtype=bool)
    for positive in (True, False):
        where = np.flatnonzero((dz[rows] > 0) == positive)
        if where.size < 12:
            continue
        ids = rows[where]
        occupied = np.zeros(width * width, np.uint8)
        occupied[cells[ids]] = 1
        count, labels = cv2.connectedComponents(occupied.reshape(width, width), connectivity=8)
        group = labels.ravel()[cells[ids]]
        # Count distinct cells and images. One large patch must never lend
        # its support to a separate narrow shoulder or isolated return.
        areas = np.bincount(labels.ravel(), minlength=count)
        stride = int(frame[ids].max()) + 1
        pair = group.astype(np.int64) * stride + frame[ids]
        keys, multiplicity = np.unique(pair, return_counts=True)
        strong = np.bincount(keys[multiplicity >= 4] // stride, minlength=count)
        keep[where] = ((areas >= 4) & (strong >= 3))[group]
    return rows[keep]


def _selection(points, ends, late, own, other, width, gap):
    ix, n, _, var = own
    _, count, zref, spread = other
    # Do not use a flat fit across a discontinuity, a dark area or a steep
    # flank. The evidence lattice (0.8 mm on V3.5) is not an integration grid.
    shape = (width, width)
    kernel = np.ones((3, 3), np.uint8)
    stable = ((count >= 2) & (spread <= 0.12**2)).astype(np.uint8).reshape(shape)
    flat = cv2.erode(stable, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    z = zref.reshape(shape)
    flat &= (cv2.dilate(z, kernel) - cv2.erode(z, kernel) <= 0.25).astype(np.uint8)
    mixed = flat.ravel().astype(bool) & (n >= 3) & (var > 0.12**2)
    if mixed.sum() < 4:
        return None
    region = cv2.dilate(mixed.reshape(shape).astype(np.uint8), kernel).ravel().astype(bool)
    rows = np.flatnonzero((region & flat.ravel().astype(bool))[ix])
    cells = ix[rows]
    dz = points[rows, 2] - zref[cells]
    confirmed = np.abs(dz) <= 0.15
    # Zero and near-zero measurements can be a through hole. The existing
    # baseline tolerance is at most 0.4 mm. Keep these even if multi-valued.
    candidates = np.flatnonzero(
        mixed[cells] & (np.abs(dz) > max(1.0, gap)) & (points[rows, 2] > 0.40)
    )
    if len(candidates) < 12 or not confirmed.any():
        return None
    # Third coordinate is an exact profile identifier. The 0.16 mm radius
    # cannot match adjacent angles, even when their XY footprints coincide.
    frame = np.searchsorted(ends, rows, side="right")

    def xy_frame(j):
        return np.column_stack((points[rows[j], :2], frame[j]))

    dist = index(xy_frame(confirmed)).query(xy_frame(candidates), distance_upper_bound=0.16)[0]
    hit = _supported(candidates[np.isfinite(dist)], cells, frame, dz, width)
    if not hit.size:
        return None
    # Independently verify that the opposing half observes the same surface.
    # A second surface repeated on both halves remains ambiguous.
    side = late[rows].astype(np.int32)
    cell_count = width * width
    bid = cells + side * cell_count
    opposite = cells[hit] + (1 - side[hit]) * cell_count
    valid = np.bincount(bid[confirmed], minlength=2 * cell_count)
    contrary = np.bincount(bid[~confirmed], minlength=2 * cell_count)
    # Veto repeat layers even when the opposite view lands one cell away.
    other_surface = np.concatenate(
        [
            cv2.dilate(mask.astype(np.uint8), kernel).ravel()
            for mask in contrary.reshape(2, width, width) > 0
        ]
    )
    agree = (valid[opposite] >= 2) & (other_surface[opposite] == 0)
    decided = _supported(hit[agree], cells, frame, dz, width)
    q = points[rows[hit]]
    info = dict(
        overlapping_points=len(hit),
        removed=len(decided),
        preserved=len(hit) - len(decided),
        affected_profiles=int(np.unique(frame[hit]).size),
        median_abs_gap_mm=float(np.median(np.abs(dz[hit]))),
        center_xy_mm=np.median(q[:, :2], axis=0).tolist(),
        bounds_xy_mm=np.r_[q[:, :2].min(0), q[:, :2].max(0)].tolist(),
    )
    return rows[decided], rows[hit], info


def suppress(
    data, names, ends, halves, observations, gap, review, *, on_disputed=None, on_removed=None
):
    """Decide from unfiltered references. Keep a separate, optional what-if branch.

    Index the original rows, never an XY rectangle. Removing every observation
    in the box would erase good returns on both surfaces and invent holes.
    """
    width = int(np.sqrt(len(observations[0][1])))
    kept = []
    alternate = []
    uncertain = False
    for j, p in enumerate(data):
        selection = _selection(
            p, ends[j], halves[j], observations[j], observations[1 - j], width, gap
        )
        other = None
        if selection is not None:
            rows, candidates, info = selection
            if review is not None:
                review.setdefault("secondary_echo", {})[names[j]] = info
            if on_disputed is not None and info["preserved"]:
                mask = np.ones(len(p), bool)
                mask[candidates] = False
                other = p[mask]
                uncertain = True
            if len(rows):
                mask = np.ones(len(p), bool)
                mask[rows] = False
                if on_removed is not None:
                    on_removed(j, ~mask)
                p = p[mask]
        kept.append(p)
        alternate.append(p if other is None else other)
    if uncertain:
        on_disputed(alternate)
    return kept

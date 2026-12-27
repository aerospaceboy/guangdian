"""Quantify an unresolved second layer without promoting a guess to a measurement."""

from __future__ import annotations

import numpy as np

from opto3d.reconstruction.fusion import filter_channels
from opto3d.volume import measure
from opto3d.volume.pipeline import NoPositiveVolume


def compare_echoes(channels, review, primary, grid, options, check):
    """Repeat the downstream pipeline with only the disputed rows withheld.

    Absence of a return is not evidence of a zero. Count coverage changes
    separately and restrict spatial differences to mutually observed cells.
    Neither the primary grid nor its quality gates are changed.
    """
    count = sum(q["preserved"] for q in review["secondary_echo"].values())
    trace = dict(echo="cpu", neighbors="cpu", surface="cpu")
    info = dict(
        primary_unchanged=True,
        excluded_candidates=count,
        comparison_only=True,
        compute=trace,
    )
    check()
    points = filter_channels(channels, checkpoint=lambda _: check(), compute=trace)
    check()
    alternate = []
    try:
        second = measure(
            points,
            **options,
            checkpoint=lambda _: check(),
            compute=trace,
            on_grid=alternate.append,
        )
    except NoPositiveVolume:
        info.update(available=False, reason="排除疑点后未测得正体积")
        return info, None
    check()
    other = alternate[0]
    if not all(
        np.array_equal(a, b)
        for a, b in ((grid.x, other.x), (grid.y, other.y), (grid.domain, other.domain))
    ):
        raise ValueError("多重回波对照的测量网格不一致")
    a, b = grid.values, other.values
    seen, tested = np.isfinite(a), np.isfinite(b)
    both = seen & tested
    changed = both & (a != b)
    difference = np.abs(b[changed] - a[changed])
    delta = second.height_mm3 - primary.height_mm3
    info.update(
        available=True,
        points=second.points,
        height_cm3=second.height_mm3 / 1000.0,
        slices_cm3=second.slices_mm3 / 1000.0,
        mesh_cm3=second.mesh_mm3 / 1000.0,
        delta_cm3=delta / 1000.0,
        delta_pct=100 * delta / primary.height_mm3,
        newly_missing_cells=int(np.count_nonzero(seen & ~tested)),
        newly_observed_cells=int(np.count_nonzero(~seen & tested)),
        changed_cells=int(changed.sum()),
        changed_area_mm2=float(changed.sum() * grid.pitch**2),
        max_abs_delta_mm=float(np.max(difference, initial=0.0)),
        common_absolute_change_cm3=float(difference.sum() * grid.pitch**2 / 1000),
        missing_fraction=second.missing_fraction,
        missing_bound_cm3=second.missing_bound_mm3 / 1000.0,
    )
    return info, other


def echo_note(info):
    if not info["available"]:
        return info["reason"] + "，请复核原图并重新采集"
    changed = info["newly_missing_cells"] + info["newly_observed_cells"]
    note = f"若排除待确认回波，主值变化 {info['delta_cm3']:+.3f} cm³（{info['delta_pct']:+.3f}%）"
    if changed:
        note += f"，{changed} 格可见性改变"
    return note + "，仅作对照，请复测"

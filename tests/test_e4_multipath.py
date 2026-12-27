"""Do not interpret a single low return, blind pocket or repeated height as a reflection."""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction.agreement import moments, lattice
from opto3d.reconstruction.multipath import suppress


def fixture(mode):
    x, y = np.mgrid[-12:12:0.16, -12:12:0.16]
    z = np.full_like(x, 42)
    if mode == "both_observe_hole":
        z[(abs(x) < 5) & (abs(y) < 4)] = 37.0
        z[(x + 8) ** 2 + (y - 6) ** 2 < 3**2] = 0.0
    surface = np.stack([x, y, z], axis=2)
    direct = surface.reshape(-1, 3).copy()
    rows = []
    second = []
    injected = 0
    for h in [False, True]:
        for row in surface:
            patch = (abs(row[:, 0]) < 4) & (abs(row[:, 1]) < 4)
            extra = row[patch].copy()
            extra[:, 0] += 0.037
            extra[:, 2] = {
                "base": 0.0,
                "near_table": 0.39,
                "deeper": 37.0,
                "higher": 55.0,
                "small_gap": 41.1,
            }.get(mode, 34.0)
            raw = row.copy()
            if mode == "missing_direct":
                raw = raw[~patch]
            if mode == "adjacent_angle":
                # The companion surface belongs to a different image.
                rows.append(raw)
                second.append(np.full(len(raw), h))
                raw = raw[:0]
            if (not h or mode == "repeated") and mode != "both_observe_hole":
                raw = np.vstack([raw, extra])
                injected += len(extra)
            rows.append(raw)
            second.append(np.full(len(raw), h))
    actual = np.vstack(rows)
    b = np.vstack([direct, direct])
    if mode == "no_partner":
        b = b[(abs(b[:, 0]) > 6) | (abs(b[:, 1]) > 6)]
    ends = [np.cumsum(list(map(len, rows))), np.array([len(b) // 2, len(b)])]
    halves = [np.concatenate(second).astype(bool), np.arange(len(b)) >= len(b) // 2]
    data = [actual, b]
    labels = ["A", "B"]
    width, cell = lattice(*data)
    evidence = [moments(p, width, cell) for p in data]
    r = {}
    result = suppress(data, labels, ends, halves, evidence, 1.0, r)
    assert np.array_equal(result[1], b)
    return actual, result[0], r, injected


@pytest.mark.parametrize("mode", ["deeper", "higher"])
def test_duplicate_filtered_only_with_independent_support(mode):
    original, filtered, r, num = fixture(mode)
    assert num > 200
    assert len(original) - len(filtered) == num
    assert np.all(filtered[:, 2] == 42.0)
    assert r["secondary_echo"]["A"]["removed"] == num


@pytest.mark.parametrize(
    "mode",
    [
        "base",
        "near_table",
        "small_gap",
        "no_partner",
        "missing_direct",
        "adjacent_angle",
        "repeated",
        "both_observe_hole",
    ],
)
def test_real_or_unsupported_surfaces_remain_measured(mode):
    original, filtered, r, num = fixture(mode)
    np.testing.assert_array_equal(original, filtered)
    if mode == "repeated":
        q = r["secondary_echo"]["A"]
        assert q["preserved"] == num and q["removed"] == 0
    if mode == "both_observe_hole":
        assert np.sum(filtered[:, 2] == 0) > 100 and np.sum(filtered[:, 2] == 37) > 100

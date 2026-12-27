"""Synthetic geometry benchmark. Runtime includes projection, reconstruction and fusion."""

from pathlib import Path
import sys
import time
import json
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from synthetic_scan import scan, TRUTHS
from opto3d.reconstruction.fusion import fuse
from opto3d.volume.heightmap import heightmap
from opto3d.volume.mesh_volume import mesh_volume, closed_surface, signed_volume
from opto3d.volume.slice_integral import slice_integral


def benchmark(case):
    start = time.perf_counter()
    frames, axis = scan(case)
    after_scan = time.perf_counter()
    points = fuse(frames, axis)
    after_fusion = time.perf_counter()
    del frames
    bounds = (-60.0, 60.0, -60.0, 60.0)
    grid = heightmap(points, radius=60.0, bounds=bounds)
    h = grid.volume_mm3
    after_grid = time.perf_counter()
    s = slice_integral(points, radius=60.0)
    after_slice = time.perf_counter()
    m = mesh_volume(points, radius=60.0, bounds=bounds)
    end = time.perf_counter()
    volumes = np.array([h, s, m])
    errors = np.abs(volumes / TRUTHS[case] - 1) * 100
    if case == "B_through":
        # Base returns inside the eccentric hole are observed, not inferred.
        for x, y, expected in [(14, -5, 0), (12, -3, 0), (0, 0, 55), (25, -5, 55)]:
            measured = grid.values[np.abs(grid.y - y).argmin(), np.abs(grid.x - x).argmin()]
            assert abs(measured - expected) < 0.05
    if case == "B_pockets":
        for x, y in [(16, 6), (-16, -6), (0, 0)]:
            v = grid.values[np.abs(grid.y - y).argmin(), np.abs(grid.x - x).argmin()]
            assert abs(v - (65 if x else 70)) < 0.05
    return dict(
        case=case,
        truth_mm3=TRUTHS[case],
        volumes_mm3=volumes.tolist(),
        errors_pct=errors.tolist(),
        points=len(points),
        missing_fraction=grid.missing_fraction,
        missing_bound_mm3=grid.missing_bound_mm3,
        seconds=dict(
            scan_triangulation=after_scan - start,
            fusion=after_fusion - after_scan,
            heightmap=after_grid - after_fusion,
            slice=after_slice - after_grid,
            mesh=end - after_slice,
            total=end - start,
        ),
    )


@pytest.mark.parametrize("case", TRUTHS)
def test_dual_laser_volume(case):
    row = benchmark(case)
    print(json.dumps(row))
    # Opt-in evidence for full-suite runs. Keep normal pytest runs read-only.
    import os

    if folder := os.environ.get("OPTO3D_VALIDATION_DIR"):
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / (case + ".json")).write_text(
            json.dumps(row, indent=2) + "\n", encoding="utf8"
        )
    assert row["missing_fraction"] < 0.002
    assert max(row["errors_pct"]) < dict(A=0.3, B=0.5, C=0.8)[case[0]]


def test_through_hole_blind_slot_and_unknown():
    y, x = np.indices((30, 30))
    z = np.full((30, 30), 20.0)
    z[5:10, 5:10] = 0
    z[14:17, 10:15] = 15
    p = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    grid = heightmap(p, pitch=1, support=0.11)
    assert grid.volume_mm3 == z.sum() and grid.missing_fraction == 0
    verts, faces = closed_surface(grid)
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    unique, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    assert np.all(counts == 2)
    assert np.isclose(signed_volume(verts, faces), z.sum(), rtol=0.001)
    missing = heightmap(p[p[:, 2] > 0], pitch=1, support=0.11)
    assert np.isnan(missing.values[7, 7]) and missing.missing_bound_mm3 == 25 * 120
    assert missing.volume_mm3 == grid.volume_mm3


if __name__ == "__main__":
    for case in TRUTHS:
        print(json.dumps(benchmark(case)), flush=True)

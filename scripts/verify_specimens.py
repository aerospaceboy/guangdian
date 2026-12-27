"""Check synthetic reference shapes against released V3.5 CAD evidence, read-only."""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.specimens import GAUGE, TWIN, VOLUMES, hidden_regions
from opto3d.utils.atomic import write_json


def audit():
    design = ROOT / "cad/fixed_optics_v3_5_clean"
    shapes = {}
    for name in (GAUGE, TWIN):
        info = json.loads((design / "evidence" / (name + ".json")).read_text("utf8"))
        path = design / "15_极限孔槽与自由曲面实物测试件" / ("FX35_" + name + ".STL")
        fmt = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
        n = int.from_bytes(path.read_bytes()[80:84], "little")
        if n * fmt.itemsize + 84 != path.stat().st_size:
            raise ValueError("Unexpected STL length")
        v = np.fromfile(path, dtype=fmt, offset=84)["v"].astype(float)
        normal = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
        center = v.mean(axis=1)
        volume = float((center * normal).sum() / 6.0)
        negative = normal[:, 2] < -1e-7
        under = negative & (v[:, :, 2].min(axis=1) > 1e-4)
        a = -0.5 * normal[under, 2]
        core = np.linalg.norm(center[under, :2], axis=1) < 10
        solid = float(info["volume_mm3"])
        expected = VOLUMES[name]
        row = dict(
            solidworks_mm3=solid,
            reference_mm3=expected,
            triangles=n,
            stl_mm3=volume,
            stl_error_pct=100 * (volume / solid - 1.0),
            downward_area_above_plate_mm2=float(a.sum()),
        )
        if abs(expected - solid) > 1.0e-5 or abs(row["stl_error_pct"]) > 0.1:
            raise ValueError("Released geometry differs from the reference")
        if name == TWIN:
            lost = hidden_regions()
            estimated = 8 * float(a[core].sum()) + 20 * float(a[~core].sum())
            if abs(estimated - lost["hidden_mm3"]) > 3:
                raise ValueError("Downward surfaces no longer agree with the visibility analysis")
            row.update(
                **lost,
                mesh_hidden_mm3=estimated,
                envelope_mm3=solid + lost["hidden_mm3"],
                envelope_bias_pct=100 * lost["hidden_mm3"] / solid,
            )
        elif a.sum() > 1.0e-4:
            raise ValueError("Unexpected overhang in X02")
        shapes[name] = row
    return dict(live_CAD=False, source="V3.5 saved body metrics and binary STL", specimens=shapes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = audit()
    if args.out:
        write_json(args.out, result)
    print(json.dumps(result, indent=2))

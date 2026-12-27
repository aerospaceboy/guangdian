"""X02 offline experiment. Screen second placements by aperture visibility,
then independently test the chosen poses with simulated images and the C controller.
No real motion, physical placement approval or multi-scan volume fusion.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.simulation import geometry
from opto3d.station import specimens, scene
from opto3d.utils.atomic import write_json

SHAPE = specimens.GAUGE
PITCH = 0.20
BANDS = (8, 12, 16, 20)


def entrance(laser, cfg):
    axis = np.asarray(cfg["laser_aim"]) - laser
    return laser + axis / np.linalg.norm(axis) * cfg["laser_l"] / 2


def shifted_visibility(case, x, y, z, angle, laser, pupil, *, shift):
    """The light planes, spindle, camera and calibration do not move."""
    dx, dy = shift
    ca, sa = np.cos(angle), np.sin(angle)
    result = np.ones(np.shape(z), bool)
    for q in (laser, pupil):
        eye = (ca * q[0] + sa * q[1] - dx, ca * q[1] - sa * q[0] - dy, q[2])
        result &= specimens.visible(case, x - dx, y - dy, z, eye)
    return result


@contextmanager
def move_virtual_specimen(shift):
    """Inject only the forward-model inputs in this dedicated test process."""
    original = scene.surface
    visible = specimens.observed

    def shifted(case, x, y):
        return (
            original(case, x - shift[0], y - shift[1]) if case == SHAPE else original(case, x, y)
        )

    def observed(case, *args):
        if case != SHAPE:
            return visible(case, *args)
        return shifted_visibility(case, *args, shift=shift)

    with patch.object(scene, "surface", shifted), patch.object(specimens, "observed", observed):
        yield


@dataclass
class Aperture:
    pitch: float

    def __post_init__(self):
        cfg, _, _, self.eye, _ = geometry()
        self.beams = [entrance(np.asarray(cfg[k]), cfg) for k in ("A", "B")]
        x, y = np.meshgrid(
            np.arange(-40 + self.pitch / 2, 40, self.pitch),
            np.arange(-40 + self.pitch / 2, 40, self.pitch),
        )
        cuts = specimens.openings(x, y)
        mask = np.logical_or.reduce(cuts)
        self.x, self.y = x[mask], y[mask]
        self.openings = [a[mask] for a in cuts]
        self.centered = self.hidden(0, 0)

    def hidden(self, dx, dy):
        """Evaluate four crossing directions in the continuous-turn limit.
        Both paths from the 115 mm floor must clear the same convex mouth at 120 mm.
        """
        x, y = self.x, self.y
        X, Y = x + dx, y + dy
        length = np.hypot(X, Y)
        if not np.all(length > 1e-10):
            raise ValueError("Use cell-centred samples away from the rotation axis")
        ux, uy = X / length, Y / length
        hidden = np.ones(len(x), bool)
        for laser in self.beams:
            vx, vy = laser[:2] / np.linalg.norm(laser[:2])
            for sign in (1, -1):
                c = sign * (ux * vx + uy * vy)
                s = sign * (ux * vy - uy * vx)
                valid = np.ones_like(hidden)
                for ex, ey, ez in (laser, self.eye):
                    t = 5 / (ez - 115)
                    px = x + t * (c * ex + s * ey - X)
                    py = y + t * (c * ey - s * ex - Y)
                    clear = np.zeros_like(valid)
                    for a, b in zip(self.openings, specimens.openings(px, py)):
                        clear |= a & b
                    valid &= clear
                hidden &= ~valid
        return hidden

    def estimate(self, dx, dy):
        unseen = self.hidden(dx, dy)
        shared = unseen & self.centered
        return dict(
            shift_mm=[dx, dy],
            distance_mm=float(np.hypot(dx, dy)),
            alone_mm2=float(unseen.sum() * self.pitch**2),
            common_mm2=float(shared.sum() * self.pitch**2),
            by_opening_mm2=[float((shared & a).sum() * self.pitch**2) for a in self.openings],
        )


def candidates():
    """Rank only by common occlusion, with no access to a measured volume."""
    coarse = Aperture(0.2)
    fine = Aperture(0.1)
    offsets = [
        coarse.estimate(x, y)
        for x in range(-20, 21, 2)
        for y in range(-20, 21, 2)
        if x * x + y * y <= 400
    ]
    key = lambda q: (q["common_mm2"], q["alone_mm2"], q["distance_mm"])
    best = [dict(limit_mm=0, **fine.estimate(0, 0))]
    for cap in BANDS:
        subset = sorted((q for q in offsets if q["distance_mm"] <= cap), key=key)[:6]
        finalists = [fine.estimate(*q["shift_mm"]) for q in subset]
        best.append(dict(limit_mm=cap, **min(finalists, key=key)))
    return best, len(offsets)


def aligned_values(z, dx, dy, pitch):
    """Integer shift for the known *simulation* pose, no interpolation or wrapping."""
    shift = np.asarray([dy, dx]) / pitch
    if not np.allclose(shift, np.rint(shift), atol=1e-8, rtol=0):
        raise ValueError("The simulated shift needs whole grid cells")

    def slices(n, d):
        return slice(max(0, -d), min(n, n - d)), slice(max(0, d), min(n, n + d))

    if any(abs(v) >= n for v, n in zip(shift, z.shape)):
        raise ValueError("Shift outside common field")
    (r, u), (c, v) = [slices(n, int(round(k))) for n, k in zip(z.shape, shift)]
    result = np.full(z.shape, np.nan)
    result[r, c] = z[u, v]
    return result


def simulate_placements(out, plans, n):
    from verify_station_loop import test_session

    first = None
    records = []
    for plan in plans:
        xy = plan["shift_mm"]
        with TemporaryDirectory(prefix="x02_view_") as raw:
            with move_virtual_specimen(xy):
                result = test_session(Path(raw), 0.5, SHAPE, 1, "npz")
            with np.load(Path(raw) / "first/height.npz", allow_pickle=False) as f:
                x, y, z = f["x_mm"], f["y_mm"], f["height_mm"]
        assert result["replay_identical"] and result["total_pulses"] == 14400
        assert not result["physical_devices"] and result["live"]["synthetic"]
        assert result["live"]["pitch_mm"] == PITCH
        aligned = aligned_values(z, *xy, PITCH)
        if first is None:
            first = (x, y, aligned)
            baseline = aligned
            # Bound this comparison to the specimen, excluding unrelated
            # holes in the platen or the unmeasured outer disk.
            area = x[None, :] ** 2 + y[:, None] ** 2 < 40**2
            missing = np.isnan(aligned) & area
            assert xy == [0, 0] and missing.any()
        else:
            assert np.array_equal(x, first[0]) and np.array_equal(y, first[1])
        unknown = np.isnan(aligned) & area
        both = unknown & missing
        recovered = missing & np.isfinite(aligned)
        # The known CAD height is used only to audit after both reconstructions
        # have completed. A rim return is not evidence of observing the floor.
        floor = recovered & (abs(aligned - 115.0) <= 0.2)
        rim = recovered & (abs(aligned - 120.0) <= 0.2)
        q = result["live"]
        r = dict(
            **plan,
            first_missing_cells=int(missing.sum()),
            second_missing_cells=int(unknown.sum()),
            common_unknown_cells=int(both.sum()),
            recovered_cells=int(recovered.sum()),
            floor_confirmations=int(floor.sum()),
            rim_returns=int(rim.sum()),
            new_missing_cells=int((unknown & np.isfinite(baseline)).sum()),
            primary_cm3=q["volume_cm3"],
            errors_pct=result["errors_pct"],
            warnings=q["warnings"],
            partial=len(q["repeatability"].get("incomplete_recesses", [])),
            depth_estimates_mm=[f["depth_mm"] for f in q["depressions"]],
            controller_record=q["acquisition"]["controller_record"],
            replay_identical=result["replay_identical"],
        )
        assert r["common_unknown_cells"] + r["recovered_cells"] == r["first_missing_cells"]
        records.append(r)
        print(
            "PASS",
            xy,
            r["second_missing_cells"],
            r["common_unknown_cells"],
            r["floor_confirmations"],
            r["rim_returns"],
            r["errors_pct"],
            flush=True,
        )
        write_json(out / ("pose_" + str(plan["limit_mm"]) + ".json"), r)
        if len(records) == 1:
            j, i = np.nonzero(missing)
            coordinates = np.column_stack((x[i], y[j]))
        np.savez_compressed(
            out / ("audit_" + str(plan["limit_mm"]) + ".npz"),
            initial_xy=coordinates,
            second_z=aligned[missing],
        )
    write_json(
        out / "placements.json",
        dict(
            synthetic=True,
            physical_io=False,
            volume_fused=False,
            step_deg=0.5,
            pitch_mm=PITCH,
            coarse_positions=n,
            coarse_pitch_mm=0.2,
            fine_pitch_mm=0.1,
            aperture_order=["central", "round", "square", "rectangular"],
            records=records,
        ),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if not __debug__ or args.out.exists():
        cli.error("Enable assertions and use a new output folder")
    args.out.mkdir(parents=True)
    plans, n = candidates()
    print("Ranked", n, "placements", [q["shift_mm"] for q in plans], flush=True)
    simulate_placements(args.out, plans, n)


if __name__ == "__main__":
    main()

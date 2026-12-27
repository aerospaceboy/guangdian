"""Self-contained cross-section viewer. Only the measurement grid leaves Python."""

from __future__ import annotations

import base64
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from opto3d.reconstruction.relief import depressions
from opto3d.volume.heightmap import HeightMap

FILENAME = "截面复核.html"
CASES = {
    "A_cylinder": "圆柱",
    "A_cube": "方体",
    "A_cone": "圆锥",
    "B_pockets": "偏心盲孔与方槽",
    "B_through": "偏心通孔",
    "C_freeform": "连续起伏曲面",
    "X02_HoleSlotGauge": "孔槽校验件",
    "X03_FreeformTest": "起伏与倒扣校验件",
}


def _encode(grid):
    """Two bits per cell plus compact binary64 values only for positive returns."""
    z = grid.values
    if (
        z.shape != grid.domain.shape
        or z.shape != (len(grid.y), len(grid.x))
        or z.size > 16_000_000
        or grid.domain.dtype != bool
        or np.isinf(z).any()
        or np.any(z < 0)
        or np.any(np.isfinite(z) & ~grid.domain)
    ):
        raise ValueError("高度图的范围或观测状态不正确")
    state = np.zeros(z.size + 3, dtype=np.uint8)
    state[: z.size] = grid.domain.ravel()
    state[: z.size][(z == 0).ravel()] = 2
    valid = z > 0
    state[: z.size][valid.ravel()] = 3
    group = state[: 4 * ((z.size + 3) // 4)].reshape(-1, 4)
    codes = group[:, 0] | (group[:, 1] << 2) | (group[:, 2] << 4) | (group[:, 3] << 6)
    levels = np.ascontiguousarray(z[valid], dtype="<f8")
    return dict(
        codes=base64.b64encode(codes).decode("ascii"), z=base64.b64encode(levels).decode("ascii")
    )


def _targets(report, grid):
    rows = []
    review = report.get("repeatability", {})
    for title, regions in (
        ("回波重叠", review.get("secondary_echo", {}).values()),
        ("内部缺测", review.get("interior_gaps", [])),
        ("凹区缺测", review.get("incomplete_recesses", [])),
        ("双光高差", review.get("channels", {}).get("regions", [])),
        (
            "半圈高差",
            [r for channel in review.get("half_turns", {}).values() for r in channel["regions"]],
        ),
    ):
        for item in regions:
            rows.append(
                dict(
                    title=title,
                    center=item["center_xy_mm"],
                    bounds=item["bounds_xy_mm"],
                    alert=True,
                )
            )
    for item in (report["depressions"] if "depressions" in report else depressions(grid)):
        rows.append(
            dict(
                title="盘面可见" if item["kind"] == "platen" else "平底凹区",
                center=item["center_xy_mm"],
                bounds=item["bounds_xy_mm"],
                alert=False,
                depth=item["depth_mm"],
                rim=item["rim_mm"],
                floor=item["floor_mm"],
                area=item["area_mm2"],
            )
        )
    return rows


@lru_cache(maxsize=1)
def _template():
    return Path(__file__).with_name("sections.html").read_text(encoding="utf8")


def viewer(report, grid, comparison=None):
    """Omit serial numbers, full paths and run metadata from the portable page."""
    if (
        not np.isfinite(grid.pitch)
        or grid.pitch <= 0
        or any(
            len(axis) < 1
            or not np.isfinite(axis).all()
            or not np.allclose(np.diff(axis), grid.pitch, atol=1e-8, rtol=0)
            for axis in (grid.x, grid.y)
        )
    ):
        raise ValueError("截面坐标不是等距网格")
    if abs(report["height_mm3"] - grid.volume_mm3) > max(1e-6, grid.volume_mm3 * 1e-10):
        raise ValueError("高度图和测量报告的体积不一致")
    trial = report.get("echo_sensitivity", {})
    if bool(trial.get("available")) != (comparison is not None):
        raise ValueError("对照高度图与复核记录不匹配")
    if comparison is not None and (
        not all(
            np.array_equal(a, b)
            for a, b in (
                (grid.domain, comparison.domain),
                (grid.x, comparison.x),
                (grid.y, comparison.y),
            )
        )
        or not np.isclose(
            comparison.volume_mm3, trial["height_cm3"] * 1000, rtol=1e-10, atol=1e-6
        )
    ):
        raise ValueError("对照网格或对照体积不一致")
    acq = report.get("acquisition", {})
    case = acq.get("case") or report.get("source")
    data = dict(
        name=CASES.get(case, "扫描工件"),
        simulated=report["synthetic"],
        replay=report.get("replayed", False),
        version=str(report["algorithm"]),
        step=report["step_deg"],
        pitch=grid.pitch,
        rows=len(grid.y),
        cols=len(grid.x),
        x0=float(grid.x[0]),
        y0=float(grid.y[0]),
        volume=[report[k] / 1000 for k in ("height_mm3", "slices_mm3", "mesh_mm3")],
        missing=report["missing_fraction"],
        warnings=report["warnings"],
        features=_targets(report, grid),
        primary=_encode(grid),
        other=_encode(comparison) if comparison is not None else None,
        delta=trial.get("delta_cm3"),
    )
    # The template treats all text as plain text, even in old imported reports.
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return _template().replace("__OPTO3D_SECTION_DATA__", payload)


def from_folder(folder):
    """Build an offline page for an earlier result without modifying any file."""
    folder = Path(folder)
    r = json.loads((folder / "report.json").read_text("utf-8-sig"))
    with np.load(folder / "height.npz", allow_pickle=False) as f:
        x, y, domain = f["x_mm"], f["y_mm"], f["domain"]

        def grid(name):
            return HeightMap(f[name], x, y, float(r["pitch_mm"]), 120.0, domain)

        return viewer(
            r,
            grid("height_mm"),
            grid("echo_comparison_mm") if "echo_comparison_mm" in f else None,
        )

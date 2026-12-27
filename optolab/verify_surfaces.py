"""Generate comparison examples or check browser CSV exports against source grids."""

import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import base64
import zlib

import numpy as np
from .alignment import compare, load_sheet, register
from .catalog import Catalog, read_json
from .reports import save_difference
from opto3d.utils.atomic import write_json

PAIRS = {0: "孔槽方体", 6: "X02换位", 10: "起伏曲面"}


def build_cases(root, examples):
    root.mkdir(exist_ok=False, parents=True)
    c = Catalog.open(examples)
    params = []
    for index, title in PAIRS.items():
        a, b = c.records[index : index + 2]
        assert a.synthetic and b.synthetic
        first, second = load_sheet(a), load_sheet(b)
        fit = register(first, second)
        if not fit.pose:
            raise ValueError(fit.reason)
        d = compare(first, second, fit.pose)
        path = save_difference(root, a, b, d, 0.2, [fit.reason])
        shutil.copyfile(path / "三维复核.html", root / f"surface_{index}.html")
        params.append(
            dict(
                sample=index,
                title=title,
                folder=path.name,
                pose=vars(fit.pose),
                overlap=d.iou,
                score=fit.cost,
                runner_up=fit.alternative,
            )
        )
    write_json(root / "examples.json", dict(samples=params))


def verify(root, folder):
    if not __debug__:
        raise ValueError("Enable assertions")
    settings = read_json(root / "examples.json")["samples"]
    b = read_json(folder / "result.json")
    assert not b["errors"] and not b["remote"] and len(b["checked"]) == len(settings)
    for q, src in zip(b["checked"], settings, strict=True):
        sample = q["sample"]
        assert sample == src["sample"] and q["mode"] == "webgl2"
        with (folder / f"surface_{sample}.csv").open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        page = (root / f"surface_{sample}.html").read_text("utf8")
        data = json.loads(
            re.search(r'<script id="surface" type="application/json">(.*?)</script>', page)[1]
        )
        assert data["simulated"] is True
        with np.load(root / src["folder"] / "高差.npz", allow_pickle=False) as archive:
            g = {k: archive[k] for k in ("height_a", "height_b_aligned", "x_mm", "y_mm")}
            i0 = np.argmin(abs(g["x_mm"] - data["x"]))
            j0 = np.argmin(abs(g["y_mm"] - data["y"]))
            j = j0 + q["row"]
            floats = 0
            for key, field in (("a", "height_a"), ("b", "height_b_aligned")):
                flat = np.frombuffer(zlib.decompress(base64.b64decode(data[key])), dtype="<f8")
                cells = flat.reshape(data["h"], data["w"])
                region = g[field][j0 : j0 + data["h"], i0 : i0 + data["w"]]
                np.testing.assert_array_equal(np.where(cells < 0, np.nan, cells), region)
            assert len(rows) == data["w"]
            for k, row in enumerate(rows):
                assert row[0] == "模拟"
                i = i0 + k
                assert (
                    abs(float(row[1]) - g["x_mm"][i]) < 1.0e-6
                    and abs(float(row[2]) - g["y_mm"][j]) < 1.0e-6
                )
                za, zb = g["height_a"][j, i], g["height_b_aligned"][j, i]
                for value, saved in zip((za, zb, zb - za), row[3:6]):
                    if np.isfinite(value):
                        assert value == float(saved)
                        floats += 1
                    else:
                        assert saved == ""
            q.update(
                rows_checked=len(rows), exact_numeric_values=floats, all_cells_roundtripped=True
            )
    return b


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    opt = p.add_mutually_exclusive_group(required=True)
    opt.add_argument("--examples", type=Path)
    opt.add_argument("--browser", type=Path)
    a = p.parse_args()
    if a.examples:
        build_cases(a.root, a.examples)
    else:
        r = verify(a.root, a.browser)
        write_json(a.browser / "numeric.json", r)
        print(r)

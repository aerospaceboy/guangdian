"""Render measured error results. Reject summaries that disagree with their rows."""

import argparse
import json
from pathlib import Path

import numpy as np


def aggregate(folder):
    all_groups = {}
    for name, count in [("independent", 25), ("reserved", 15), ("reference", 8)]:
        q = json.loads((folder / f"{name}.json").read_text("utf8"))
        if (
            q["synthetic"] is not True
            or q["hardware"] is not False
            or q["group"] != name
            or len(q["runs"]) != count
        ):
            raise ValueError("Expected the complete synthetic comparison")
        a = np.asarray([(r["truth_cm3"], r["base_cm3"], r["selected_cm3"]) for r in q["runs"]])
        if not np.isfinite(a).all() or np.any(a <= 0):
            raise ValueError("Non-positive or missing result")
        errors = (a[:, 1:] / a[:, :1] - 1) * 100
        np.testing.assert_allclose(
            errors, [(r["base_pct"], r["selected_pct"]) for r in q["runs"]], atol=1.0e-12, rtol=0
        )
        err = np.abs(errors)
        np.testing.assert_allclose(err.mean(0), q["mean_abs_pct"], atol=1.0e-12, rtol=0)
        np.testing.assert_allclose(err.max(0), q["max_abs_pct"], atol=1.0e-12, rtol=0)
        delta = err[:, 1] - err[:, 0]
        if (
            int((delta < -1.0e-9).sum()),
            int((abs(delta) <= 1.0e-9).sum()),
            int((delta > 1.0e-9).sum()),
        ) != (q["improved"], q["unchanged"], q["worsened"]):
            raise ValueError("Inconsistent case counts")
        all_groups[name] = q
    return all_groups


def write_page(folder, target):
    data = aggregate(folder)
    encoded = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    encoded = encoded.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = Path(__file__).with_name("optics") / "accuracy.html"
    with target.open("x", encoding="utf8", newline="\n") as f:
        f.write(template.read_text("utf8").replace("__DATA__", encoded))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    opt = p.parse_args()
    write_page(opt.folder, opt.output)

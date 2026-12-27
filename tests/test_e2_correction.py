"""Known-bias trials and validation isolation. All records are test fixtures."""

import json
from dataclasses import replace
import csv
import numpy as np
import pytest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.correction import (
    Reference,
    ScaleStore,
    apply_scale,
    collect_reference,
    demonstration,
    fit_scale,
    read_table,
    signature,
    template,
    validated,
)


def measured_fixture(n, value):
    return dict(
        volume_cm3=value,
        height_mm3=1000 * value,
        assessment="measured",
        algorithm="E2",
        synthetic=False,
        replayed=False,
        warnings=[],
        step_deg=0.5,
        radius_mm=90,
        pitch_mm=0.2,
        support_mm=0.26,
        angular_support=True,
        base_tolerance_mm=0.1,
        acquisition=dict(
            status="complete",
            synthetic=False,
            serial="FIXTURE",
            calibration_id="calibration 1",
            run_id=str(n),
            step_deg=0.5,
            exposure_us=2000,
            gain_db=0,
            mode="measure",
        ),
    )


def refs():
    rows = []
    for i, v in enumerate((60, 200, 400, 700, 175, 500)):
        rows.append(Reference(f"sample {i}", "train" if i < 4 else "check", v, v * 1.015, str(i)))
    return rows


def model():
    return fit_scale(refs(), signature(measured_fixture(0, 60)))


def test_scale_by_specimen_and_no_target_leak(tmp_path):
    original = refs()
    repeated = [replace(original[2], run_id=f"dup{i}", measured_cm3=403.0) for i in range(40)]
    fit = fit_scale(iter([*original, *repeated]), model()["signature"])
    assert fit["training"]["n"] == 4 and fit["validation"]["n"] == 2
    assert fit["factor"] == pytest.approx(1 / 1.015)
    assert fit["validation"]["after_rms_pct"] < 1e-8
    store = ScaleStore(tmp_path)
    store.enable(fit)
    assert store.load() == fit
    x = measured_fixture(99, 330.0)
    apply_scale(x, store.load())
    assert x["volume_cm3"] == 330.0 and x["height_mm3"] == 330000.0
    assert x["correction"]["applied"] and x["display_cm3"] == pytest.approx(330 / 1.015)
    before = store.path.read_bytes()
    with pytest.raises(ValueError):
        store.enable(demonstration())
    with pytest.raises(ValueError):
        store.enable(dict(fit, factor=1.023))
    assert store.path.read_bytes() == before
    store.disable()
    assert store.load() is None


@pytest.mark.parametrize(
    "fault",
    [
        "cross",
        "wrong_ref",
        "corrupted",
        "range",
        "repeat",
        "one_holdout",
        "no_gain",
        "extreme",
        "narrow",
        "duplicates_not_independent",
        "nan",
        "empty",
        "negative",
    ],
)
def test_bad_calibration_rejected(fault):
    r = refs()
    if fault == "cross":
        r[4] = replace(r[4], sample_id=r[0].sample_id)
    if fault == "wrong_ref":
        r.append(replace(r[1], truth_cm3=201, run_id="new"))
    if fault == "corrupted":
        r[1] = replace(r[1], split="bad")
    if fault == "range":
        r[-1] = replace(r[-1], measured_cm3=750)
    if fault == "repeat":
        r.append(r[2])
    if fault == "one_holdout":
        r.pop()
    if fault == "no_gain":
        r[4:] = [replace(x, measured_cm3=x.truth_cm3) for x in r[4:]]
    if fault == "extreme":
        r = [replace(x, measured_cm3=x.truth_cm3 * 1.1) for x in r]
    if fault == "narrow":
        r = [replace(x, truth_cm3=200 + i, measured_cm3=(200 + i) * 1.015) for i, x in enumerate(r)]
    if fault == "duplicates_not_independent":
        r = [*r[:3], *r[4:], replace(r[1], run_id="a2")]
    if fault == "nan":
        r[-1] = replace(r[-1], measured_cm3=np.nan)
    if fault == "empty":
        r[0] = replace(r[0], sample_id="")
    if fault == "negative":
        r[2] = replace(r[2], truth_cm3=-1)
    with pytest.raises(ValueError):
        fit_scale(r, model()["signature"])


@pytest.mark.parametrize(
    "fault",
    [
        "camera",
        "calibration",
        "angle",
        "exposure",
        "acquisition",
        "algorithm",
        "sim",
        "quality",
        "outside",
        "training",
        "test_reference",
        "demo_model",
    ],
)
def test_never_correct_a_mismatch(fault):
    x = measured_fixture(99, 200.0)
    a = x["acquisition"]
    if fault == "camera":
        a["serial"] = "other"
    if fault == "calibration":
        a["calibration_id"] = "other"
    if fault == "angle":
        a["step_deg"] = 0.25
    if fault == "exposure":
        a["exposure_us"] = 2500
    if fault == "acquisition":
        a["synthetic"] = True
    if fault == "algorithm":
        x["algorithm"] = "new"
    if fault == "sim":
        x["synthetic"] = True
    if fault == "quality":
        x["warnings"] = ["high missing fraction"]
    if fault == "outside":
        x = measured_fixture(98, 770)
    if fault == "training":
        a["run_id"] = "0"
    if fault == "test_reference":
        a["run_id"] = "4"
    apply_scale(x, demonstration() if fault == "demo_model" else model())
    assert not x["correction"]["applied"] and x["display_cm3"] == x["volume_cm3"]


def test_real_reference_input_requires_the_entire_record(tmp_path):
    f = tmp_path / "标准件表.csv"
    template(f)
    with f.open("a", encoding="utf8", newline="") as s:
        w = csv.writer(s)
        for i, r in enumerate(refs()):
            (tmp_path / f"{i}.json").write_text(
                json.dumps(measured_fixture(i, r.measured_cm3)), "utf8"
            )
            w.writerow([r.sample_id, r.split, r.truth_cm3, f"{i}.json"])
    records, scope = read_table(f)
    assert fit_scale(records, scope) == model()
    for bad in (
        {"synthetic": True},
        {"replayed": True},
        {"warnings": ["bad"]},
        {"assessment": "review"},
        {"height_mm3": 110},
        {"acquisition": {}},
    ):
        q = measured_fixture(4, 175)
        q.update(bad)
        with pytest.raises(ValueError):
            collect_reference("test", "check", 175, q)
    q = measured_fixture(1, 200)
    q["acquisition"]["serial"] = "different"
    (tmp_path / "1.json").write_text(json.dumps(q), "utf8")
    with pytest.raises(ValueError, match="混用"):
        read_table(f)


def test_export_preserves_samples_and_shows_holdouts(tmp_path):
    from opto3d.station.correction import export_validation

    generated = demonstration()
    folder = export_validation(tmp_path / "偏差", generated)
    with (folder / "逐件偏差.csv").open("r", encoding="utf-8-sig", newline="") as f:
        table = list(csv.reader(f))
    assert len(table) == 8
    assert [q[2] for q in table[1:]] == ["拟合"] * 4 + ["独立验证"] * 3
    assert all(q[0] == "演练" for q in table[1:])
    assert json.loads((folder / "验证记录.json").read_text("utf8")) == generated
    assert not (tmp_path / "标准件补偿/active.json").exists()


@pytest.mark.parametrize(
    "issue",
    [
        "missing_fields",
        "unknown_origin",
        "gain",
        "weak_range",
        "incomplete",
        "preview",
        "simulator",
    ],
)
def test_reference_requires_a_full_protocol(issue):
    q = measured_fixture(11, 220)
    if issue == "missing_fields":
        q.pop("radius_mm")
    if issue == "unknown_origin":
        q.pop("warnings")
    if issue == "gain":
        q["acquisition"]["gain_db"] = float("inf")
    if issue == "weak_range":
        q["pitch_mm"] = 0.0
    if issue == "incomplete":
        q["acquisition"].pop("run_id")
    if issue == "preview":
        q["step_deg"] = q["acquisition"]["step_deg"] = 1.0
    if issue == "simulator":
        q["acquisition"]["serial"] = "SIM-E2"
    with pytest.raises(ValueError):
        collect_reference("Test", "train", 220, q)


def test_id_case_cannot_inflate_specimen_count():
    samples = refs()
    samples[4] = replace(samples[4], sample_id=samples[0].sample_id.upper())
    with pytest.raises(ValueError):
        fit_scale(samples, model()["signature"])
    samples = refs()
    samples[2] = replace(samples[2], sample_id="=INVALID")
    with pytest.raises(ValueError):
        fit_scale(samples, model()["signature"])

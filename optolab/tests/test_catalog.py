import json

import numpy as np
import pytest

from optolab import catalog, alignment, reports


def fixture(folder, i=1, delta=0.0, synthetic=False):
    folder.mkdir()
    xyz = np.arange(-10, 10, 0.2, dtype=float)
    z = np.zeros((len(xyz), len(xyz)))
    z[10:40, 10:40] = 20 + delta
    z[13:17, 16:20] = np.nan
    v = float(np.nansum(z) * 0.2**2)
    a = dict(
        serial="SIM-TEST" if synthetic else "OFFLINE-FIXTURE",
        exposure_us=2000,
        gain_db=0,
        status="complete",
        mode="measure",
        run_id=f"sample-{i}",
        step_deg=0.5,
        positions=720,
        completed=720,
        calibration_id="test-cal",
        synthetic=synthetic,
        controller="E6",
        controller_record="E6 SO 12000 11999 14400 0720 018 0041 0",
    )
    data = dict(
        algorithm="E6",
        height_mm3=v,
        slices_mm3=v,
        mesh_mm3=v,
        volume_cm3=v / 1000,
        pitch_mm=0.2,
        missing_fraction=np.isnan(z).mean(),
        spread_pct=0.0,
        step_deg=0.5,
        support_mm=0.26,
        radius_mm=15,
        angular_support=True,
        positions=720,
        assessment="simulation" if synthetic else "measured",
        base_tolerance_mm=0.05,
        acquisition=a,
        synthetic=synthetic,
        warnings=[],
        replayed=False,
        elapsed_s=1.2,
    )
    (folder / "report.json").write_text(json.dumps(data), "utf8")
    np.savez_compressed(
        folder / "height.npz", height_mm=z, x_mm=xyz, y_mm=xyz, domain=np.ones(z.shape, bool)
    )
    return data


def update(folder, **kw):
    path = folder / "report.json"
    d = json.loads(path.read_text("utf8"))
    d.update(kw)
    path.write_text(json.dumps(d), "utf8")
    return d


def test_count_independent_uncorrected_results_and_restore(tmp_path):
    for i in range(1, 5):
        fixture(tmp_path / str(i), i, i)
    fixture(tmp_path / "copy", 1, 1)
    fixture(tmp_path / "replay", 1, 1)
    update(tmp_path / "replay", replayed=True)
    fixture(tmp_path / "alert", 9, 19)
    update(tmp_path / "alert", warnings=["位置不稳定"])
    update(tmp_path / "1", display_cm3=99.0, correction=dict(applied=True))
    (tmp_path / "stopped").mkdir()
    (tmp_path / "stopped" / "session.json").write_text(
        json.dumps({"status": "stopped", "completed": 2}), "utf8"
    )
    c = catalog.Catalog.open(tmp_path)
    assert len(c.records) == 7 and len(c.problems) == 1
    r = catalog.summarize(c.records, range(7), reference=0.75)
    assert len(r.counted) == 4 and len(r.excluded) == 3
    assert sorted(r.excluded.values()) == sorted(["同圈复算", "重复采集记录", "需复核"])
    values = np.array([21, 22, 23, 24]) * 0.2**2 * 884 / 1000
    assert r.mean == pytest.approx(values.mean())
    assert r.deviation == pytest.approx(values.std(ddof=1))
    assert r.rmse == pytest.approx(np.sqrt(np.mean((values - 0.75) ** 2)))
    assert r.bias_pct == pytest.approx(100 * (values.mean() / 0.75 - 1))
    out = reports.save_series(tmp_path, c, "<svg onload=alert(1)>", r)
    assert "<svg onload" not in (out / "实验报告.html").read_text("utf8")
    plan = catalog.read_json(out / "复测方案.json")
    assert catalog.resolve_selection(c, plan)[1] == r
    assert catalog.summarize(c.records, [0, 0]).deviation is None
    plan["records"][0]["relative"] = "../x"
    with pytest.raises(ValueError):
        catalog.resolve_selection(c, plan)
    update(tmp_path / "1", display_cm3=1.0)
    with pytest.raises(ValueError, match="刷新"):
        reports.save_series(tmp_path, c, "过期分组", r)


@pytest.mark.parametrize(
    "key",
    ["run", "replay", "algorithm", "calibration", "gain", "exposure", "fake", "aborted", "source"],
)
def test_incomparable_observations_cannot_count_twice(tmp_path, key):
    fixture(tmp_path / "a", 1)
    changed = fixture(tmp_path / "b", 2, 1, synthetic=key == "fake")
    if key == "replay":
        changed["replayed"] = True
    elif key == "algorithm":
        changed["algorithm"] = "E5"
    elif key == "source":
        changed["acquisition"].pop("serial")
    elif key != "fake":
        field, value = dict(
            run=("run_id", "sample-1"),
            calibration=("calibration_id", "other"),
            gain=("gain_db", 5),
            exposure=("exposure_us", 1000),
            aborted=("status", "aborted"),
        )[key]
        changed["acquisition"][field] = value
    update(tmp_path / "b", **changed)
    c = catalog.Catalog.open(tmp_path)
    q = catalog.summarize(c.records, [0, 1])
    assert len(q.counted) < 2 and q.deviation is None and q.note
    if key == "fake":
        with pytest.raises(ValueError):
            alignment.check_pair(*c.records)


@pytest.mark.parametrize(
    "bad",
    [
        {"synthetic": True},
        {"synthetic": "false"},
        {"replayed": "false"},
        {"volume_cm3": 99.0},
        {"warnings": "error"},
        {"pitch_mm": 0.0},
        {"height_mm3": -2.0},
        {"spread_pct": 3.0},
        {"missing_fraction": 1.2},
        {"mesh_mm3": float("inf")},
        {"elapsed_s": float("nan")},
        {"truth_mm3": 5.0},
        {"algorithm": ""},
    ],
)
def test_malformed_report_is_listed_not_loaded(tmp_path, bad):
    folder = tmp_path / "坏报告"
    fixture(folder)
    update(folder, **bad)
    c = catalog.Catalog.open(tmp_path)
    assert not c.records and c.problems[0].kind == "报告无效"


@pytest.mark.parametrize(
    "key", ["z", "areas", "x", "y", "image", "bytes", "dtype", "columns", "excess", "marker"]
)
def test_npz_exact_sheet_or_reject(tmp_path, key):
    folder = tmp_path / "probe"
    fixture(folder)
    r = catalog.load_record(folder)
    grid = alignment.load_sheet(r)
    assert np.isnan(grid.z).sum() == 16 and np.count_nonzero(grid.z == 0) > 0
    path = folder / "height.npz"
    with np.load(path, allow_pickle=False) as raw:
        items = {k: raw[k] for k in raw.files}
    if key == "z":
        items["height_mm"][20, 20] = 55
    if key == "areas":
        items["domain"][0, 0] = False
    if key == "x":
        items["x_mm"] = items["x_mm"][::-1]
    if key == "y":
        items["y_mm"][1] = np.inf
    if key == "image":
        items.pop("domain")
    if key == "marker":
        items["height_mm"][13:17, 16:20] = 0
    if key == "dtype":
        items["height_mm"] = np.array([object()], dtype=object)
    if key == "columns":
        items["x_mm"] = items["x_mm"][:, None]
    if key == "excess":
        items.update({f"a{j}": np.array([1]) for j in range(9)})
    np.savez(path, **items)
    if key == "bytes":
        path.write_bytes(b"bad")
    with pytest.raises(ValueError):
        alignment.load_sheet(r)


def test_file_and_spreadsheet_output_hygiene(tmp_path):
    for dangerous in [" =cmd", "@test", "+12", "-15"]:
        assert reports.safe_cell(dangerous).startswith("'")
    assert reports.safe_cell(-12.0) == -12.0
    with pytest.raises(OSError):
        with reports.destination(tmp_path, "测试") as (stage, _):
            (stage / "temp.txt").write_text("partial")
            raise OSError()
    assert not list(tmp_path.iterdir())

"""Boundary cases for the non-pausing 600 s clock and independent specimen records."""

import csv
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.competition import Contest, TimeLimit
from opto3d.scanning.devices import Cancel, Controller
from opto3d.station.training import VirtualBoard


class Clock:
    def __init__(self):
        self.wall = 1798300000.0
        self.mono = 1.0

    def elapse(self, t):
        self.wall += t
        self.mono += t

    def start(self, path, synthetic=False):
        return Contest(path, synthetic, wall=lambda: self.wall, ticks=lambda: self.mono)


def result(id, *, synthetic=False, replay=False, warnings=()):
    return SimpleNamespace(
        folder=Path(f"run{id}"),
        report=dict(
            source=str(id),
            synthetic=synthetic,
            replayed=replay,
            acquisition=dict(
                status="complete", mode="measure", synthetic=synthetic, run_id=str(id)
            ),
            volume_cm3=110 + id,
            slices_mm3=110010,
            mesh_mm3=110090,
            spread_pct=0.1,
            missing_fraction=0.0,
            warnings=list(warnings),
        ),
    )


@pytest.fixture(autouse=True)
def isolate_pdf(monkeypatch):
    monkeypatch.setattr("opto3d.station.reporting.contest_report", lambda *args: None)


def test_three_workpieces_elapsed_includes_wait_and_retry(tmp_path):
    clock = Clock()
    c = clock.start(tmp_path)
    options = {"signature": "current", "step": 0.5}
    c.start(tmp_path / "比赛", options)
    with pytest.raises(RuntimeError):
        c.start(tmp_path / "比赛", options)
    clock.elapse(2)
    with pytest.raises(ValueError):
        c.begin_piece(dict(options, step=1))
    c.begin_piece(options)
    clock.elapse(8)
    c.accept(result(1))
    clock.elapse(50)
    c.begin_piece(options, True)
    clock.elapse(14)
    c.fail("manual cancel")
    assert c.snapshot()["items"][0]["raw_cm3"] == 111
    c.begin_piece(options, True)
    clock.elapse(4)
    c.accept(result(2))
    for i in (3, 4):
        c.begin_piece(options)
        clock.elapse(5)
        c.accept(result(i))
        clock.elapse(20)
    q = c.snapshot()
    assert q["elapsed_s"] == 108 and q["status"] == "complete" and q["attempts"] == 5
    assert [row["raw_cm3"] for row in q["items"]] == [112, 113, 114]
    with (c.folder / "三件汇总.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 4 and all(r[0] == "现场" for r in rows[1:])
    assert clock.start(tmp_path).snapshot() == q
    with pytest.raises(RuntimeError):
        c.begin_piece(options)


def test_late_piece_and_recovery(tmp_path):
    t = Clock()
    c = t.start(tmp_path)
    c.start(tmp_path, {})
    c.begin_piece({})
    t.elapse(14)
    t.mono = 0
    c = t.start(tmp_path)
    assert c.running and c.snapshot()["pending"] is None and c.snapshot()["attempts"] == 1
    t.elapse(585.9)
    assert c.snapshot()["remaining_s"] == pytest.approx(0.1, abs=0.001)
    c.begin_piece({})
    t.elapse(0.1)
    with pytest.raises(TimeLimit):
        c.accept(result(5))
    c.fail("timeout")
    assert c.snapshot()["status"] == "timeout" and not c.data["items"]


def test_expiry_during_laser_command_requests_abort_before_file_export(tmp_path):
    t = Clock()
    c = t.start(tmp_path)
    c.start(tmp_path, {})
    c.begin_piece({})
    token = Cancel()
    token.deadline_check = c.check
    v = VirtualBoard()
    ctrl = Controller(v, token)
    ctrl.identify()
    with pytest.raises(TimeLimit):
        with ctrl.turn(0.5):
            ctrl._ask("A")
            t.elapse(600)
            ctrl._ask("OFF")
    assert v.log[-1] == "!" and v.phase == "idle" and "STEP" not in v.log
    c.fail("expired")
    assert c.data["status"] == "timeout"


@pytest.mark.parametrize(
    "bad", ["simulated", "reused", "replayed", "unfinished", "invalid", "no_id"]
)
def test_no_automatic_reuse_or_simulated_scores(tmp_path, bad):
    t = Clock()
    c = t.start(tmp_path)
    c.start(tmp_path, {})
    c.begin_piece({})
    c.accept(result(1))
    c.begin_piece({})
    invalid = result(
        1 if bad == "reused" else 2, synthetic=bad == "simulated", replay=bad == "replayed"
    )
    if bad == "unfinished":
        invalid.report["acquisition"]["status"] = "incomplete"
    if bad == "invalid":
        invalid.report["volume_cm3"] = float("nan")
    if bad == "no_id":
        invalid.report["acquisition"]["run_id"] = None
    with pytest.raises(ValueError):
        c.accept(invalid)
    assert len(c.snapshot()["items"]) == 1
    c.fail("rejected")
    c.finish("aborted")
    assert c.snapshot()["status"] == "aborted"


def test_restart_never_resets_deadline_or_turns_on_devices(tmp_path):
    t = Clock()
    c = t.start(tmp_path)
    c.start(tmp_path, {})
    t.elapse(601)
    after = t.start(tmp_path)
    assert after.snapshot()["status"] == "timeout"
    after.start(tmp_path, {})
    t.elapse(50)
    after.begin_piece({})
    t.wall -= 38
    restarted = t.start(tmp_path)
    assert restarted.snapshot()["status"] == "clock_error"
    assert not restarted.running
    assert t.start(tmp_path, True).snapshot() is None


def test_review_is_not_a_clean_result(tmp_path):
    clock = Clock()
    c = clock.start(tmp_path)
    c.start(tmp_path, {})
    for i in range(3):
        c.begin_piece({})
        c.accept(result(i, warnings=["缺测"] if i == 1 else []))
    assert c.data["status"] == "review"
    assert "缺测" in (c.folder / "三件汇总.csv").read_text("utf-8-sig")


@pytest.mark.parametrize("lock", ["csv", "pdf", "both_attempts"])
def test_locked_summary_never_duplicates_a_score(tmp_path, monkeypatch, lock):
    import opto3d.station.competition as app

    clock = Clock()
    c = clock.start(tmp_path)
    c.start(tmp_path, {})
    old = app.write_text

    def block(name, text):
        if lock == "both_attempts" or (lock == "csv" and Path(name).parent == c.folder):
            raise PermissionError("in use")
        return old(name, text)

    def render(d, folder):
        if lock == "pdf" and folder == c.folder:
            return None
        return old(folder / "三件汇总.pdf", "updated")

    (c.folder / "三件汇总.pdf").write_bytes(b"previous")
    monkeypatch.setattr(app, "write_text", block)
    monkeypatch.setattr("opto3d.station.reporting.contest_report", render)
    c.begin_piece({})
    clock.elapse(1)
    c.accept(result(1))
    q = clock.start(tmp_path).snapshot()
    assert len(q["items"]) == 1 and q["attempts"] == 1 and q["pending"] is None
    if lock == "both_attempts":
        assert "round.json" in q["export_note"]
    else:
        assert "副本" in q["export_note"] and q["export_folder"] != q["folder"]
        assert Path(q["export_folder"], "三件汇总.csv").is_file()
        assert Path(q["export_folder"], "三件汇总.pdf").read_text() == "updated"
        assert (c.folder / "三件汇总.pdf").read_bytes() == b"previous"


@pytest.mark.parametrize(
    "change", ["missing", "negative", "corrupt_item", "wrong_totals", "wrong_path"]
)
def test_corrupt_round_never_restarts(tmp_path, change):
    clock = Clock()
    c = clock.start(tmp_path)
    c.start(tmp_path, {})
    c.begin_piece({})
    clock.elapse(5)
    c.accept(result(1))
    d = c.data
    if change == "missing":
        d.pop("pending")
    if change == "negative":
        d["last_s"] = -1
    if change == "corrupt_item":
        d["items"][0].pop("value_cm3")
    if change == "wrong_totals":
        d["status"] = "complete"
    if change == "wrong_path":
        d["export_subfolder"] = "../other"
    path = c.folder / "round.json"
    path.write_text(json.dumps(d), "utf8")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        clock.start(tmp_path)
    assert path.read_bytes() == before

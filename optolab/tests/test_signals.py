import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from optolab.signals import FrameSet, Stripe, Line, collect, measure_folder, rank
from optolab.reports import save_stripes


def single(exposure, points, saturated, covered, gain=0.0, serial="TEST", kind="single"):
    return Stripe(
        FrameSet(Path("."), kind, exposure, gain, serial, False),
        (Line(points, saturated, 80.0, covered, 0, False, 25.0),),
    )


def test_no_preference_for_a_clipped_duplicate_ridge():
    rows = [
        single(1000, 142, 0, 144),
        single(2000, 1003, 0.002, 896),
        single(5000, 1024, 0.185, 914),
        single(10000, 998, 0.647, 880),
        single(20000, 1514, 0.701, 996),
    ]
    assert rank(rows).index == 1
    assert rank(rows[::-1]).index == 3
    assert rank(rows[:1]).index is None
    assert rank([rows[-1], rows[0]]).index is None
    assert rank([rows[0], single(1000, 100, 0.0, 150)]).index is None
    assert rank(rows[2:]).index is None
    assert rank([]).index is None


@pytest.mark.parametrize(
    "changes", [dict(gain=1), dict(gain=None), dict(serial="OTHER"), dict(kind="scan")]
)
def test_mixed_settings_have_no_candidate(changes):
    assert rank([single(1000, 800, 0.0, 600), single(2000, 900, 0.0, 630, **changes)]).index is None


def test_one_clipped_channel_vetoes_the_pair():
    q = [single(500, 800, 0, 600), single(1000, 800, 0, 600), single(2000, 800, 0, 600)]
    for i, v in enumerate(q):
        v.channels += (Line((10, 790, 800)[i], (0.0, 0.05, 0.051)[i], 25.0, 600, 30, True, 20.0),)
    rec = rank(q)
    assert rec.index == 1 and "边缘" in rec.reason


def make_frames(folder, time, amp, broken=False):
    y, x = np.mgrid[0:184, 0:330]
    dark = np.full((184, 330, 3), 22, "u1")
    on = dark.copy()
    raw = np.rint(amp * np.exp(-0.5 * ((y - 33 - x * 0.33) / 2.1) ** 2))
    on[:, :, 2] = (22 + raw).clip(0, 255).astype("u1")
    if broken:
        on[:, 100:130] = 22
    for tag, data in [("off", dark), ("on", on)]:
        f = folder / f"synthetic_{tag}_{time}us.png"
        f.write_bytes(cv2.imencode(".png", data)[1].tobytes())
        f.with_suffix(".json").write_text(
            json.dumps(
                dict(exposure_time_us=time, serial_number="TEST", gain_db=0, synthetic=True)
            ),
            encoding="utf8",
        )


def test_real_extraction_on_generated_images(tmp_path):
    for t, amp in ((2000, 175), (1000, 0), (5000, 365)):
        make_frames(tmp_path, t, amp)
    rows, reco = measure_folder(tmp_path)
    assert len(rows) == 3 and rows[0].reason == "信号不足"
    assert rows[-1].channels[0].saturated > 0.7
    assert reco.index == 1 and rows[1].channels[0].points > 220
    out = save_stripes(tmp_path, rows, reco)
    assert (out / "实验报告.html").is_file()
    make_frames(tmp_path, 2000, 175, True)
    changed, _ = measure_folder(tmp_path)
    assert changed[1].channels[0].longest_gap > 18


def test_mismatched_dark_frame_metadata_and_digest(tmp_path):
    make_frames(tmp_path, 1500, 160)
    p = tmp_path / "synthetic_off_1500us.json"
    p.write_text(json.dumps(dict(exposure_time_us=2000, gain_db=0)), "utf8")
    with pytest.raises(ValueError, match="不一致"):
        collect(tmp_path)
    (tmp_path / "synthetic_off_1500us.png").unlink()
    with pytest.raises(ValueError, match="暗场"):
        collect(tmp_path)


def test_triplet_digest_rejection(tmp_path):
    hashes = {}
    for i, key in enumerate(["off", "a", "b"]):
        f = tmp_path / (key + ".bmp")
        f.write_bytes(cv2.imencode(".bmp", np.full((64, 64), i, "u1"))[1].tobytes())
        hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    (tmp_path / "triplet.json").write_text(
        json.dumps(
            dict(
                status="complete",
                acquisition_algorithm="E6",
                synthetic=True,
                serial="TEST",
                exposure_us=1000,
                gain_db=0,
                frame_numbers=[1, 2, 3],
                images_sha256=hashes,
            )
        ),
        "utf8",
    )
    assert len(measure_folder(tmp_path)[0]) == 1
    (tmp_path / "b.bmp").write_bytes((tmp_path / "a.bmp").read_bytes())
    with pytest.raises(ValueError, match="校验"):
        measure_folder(tmp_path)

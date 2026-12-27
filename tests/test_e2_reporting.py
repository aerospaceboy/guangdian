"""Check the printable optical target on actual PDF pixels and data-preserving errors."""

import shutil
import subprocess
import sys
import os
from pathlib import Path
import numpy as np
import cv2
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station import reporting
from opto3d.station.rotation import tag_dictionary, TAGS


def test_target_pdf_scale_positions_and_orientation(tmp_path):
    pytest.importorskip("reportlab")
    if shutil.which("pdftoppm") is None:
        pytest.skip("Poppler is needed for print scale regression")
    try:
        pdf = reporting.plate(tmp_path / "target.pdf")
    except FileNotFoundError as exc:
        if os.name != "nt":
            pytest.skip(str(exc))
        raise
    assert pdf.read_bytes().startswith(b"%PDF")
    # 254 dpi is exactly ten samples per millimetre. Use ASCII relative paths
    # so that even older Poppler builds run from a Chinese workspace.
    subprocess.run(
        ["pdftoppm", "-singlefile", "-r", "254", "-png", pdf.name, "page"],
        cwd=tmp_path,
        check=True,
        timeout=25,
    )
    gray = cv2.imdecode(np.fromfile(tmp_path / "page.png", np.uint8), cv2.IMREAD_GRAYSCALE)
    assert abs(gray.shape[0] - 2970) <= 1 and abs(gray.shape[1] - 2100) <= 1
    corners, ids, _ = cv2.aruco.ArucoDetector(tag_dictionary()).detectMarkers(gray)
    assert len(ids) == 5 and set(ids.ravel()) == set(TAGS)
    origin = np.array([1050, 160 * 254 / 72 + 580])
    for tag, poly in zip(ids.ravel(), corners):
        center = np.array(TAGS[tag]) * 10 + origin
        # Ordered corners prove that no ID is rotated or mirrored in the print.
        expected = center + np.array([[-150, -150], [150, -150], [150, 150], [-150, 150]])
        assert np.max(abs(expected - poly[0])) <= 2
    y = round(531 * 254 / 72)
    line = np.flatnonzero(gray[y, :] < 190)
    assert abs(int(line[-1] - line[0]) - 1000) <= 5


def test_report_failure_preserves_primary_result(tmp_path, monkeypatch):
    raw = tmp_path / "report.json"
    raw.write_bytes(b'{"ok":true}')

    def failure(*args):
        raise OSError("FONT_OR_PDF_BUSY")

    monkeypatch.setattr(reporting, "_render", failure)
    assert reporting.measurement_report({}, tmp_path) is None
    assert "FONT_OR_PDF_BUSY" in (tmp_path / "报告导出提示.txt").read_text("utf8")
    assert raw.read_bytes() == b'{"ok":true}'

"""Compatibility imports for previous offline checks and notebooks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from opto3d.simulation import TRUTHS, geometry, scan, surface

__all__ = ["TRUTHS", "geometry", "scan", "surface"]

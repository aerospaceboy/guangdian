"""OptoLab. Standalone, read-only analysis tools for Opto3D measurement files."""

from pathlib import Path
import sys

VERSION = "1.2"
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
LAB_DIST = ROOT / "dist" / f"Lab{VERSION}"
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(ROOT / "src"))

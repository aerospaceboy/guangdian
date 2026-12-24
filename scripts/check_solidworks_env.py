"""Check local SolidWorks installation, COM API connection, templates, and Python environment."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.cad.sw_session import SolidWorksError, SolidWorksSession


def main() -> int:
    print("=" * 72)
    print("Opto3D CAD - SolidWorks COM API Environment Check")
    print("=" * 72)
    print(f"Python Executable : {sys.executable} ({sys.version.split()[0]})")

    try:
        with SolidWorksSession() as sw:
            info = sw.get_info()
            print(f"[OK] RevisionNumber        : {info.revision_number}")
            print(f"[OK] ExecutablePath        : {info.executable_path}")
            print(f"[OK] ProcessID             : {info.process_id}")
            print(
                f"[OK] Default Part Template : {info.default_part_template} "
                f"(exists={os.path.exists(info.default_part_template)})"
            )
            print(
                f"[OK] Default Asm  Template : {info.default_assembly_template} "
                f"(exists={os.path.exists(info.default_assembly_template)})"
            )
            print(
                f"[OK] Default Drw  Template : {info.default_drawing_template} "
                f"(exists={os.path.exists(info.default_drawing_template)})"
            )
            print(f"[INFO] ActiveDoc (untouched): {info.active_doc_title}")
            return 0
    except SolidWorksError as exc:
        print(f"[FAIL] {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

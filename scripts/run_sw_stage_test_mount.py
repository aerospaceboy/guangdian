"""Build the 3D-printable competition test mount via SolidWorks COM API, export SLDPRT+STL, reopen & verify."""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.cad.competition_parts import TestMountSpec, build_competition_test_mount
from opto3d.cad.part_builder import ParametricPartBuilder
from opto3d.cad.sw_session import SolidWorksSession


def inspect_stl_file(stl_path: Path) -> dict[str, object]:
    """Parse binary or ASCII STL to independently verify triangle count and bounding box."""
    data = stl_path.read_bytes()
    if len(data) >= 84:
        tri_count = struct.unpack("<I", data[80:84])[0]
        if 84 + tri_count * 50 == len(data):
            dtype = np.dtype(
                [
                    ("normal", "<f4", (3,)),
                    ("v1", "<f4", (3,)),
                    ("v2", "<f4", (3,)),
                    ("v3", "<f4", (3,)),
                    ("attr", "<u2"),
                ]
            )
            tris = np.frombuffer(data, dtype=dtype, offset=84, count=tri_count)
            verts = np.vstack([tris["v1"], tris["v2"], tris["v3"]])
            vmin = verts.min(axis=0)
            vmax = verts.max(axis=0)
            return {
                "format": "binary",
                "file_bytes": len(data),
                "triangles": int(tri_count),
                "bbox_size": [float(x) for x in (vmax - vmin)],
            }
    # ASCII STL fallback
    text = data.decode("utf-8", errors="ignore")
    tri_count = text.count("facet normal")
    return {
        "format": "ascii",
        "file_bytes": len(data),
        "triangles": int(tri_count),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & verify Opto3D competition test mount in SolidWorks.")
    parser.add_argument("--out-dir", default="cad/generated", help="Output directory inside project.")
    parser.add_argument("--name", default="Opto3D_Laser_Stage_Test_Mount", help="Base filename without extension.")
    parser.add_argument("--keep-open", action="store_true", help="Keep the reopened part visible in SolidWorks.")
    args = parser.parse_args()

    out_dir = (ROOT / args.out_dir).resolve()
    sldprt_path = out_dir / f"{args.name}.SLDPRT"
    stl_path = out_dir / f"{args.name}.STL"
    report_path = out_dir / f"{args.name}_verification.json"

    spec = TestMountSpec()

    with SolidWorksSession() as sw:
        info = sw.get_info()
        original_active = info.active_doc_title
        print(f"[1/5] Connected to SolidWorks {info.revision_number} (PID={info.process_id})")
        print(f"      Existing user document preserved untouched: {original_active}")

        doc = sw.new_part()
        try:
            builder = ParametricPartBuilder(sw, doc)
            print(f"[2/5] Standard planes discovered: {builder.standard_planes}")
            build_competition_test_mount(builder, spec)
            print("[3/5] Built all 8 parametric primitives (box, cylinder, ring, through-holes, blind hole, grooves, fillets, chamfer).")

            saved_prt = sw.save_document(doc, sldprt_path)
            saved_stl = sw.save_document(doc, stl_path)
            print(f"      Saved SLDPRT : {saved_prt} ({saved_prt.stat().st_size} bytes)")
            print(f"      Exported STL : {saved_stl} ({saved_stl.stat().st_size} bytes)")
        finally:
            sw.close_document(doc)

        # Reopen from disk to perform independent post-save API verification
        print("[4/5] Reopening saved SLDPRT from disk for independent API verification...")
        reopened = sw.open_part(sldprt_path, silent=True)
        try:
            ver = ParametricPartBuilder.verify_part_document(reopened)
        finally:
            if not args.keep_open:
                sw.close_document(reopened)

        if original_active and not args.keep_open:
            sw.activate_document(original_active)

    stl_info = inspect_stl_file(stl_path)
    expected_xyz = spec.expected_size_xyz_mm
    expected_vol = spec.analytical_volume_mm3
    vol_err_mm3 = abs(ver.volume_mm3 - expected_vol)
    vol_err_pct = (vol_err_mm3 / expected_vol) * 100.0
    dim_err_mm = tuple(abs(a - b) for a, b in zip(ver.size_xyz_mm, expected_xyz))

    print("[5/5] Verification Results (from reopened SLDPRT):")
    print(f"      Solid Body Count : {ver.solid_body_count} (expected: 1)")
    print(
        f"      Bounding Box (mm): ({ver.size_xyz_mm[0]:.3f}, {ver.size_xyz_mm[1]:.3f}, {ver.size_xyz_mm[2]:.3f}) "
        f"| expected: {expected_xyz} | max dim err: {max(dim_err_mm):.4f} mm"
    )
    print(
        f"      Volume (mm^3)    : {ver.volume_mm3:.2f} | analytical: {expected_vol:.2f} "
        f"| diff: {vol_err_mm3:.2f} mm^3 ({vol_err_pct:.4f}%)"
    )
    print(f"      Surface Area     : {ver.surface_area_mm2:.2f} mm^2")
    print(
        f"      Center of Mass   : ({ver.center_of_mass_mm[0]:.3f}, {ver.center_of_mass_mm[1]:.3f}, {ver.center_of_mass_mm[2]:.3f}) mm"
    )
    print(f"      STL Verification : {stl_info}")

    report = {
        "solidworks_revision": info.revision_number,
        "sldprt_path": str(sldprt_path),
        "stl_path": str(stl_path),
        "solid_body_count": ver.solid_body_count,
        "expected_size_xyz_mm": list(expected_xyz),
        "measured_size_xyz_mm": [round(x, 4) for x in ver.size_xyz_mm],
        "max_dim_error_mm": round(max(dim_err_mm), 5),
        "analytical_volume_mm3": round(expected_vol, 3),
        "measured_volume_mm3": round(ver.volume_mm3, 3),
        "volume_error_pct": round(vol_err_pct, 5),
        "surface_area_mm2": round(ver.surface_area_mm2, 3),
        "center_of_mass_mm": [round(x, 4) for x in ver.center_of_mass_mm],
        "stl_info": stl_info,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"      Report JSON      : {report_path}")

    assert ver.solid_body_count == 1, f"Expected 1 solid body, got {ver.solid_body_count}"
    assert max(dim_err_mm) < 0.05, f"Bounding box error too large: {dim_err_mm}"
    assert vol_err_pct < 0.05, f"Volume error too large: {vol_err_pct:.4f}%"
    print("\n[PASS] SolidWorks COM API modeling, STL export, and reopen verification SUCCEEDED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

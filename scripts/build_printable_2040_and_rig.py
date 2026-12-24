"""Build 3D-printable 2040 beam & corner bracket, verify in SolidWorks, assemble full desktop rig, and export 3MF."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from PIL import Image
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.cad.assembly_builder import ComponentPlacement, build_and_verify_assembly
from opto3d.cad.batch1_parts import build_printable_2040_beam, build_printable_2040_corner_bracket
from opto3d.cad.part_builder import ParametricPartBuilder
from opto3d.cad.sw_session import SolidWorksSession


def _bmp_to_png(bmp_path: Path) -> Path:
    png_path = bmp_path.with_suffix(".png")
    with Image.open(bmp_path) as im:
        im.save(png_path, format="PNG")
    bmp_path.unlink(missing_ok=True)
    return png_path


def main() -> int:
    params = yaml.safe_load((ROOT / "config" / "mech_params_batch1.yaml").read_text(encoding="utf-8"))
    out_dir = (ROOT / "cad" / "batch1_proto").resolve()
    ref_dir = (out_dir / "ref").resolve()
    shots_dir = (out_dir / "screenshots").resolve()

    built: dict[str, dict[str, object]] = {}

    with SolidWorksSession() as sw:
        info = sw.get_info()
        print(f"Connected to SolidWorks {info.revision_number} (PID={info.process_id})")

        jobs = [
            ("B1_08_Printable_2040_Beam_240mm_Proto", lambda b: build_printable_2040_beam(b, params, length_mm=240.0)),
            ("B1_09_Printable_2040_Corner_Bracket_Proto", lambda b: build_printable_2040_corner_bracket(b, params)),
        ]

        for name, fn in jobs:
            prt = out_dir / f"{name}.SLDPRT"
            stp = out_dir / f"{name}.STEP"
            stl = out_dir / f"{name}.STL"
            bmp = shots_dir / f"{name}.bmp"

            doc = sw.new_part()
            try:
                builder = ParametricPartBuilder(sw, doc)
                fn(builder)
                sw.save_document(doc, prt)
                sw.save_document(doc, stp)
                sw.save_document(doc, stl)
            finally:
                sw.close_document(doc)

            reopened = sw.open_part(prt, silent=True)
            try:
                ver = ParametricPartBuilder.verify_part_document(reopened)
                sw.save_viewport_screenshot(reopened, bmp, width=1280, height=960)
            finally:
                sw.close_document(reopened)

            png = _bmp_to_png(bmp)
            pla_g = round((ver.volume_mm3 / 1000.0) * 0.65, 1)
            assert ver.solid_body_count == 1
            assert ver.feature_error_count == 0
            built[name] = {
                "sldprt": str(prt),
                "step": str(stp),
                "stl": str(stl),
                "screenshot_png": str(png),
                "size_xyz_mm": [round(v, 2) for v in ver.size_xyz_mm],
                "volume_mm3": round(ver.volume_mm3, 1),
                "pla_mass_est_g": pla_g,
            }
            print(
                f"  [OK] {name:<42} | Bodies={ver.solid_body_count} | Errs={ver.feature_error_count} "
                f"| Size={ver.size_xyz_mm[0]:.1f}x{ver.size_xyz_mm[1]:.1f}x{ver.size_xyz_mm[2]:.1f}mm "
                f"| Vol={ver.volume_mm3:.1f}mm3 (~{pla_g}g PLA)"
            )

        # Assemble FULL 100% 3D-printable desktop gantry rig:
        # Upright left/right feet @ X = +/-130 mm (base Z=0, socket bottom Z=4)
        # Vertical 240mm beams standing inside feet: X = +/-130 mm, Z in [4.5, 244.5]
        #   Beam local: X in [-120, +120], Y in [-20, +20], Z in [0, 20]
        #   Rotate ry = -90 deg -> local +X goes to +Z, local +Z goes to -X!
        #   So beam sits at X in [tx-20, tx], Z in [tz-120, tz+120] -> put left at tx=-120 (X in [-140,-120]), right at tx=+140 (X in [120,140]), tz=124.5 (Z in [4.5, 244.5])
        # Horizontal 240mm crossbar spanning between uprights: X in [-120, +120], Z in [224.5, 244.5]
        #   Wait: beam top face (with grooves) is at local Z=20! So horizontal crossbar sits at Z_base=224.5 -> top face Z=244.5!
        #   Left corner bracket (local X in [0,56], Z in [0,56]) mounted under crossbar on left upright inner face (X=-120, Z=224.5 -> rotated ry=+90 or rz=180?):
        #   Simpler: crossbar at Z in [204.5, 224.5] (Z_top=224.5), brackets sitting at X=-120..+120 UNDER crossbar!
        #   Let's check exact coordinates so ZERO interference occurs:
        #   - Left Foot  : X_center = -130, Z = 0 -> socket X in [-140.2, -119.8], Y in [-20.2, +20.2], Z in [4, 50]
        #   - Right Foot : X_center = +130, Z = 0 -> socket X in [+119.8, +140.2], Y in [-20.2, +20.2], Z in [4, 50]
        #   - Left Upright (ry=-90): tx = -120.0 -> X in [-140, -120], Y in [-20, +20], tz = 125.0 -> Z in [5, 245]
        #   - Right Upright (ry=-90): tx = +140.0 -> X in [+120, +140], Y in [-20, +20], tz = 125.0 -> Z in [5, 245]
        #   - Horizontal Crossbar (rx=0, ry=0): tx = 0, ty = 0, tz = 225.0 -> X in [-120, +120], Y in [-20, +20], Z in [225, 245] (top face Z=245!)
        #   - Left Corner Bracket (under crossbar, hugging X=-120 & Z=225):
        #     Bracket local has X in [0, 56], Z in [0, 56]. Rotate rx=180 -> X in [0, 56], Z in [-56, 0]!
        #     Place at tx = -119.8, tz = 224.8 -> X in [-119.8, -63.8], Z in [168.8, 224.8] (0.2 mm clear of left upright & crossbar!)
        #   - Right Corner Bracket: Rotate rx=180, rz=180 (i.e. ry=180) -> X in [-56, 0], Z in [-56, 0]!
        #     Place at tx = +119.8, tz = 224.8 -> X in [63.8, 119.8], Z in [168.8, 224.8]
        #   - Camera Base mounted on crossbar top face Z = 245.0 -> X = 0, Z = 245.0 (pivot at Z = 245 + 46 = 291!)
        #   - Left/Right Laser Yokes mounted on crossbar top face Z = 245.0 -> X = +/-70.0!
        z_top = 245.0
        cam_pitch = 50.0
        rad_c = math.radians(cam_pitch)
        cam_cradle_ty = 26.0 * math.sin(rad_c)
        cam_cradle_tz = (z_top + 46.0) - 26.0 * math.cos(rad_c)
        cam_body_ty = cam_cradle_ty - 6.2 * math.sin(rad_c)
        cam_body_tz = cam_cradle_tz + 6.2 * math.cos(rad_c)

        las_pitch = 45.0
        rad_l = math.radians(las_pitch)
        las_pz = -16.0
        las_collar_ty = las_pz * math.sin(rad_l)
        las_collar_tz = (z_top + 42.0) - las_pz * math.cos(rad_l)

        beam_prt = Path(str(built["B1_08_Printable_2040_Beam_240mm_Proto"]["sldprt"]))
        brkt_prt = Path(str(built["B1_09_Printable_2040_Corner_Bracket_Proto"]["sldprt"]))

        placements = [
            # Feet
            ComponentPlacement(out_dir / "B1_05_Temp_Rig_2040_Foot_Proto.SLDPRT", -130.0, 0.0, 0.0),
            ComponentPlacement(out_dir / "B1_05_Temp_Rig_2040_Foot_Proto.SLDPRT", 130.0, 0.0, 0.0),
            # Printable 2040 uprights & crossbar
            ComponentPlacement(beam_prt, -120.0, 0.0, 125.0, ry_deg=-90.0),
            ComponentPlacement(beam_prt, 140.0, 0.0, 125.0, ry_deg=-90.0),
            ComponentPlacement(beam_prt, 0.0, 0.0, 225.0),
            # Printable gusseted corner brackets
            ComponentPlacement(brkt_prt, -119.8, 0.0, 224.8, rx_deg=180.0),
            ComponentPlacement(brkt_prt, 119.8, 0.0, 224.8, ry_deg=180.0),
            # Camera mount + MV-CS016 envelope @ 50 deg
            ComponentPlacement(out_dir / "B1_01_Cam_2040_Base_Proto.SLDPRT", 0.0, 0.0, z_top),
            ComponentPlacement(
                out_dir / "B1_02_Cam_MV_CS016_Cradle_Proto.SLDPRT", 0.0, cam_cradle_ty, cam_cradle_tz, rx_deg=cam_pitch
            ),
            ComponentPlacement(
                ref_dir / "B1_Ref_Camera_MV_CS016_Envelope.SLDPRT", 0.0, cam_body_ty, cam_body_tz, rx_deg=cam_pitch
            ),
            # Left & Right laser mounts @ +/-70 mm, 45 deg
            ComponentPlacement(out_dir / "B1_04_Laser_2040_Yoke_Proto.SLDPRT", -70.0, 0.0, z_top),
            ComponentPlacement(
                out_dir / "B1_03_Laser_Split_Collar_Proto.SLDPRT", -70.0, las_collar_ty, las_collar_tz, rx_deg=las_pitch
            ),
            ComponentPlacement(out_dir / "B1_04_Laser_2040_Yoke_Proto.SLDPRT", 70.0, 0.0, z_top),
            ComponentPlacement(
                out_dir / "B1_03_Laser_Split_Collar_Proto.SLDPRT", 70.0, las_collar_ty, las_collar_tz, rx_deg=las_pitch
            ),
        ]

        print("\n=== Assembling Full 100% 3D-Printable Desktop Gantry Rig (14 Components) ===")
        asm_bmp = shots_dir / "B1_Full_Printable_Desktop_Rig_Proto.bmp"
        asm_res = build_and_verify_assembly(
            sw,
            placements=placements,
            asm_output_path=out_dir / "B1_Full_Printable_Desktop_Rig_Proto.SLDASM",
            step_output_path=out_dir / "B1_Full_Printable_Desktop_Rig_Proto.STEP",
            screenshot_bmp_path=asm_bmp,
        )
        asm_png = _bmp_to_png(asm_bmp)
        asm_res["screenshot_png"] = str(asm_png)
        print(
            f"  [OK] Full Printable Rig | Components={asm_res['component_count']} "
            f"| Interferences={asm_res['interference_count']} | Detail={asm_res['interferences']}"
        )

    out_report = out_dir / "printable_2040_summary.json"
    out_report.write_text(json.dumps({"parts": built, "assembly": asm_res}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Package all 7 Batch 1 STL parts into a single cleanly arranged, flat-oriented Bambu Studio .3mf plate."""

from __future__ import annotations

import math
import struct
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CAD_DIR = ROOT / "cad" / "batch1_proto"
OUT_3MF = CAD_DIR / "Opto3D_Batch1_AllParts_Plate.3mf"


def load_binary_stl(stl_path: Path) -> np.ndarray:
    """Return triangle vertices of shape (N, 3, 3) in mm."""
    data = stl_path.read_bytes()
    tri_count = struct.unpack("<I", data[80:84])[0]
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
    return np.stack([tris["v1"], tris["v2"], tris["v3"]], axis=1).astype(np.float64)


def rotate_vertices(verts: np.ndarray, rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> np.ndarray:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    Rx = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
    Ry = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
    Rz = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
    R = Rz @ Ry @ Rx
    return verts @ R.T


def build_3mf_plate(
    out_path: Path,
    layout: list[tuple[str, str, float, float, float, float, float]],
) -> Path:
    """Build a multi-part 3MF plate where each item is (stl_filename, label, rx, ry, rz, cx, cy)."""
    objects_xml: list[str] = []
    items_xml: list[str] = []

    for obj_id, (fname, label, rx, ry, rz, cx, cy) in enumerate(layout, start=1):
        stl_path = CAD_DIR / fname
        tris = load_binary_stl(stl_path)
        flat_verts = tris.reshape(-1, 3)
        rot_verts = rotate_vertices(flat_verts, rx, ry, rz)

        # Center in XY and drop Z_min strictly onto build plate Z = 0
        vmin = rot_verts.min(axis=0)
        vmax = rot_verts.max(axis=0)
        mid_xy = 0.5 * (vmin[:2] + vmax[:2])
        rot_verts[:, 0] -= mid_xy[0]
        rot_verts[:, 1] -= mid_xy[1]
        rot_verts[:, 2] -= vmin[2]

        rounded = np.round(rot_verts, 4)
        uniq_verts, inv_idx = np.unique(rounded, axis=0, return_inverse=True)
        tri_indices = inv_idx.reshape(-1, 3)

        v_lines = [f'          <vertex x="{v[0]:.4f}" y="{v[1]:.4f}" z="{v[2]:.4f}"/>' for v in uniq_verts]
        t_lines = [f'          <triangle v1="{t[0]}" v2="{t[1]}" v3="{t[2]}"/>' for t in tri_indices]

        objects_xml.append(
            f'    <object id="{obj_id}" name="{label}" type="model">\n'
            f'      <mesh>\n'
            f'        <vertices>\n' + "\n".join(v_lines) + "\n"
            f'        </vertices>\n'
            f'        <triangles>\n' + "\n".join(t_lines) + "\n"
            f'        </triangles>\n'
            f'      </mesh>\n'
            f'    </object>'
        )
        items_xml.append(f'    <item objectid="{obj_id}" transform="1 0 0 0 1 0 0 0 1 {cx:.3f} {cy:.3f} 0"/>')
        size = vmax - vmin
        print(f"  [{obj_id}] {label:<38} | Size=({size[0]:.1f}x{size[1]:.1f}x{size[2]:.1f})mm @ ({cx:.0f}, {cy:.0f})")

    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
        '  <resources>\n'
        + "\n".join(objects_xml)
        + "\n  </resources>\n"
        '  <build>\n'
        + "\n".join(items_xml)
        + "\n  </build>\n"
        '</model>\n'
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        '</Types>\n'
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n'
    )

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("3D/3dmodel.model", model_xml)

    print(f"Generated 3MF plate -> {out_path} ({out_path.stat().st_size} bytes)\n")
    return out_path


def build_3mf() -> None:
    print("=== Plate 1: Mounts, Feet & Calibration Holder (7 Parts) ===")
    plate1_layout = [
        ("B1_05_Temp_Rig_2040_Foot_Proto.STL", "B1_05_Temp_Rig_2040_Foot_Proto", 0.0, 0.0, 0.0, 72.0, 48.0),
        ("B1_01_Cam_2040_Base_Proto.STL", "B1_01_Cam_2040_Base_Proto", 0.0, 0.0, 0.0, 182.0, 48.0),
        ("B1_06_Calib_Board_Base_Proto.STL", "B1_06_Calib_Board_Base_Proto", 0.0, 0.0, 0.0, 72.0, 130.0),
        ("B1_04_Laser_2040_Yoke_Proto.STL", "B1_04_Laser_2040_Yoke_Proto", 0.0, 0.0, 0.0, 174.0, 130.0),
        ("B1_02_Cam_MV_CS016_Cradle_Proto.STL", "B1_02_Cam_MV_CS016_Cradle_Proto", 0.0, 0.0, 0.0, 232.0, 130.0),
        ("B1_07_Calib_Board_Jaw_Proto.STL", "B1_07_Calib_Board_Jaw_Proto", 0.0, 0.0, 0.0, 62.0, 206.0),
        ("B1_03_Laser_Split_Collar_Proto.STL", "B1_03_Laser_Split_Collar_Proto", 90.0, 0.0, 90.0, 154.0, 206.0),
    ]
    build_3mf_plate(OUT_3MF, plate1_layout)

    print("=== Plate 2: 3x Printable 2040 Beams (240mm) + 2x Gusseted Corner Brackets (0 Supports) ===")
    plate2_layout = [
        ("B1_08_Printable_2040_Beam_240mm_Proto.STL", "B1_08_2040_Beam_Crossbar", 0.0, 0.0, 0.0, 128.0, 32.0),
        ("B1_08_Printable_2040_Beam_240mm_Proto.STL", "B1_08_2040_Beam_LeftUpright", 0.0, 0.0, 0.0, 128.0, 84.0),
        ("B1_08_Printable_2040_Beam_240mm_Proto.STL", "B1_08_2040_Beam_RightUpright", 0.0, 0.0, 0.0, 128.0, 136.0),
        # Lay corner brackets flat on their 56x56 mm side face (rx=90 deg) -> 0 supports!
        ("B1_09_Printable_2040_Corner_Bracket_Proto.STL", "B1_09_Corner_Bracket_Left", 90.0, 0.0, 0.0, 74.0, 204.0),
        ("B1_09_Printable_2040_Corner_Bracket_Proto.STL", "B1_09_Corner_Bracket_Right", 90.0, 0.0, 0.0, 182.0, 204.0),
    ]
    build_3mf_plate(CAD_DIR / "Opto3D_Batch1_Plate2_2040_Beams_And_Brackets.3mf", plate2_layout)


if __name__ == "__main__":
    build_3mf()

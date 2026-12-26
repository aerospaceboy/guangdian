"""Cut an optional 9.5 mm bearing-pocket sample from the final 04B mesh, no rescaling."""

from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET
import json
import numpy as np
from manifold3d import Manifold, Mesh64
from audit_print import ROOT, plate, bore


def main():
    mesh, _ = plate("04B")
    seat = mesh["T06_Seat"]
    points, idx = np.unique(seat.reshape(-1, 3), axis=0, return_inverse=True)
    part = Manifold(Mesh64(points, idx.reshape(-1, 3).astype(np.uint64)))
    top = part.trim_by_plane((0, 0, 1), 52.5).translate((0, 0, -52.5))
    m = top.to_mesh64()
    pts = np.round(m.vert_properties[:, :3], 5)
    tri = m.tri_verts
    assert np.allclose(np.ptp(pts, axis=0), [44, 44, 9.5], atol=0.005)
    vs = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in pts)
    fs = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tri)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="zh-CN" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        '<resources><object id="1" name="T06_BORE_FIT_TEST_ONLY" type="model"><mesh>'
        f"<vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object></resources>"
        '<build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 128 128 0"/></build></model>'
    )
    mainplate = next((ROOT / "08_打印排版3MF").glob("04B_*.3mf"))
    path = ROOT / "15_极限孔槽与自由曲面实物测试件" / "V35_可选试配_T06轴承孔.3mf"
    with zipfile.ZipFile(mainplate) as ref, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as f:
        for name in ["[Content_Types].xml", "_rels/.rels"]:
            f.writestr(name, ref.read(name))
        f.writestr("3D/3dmodel.model", xml.encode())
    with zipfile.ZipFile(path) as f:
        root = ET.fromstring(f.read("3D/3dmodel.model"))
        vertices = np.array([[float(e.get(s)) for s in "xyz"] for e in root.findall(".//{*}vertex")])
        faces = np.array(
            [[int(e.get(s)) for s in ("v1", "v2", "v3")] for e in root.findall(".//{*}triangle")]
        )
        sample = Manifold(Mesh64(vertices, faces.astype(np.uint64)))
        assert sample.volume() > 0
        rec = bore(vertices[faces], 9.5, 14.05)
        assert rec == bore(seat, 62, 14.05)
        rec["volume_mm3"] = round(sample.volume(), 3)
        rec["height_mm"] = 9.5
        rec["derived_from"] = "04B T06 upper 9.5 mm, not for installation"
        print(rec)
        (ROOT / "evidence" / "sample_bore.json").write_text(json.dumps(rec, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    main()

"""Trial actuator only. Nothing is written to the V3.5 CAD directory."""

from pathlib import Path
from collections import Counter
from xml.etree import ElementTree as ET
from manifold3d import Manifold as Solid
import numpy as np
import zipfile


def rounded(w, h, z0, z1, r):
    return Solid.batch_hull(
        [
            Solid.cylinder(z1 - z0, r, -1.0, 24).translate((a * (w / 2 - r), b * (h / 2 - r), z0))
            for a in (-1, 1)
            for b in (-1, 1)
        ]
    )


def part_solid():
    plate = rounded(24, 18, 0, 2.4, 3.0)
    shank = rounded(6, 6, 2.2, 22.4, 0.75)
    pocket = Solid.cube((3.4, 3.4, 3.75)).translate((-1.7, -1.7, 18.8))
    return (plate + shank) - pocket


def export():
    part = part_solid()
    assert len(part.decompose()) == 1 and part.genus() == 0
    mesh = part.to_mesh()
    xyz = mesh.vert_properties[:, :3].astype(float)
    tri = mesh.tri_verts
    data = ET.Element(
        "model", unit="millimeter", xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
    )
    res = ET.SubElement(data, "resources")
    obj = ET.SubElement(res, "object", id="1", type="model", name="SW1_trial_slide_cap")
    model = ET.SubElement(obj, "mesh")
    vertices = ET.SubElement(model, "vertices")
    for row in xyz:
        ET.SubElement(vertices, "vertex", **dict(zip("xyz", ["%.6f" % v for v in row])))
    triangles = ET.SubElement(model, "triangles")
    for row in tri:
        ET.SubElement(triangles, "triangle", **{"v" + str(i + 1): str(n) for i, n in enumerate(row)})
    ET.SubElement(
        ET.SubElement(data, "build"), "item", objectid="1", transform="1 0 0 0 1 0 0 0 1 128 128 0"
    )
    out = Path(__file__).resolve().parents[1] / "out/SW1_Optional_Cap.3mf"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="r1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
        )
        z.writestr("3D/3dmodel.model", ET.tostring(data, encoding="utf-8", xml_declaration=True))
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        doc = ET.fromstring(z.read("3D/3dmodel.model"))
        p = np.array([[float(n.get(k)) for k in "xyz"] for n in doc.findall(".//{*}vertex")])
        f = np.array(
            [[int(n.get(k)) for k in ("v1", "v2", "v3")] for n in doc.findall(".//{*}triangle")]
        )
        edges = Counter((a, b) for t in f for a, b in zip(t, np.roll(t, -1)))
        assert all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
        a, b, c = p[f].transpose((1, 0, 2))
        volume = float((a * np.cross(b, c)).sum() / 6)
        assert abs(volume - part.volume()) < 0.005 and np.allclose(np.ptp(p, axis=0), [24, 18, 22.4])
        return dict(
            triangles=len(f),
            closed=True,
            volume_mm3=round(volume, 4),
            span_mm=[24, 18, 22.4],
            pocket_mm=[3.4, 3.4, 3.6],
        )


if __name__ == "__main__":
    print(export())

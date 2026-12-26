"""Build the standalone V3.5 assembly guide, with instanced original STL meshes."""

from pathlib import Path
import base64
import json
import zlib
import numpy as np

from layout import R, items, rotmat, spec
from assembly_steps import STEPS, classify, fly
from verify_sightlines_and_mass import load_stl_triangles, stl_to_indexed


def colour(k, mat):
    special = {
        "T04_Table": "27333f",
        "T06_Seat": "168d8a",
        "O04_Laser": "d83e32",
        "O02_Lens4mm": "36414b",
        "G07_Interlock": "ed7738",
        "T10_HallClip": "3588b6",
        "A07_Splice": "eb9c36",
        "T19_Shim": "f7bc4d",
        "T20_Sleeve": "ffc755",
        "T21_Cap": "33779d",
        "T17_Collar": "58637b",
        "P12_Corner": "398eac",
        "E05_Baffle": "33779d",
        "E06_Hood": "33779d",
        "T03_Hub": "1989ab",
        "S15_Pinch": "df992f",
        "T08_HomeMark": "e36029",
        "T14_Tension": "275f88",
        "T15_Pillar": "3c91a4",
        "G10_Knob": "e7af46",
    }
    if k.startswith("A01_"):
        return "2e7284"
    if k.startswith("A02_"):
        return "72acb1"
    return special.get(
        k,
        dict(
            PLA="319794",
            Steel="b7c4cb",
            Al="c1cbd0",
            Brass="d79c36",
            Belt="303b41",
            Bearing="8d9fab",
            Motor="354b5c",
            PCB="296963",
            Shade="748694",
            Door="55778c",
            Driver="29425a",
            Seal="3d4c5a",
        ).get(mat, "4d616e"),
    )


def build():
    geometry = {}
    instances = []
    for it in items:
        if it["g"] == "envelope":
            continue
        k = it["k"]
        if k not in geometry:
            triangles = load_stl_triangles(R / "stl_all" / f"FX35_{k}.STL")
            vertices, faces, edges = stl_to_indexed(triangles)
            assert not edges and len(vertices) < 65535
            geometry[k] = [
                vertices.round(5).tolist(),
                faces.ravel().tolist(),
                spec[k]["title"],
                colour(k, spec[k]["mat"]),
            ]
        step = classify(it)
        matrix = rotmat(it["rz"], 2) @ rotmat(it["ry"], 1) @ rotmat(it["rx"], 0)
        m = np.eye(4)
        m[:3, :3] = matrix
        m[:3, 3] = it["pos"]
        instances.append(
            [
                k,
                step,
                it["g"] == "spin",
                m.T.ravel().round(8).tolist(),
                np.round(fly(it, step), 5).tolist(),
                spec[k]["mat"] in ("Shade", "Door"),
            ]
        )
    assert set(range(1, len(STEPS) + 1)) == {x[1] for x in instances}
    data = json.dumps([geometry, instances], separators=(",", ":"), ensure_ascii=False).encode()
    encoded = base64.b64encode(zlib.compress(data, 9)).decode()
    html = (R / "scripts" / "assembly_guide.template.html").read_text("utf8")
    html = html.replace("%%MESH%%", encoded).replace("%%STEPS%%", json.dumps(STEPS, ensure_ascii=False))
    dest = R / "14_整机交互三维预览HTML" / "V35_Assembly_Animation.html"
    dest.write_text(html, encoding="utf8")
    print(dest.name, len(STEPS), "stages", len(instances), "components", len(geometry), "unique meshes")


if __name__ == "__main__":
    build()

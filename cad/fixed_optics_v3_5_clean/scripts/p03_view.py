"""Offline viewer of the actual P03 SolidWorks meshes at their installed transforms."""

import json
import zlib
import base64
import numpy as np
from p03_fixed import (
    R,
    OUT,
    STL,
    items,
    spec,
    layout,
    hole,
    CAP,
    FORK,
    models,
    variant,
    rotmat,
    stem,
    newpath,
)
from verify_sightlines_and_mass import load_stl_triangles, stl_to_indexed
from build_assembly_animation import colour


def matrices():
    geometry = {}
    original = [row for row in items if row["g"] not in ("cover", "envelope")]
    table = {}
    for mode in ("old", "direct", "reuse"):
        table[mode] = groups = {k: [] for k in [*layout, "all"]}
        for row in original if mode == "old" else variant(original, mode):
            k = row["k"]
            fork = k.startswith("P03")
            added = k in models_by_id
            if k not in geometry:
                path = (STL if added else R / "stl_all") / (stem(k) + ".STL")
                vertices, faces, bad = stl_to_indexed(load_stl_triangles(path))
                assert not bad and len(vertices) < 65535
                if added:
                    col = "F19938" if k in FORK.values() else "109FA0"
                else:
                    col = "C7C1AF" if fork else colour(k, spec[k]["mat"])
                geometry[k] = [vertices.round(5).tolist(), faces.ravel().tolist(), k, col]
            rot = rotmat(row["rz"], 2) @ rotmat(row["ry"], 1) @ rotmat(row["rx"], 0)
            m = np.eye(4)
            m[:3, :3] = rot
            m[:3, 3] = row["pos"]
            groups["all"].append([k, 0, m.T.ravel().round(8).tolist(), 0])
            if not (
                fork
                or k.startswith(
                    ("O0", "P01_", "P02_", "S01_", "S02_", "S03_", "S05_", "S06_", "S08_")
                )
            ):
                continue
            for station, (pos, az, t, s) in layout.items():
                inv = rotmat(az, 2).T
                local = inv @ (np.array(row["pos"]) - pos)
                if np.linalg.norm(local) > 49.0:
                    continue
                m[:3, 3] = local
                m[:3, :3] = inv @ rot
                distance = 0.0
                if k in CAP.values():
                    distance = 12.0
                if k == "S05_Pivot":
                    distance = 37.0
                if k == "S08_Washer":
                    distance = 22.0
                distance *= np.sign(local[0])
                groups[station].append(
                    [k, 0 if fork else 1, m.T.ravel().round(8).tolist(), float(distance)]
                )
        for n in layout:
            assert len([1 for a in groups[n] if a[0] == "S05_Pivot"]) == 4
            assert len([1 for a in groups[n] if a[0] in CAP.values()]) == (
                2 if mode == "reuse" else 0
            )
    return geometry, table


models_by_id = models()


def build():
    geo, table = matrices()
    blob = json.dumps([geo, table], separators=(",", ":")).encode()
    src = (R / "scripts/assembly_guide.template.html").read_text("utf8")
    # Reuse the tested V3.5 WebGL buffers, transforms and shaders.
    renderer = src[src.index("function startRenderer(){") : src.index(" draw=()=>{")]
    events = src[src.index("let drag=null;") : src.index("function active(")]
    html = (R / "scripts/p03_view.template.html").read_text("utf8")
    coords = {n: [q[2], *hole(n), FORK[n]] for n, q in layout.items()}
    page = (
        html.replace("%%DATA%%", base64.b64encode(zlib.compress(blob, 9)).decode())
        .replace("%%RENDER%%", renderer)
        .replace("%%EVENTS%%", events)
        .replace("%%COORDS%%", json.dumps(coords))
    )
    path = newpath(OUT / "P03_定角对比.html")
    path.write_text(page, encoding="utf8")
    print(len(geo), len(page), path)


if __name__ == "__main__":
    build()

"""Measure serialized 3MF geometry in mm, including the open clamp bore."""

from collections import Counter
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def plate(prefix):
    path = next((ROOT / "08_打印排版3MF").glob(prefix + "_*.3mf"))
    with zipfile.ZipFile(path) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
    assert model.get("unit") == "millimeter"
    names, meshes = {}, {}
    for obj in model.findall(".//{*}object"):
        name = obj.get("name").removeprefix("FX35_")
        names[obj.get("id")] = name
        vertices = np.array([[float(e.get(i)) for i in "xyz"] for e in obj.findall(".//{*}vertex")])
        faces = np.array([[int(e.get("v" + i)) for i in "123"] for e in obj.findall(".//{*}triangle")])
        edges = np.vstack([faces[:, [a, b]] for a, b in ((0, 1), (1, 2), (2, 0))])
        assert (np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)[1] == 2).all(), name
        meshes[name] = vertices[faces]
    return meshes, Counter(names[e.get("objectid")] for e in model.findall(".//{*}item"))


def bore(mesh, z, radius):
    # Fit the actual center after 3MF packing. The hub bounding box is asymmetric.
    pts = mesh.reshape(-1, 3)
    xy = np.unique(pts[np.isclose(pts[:, 2], z, atol=0.001), :2], axis=0)
    rim = xy[np.abs(np.linalg.norm(xy, axis=1) - radius) < 0.04]
    origin = np.linalg.lstsq(np.c_[2 * rim, np.ones(len(rim))], (rim**2).sum(1), rcond=None)[0][:2]
    rim = rim - origin
    rim = rim[np.argsort(np.arctan2(rim[:, 1], rim[:, 0]))]
    edges = np.roll(rim, -1, axis=0) - rim
    lengths = np.linalg.norm(edges, axis=1)
    good = lengths < 3 * np.median(lengths)  # don't bridge the clamp kerf
    distance = np.abs(rim[:, 0] * edges[:, 1] - rim[:, 1] * edges[:, 0]) / lengths
    return {"edges": int(good.sum()), "inscribed_d_mm": round(2 * float(distance[good].min()), 6)}


def audit(write=True):
    patch, counts = plate("04B")
    assert counts == Counter(T06_Seat=1, T03_Hub=1, T15_Pillar=4, T19_Shim=2, T20_Sleeve=1, T21_Cap=1)
    assert np.isclose(np.ptp(patch["T15_Pillar"][:, :, 2]), 70.5)
    assert np.isclose(np.ptp(patch["T19_Shim"][:, :, 2]), 2)
    full, full_counts = plate("04")
    for key in patch:
        np.testing.assert_array_equal(full[key], patch[key])
    keep = Counter(T14_Tension=1, T07_Retainer=1, A03_Standoff=4, A07_Splice=8)
    assert full_counts == counts + keep
    # Frozen triangle coordinates from 948cb81, independent of ZIP timestamps.
    import hashlib

    reference = {
        "T14_Tension": "37401999114eef99618de50198f97b37279940e1e4d39ff806e35840f5583e51",
        "T07_Retainer": "822b457fd41812312fde0ff677490141a7e21be65ad892f3541ede1a6c56f15f",
        "A03_Standoff": "8eca0ec1ccfb85f674c17a5a1b23ca6a8939b10fd3639c07f50673310f1445e5",
        "A07_Splice": "1976222c88e5af9f21cfef654c30fadba13169a6025bf6891cc7664a71efa6d6",
    }
    for k in keep:
        assert hashlib.sha256(full[k].astype("<f8").tobytes()).hexdigest() == reference[k], k
    optical = next((ROOT / "08_打印排版3MF").glob("01_*.3mf"))
    assert (
        hashlib.sha256(optical.read_bytes()).hexdigest()
        == "809b54a48422c14020dc902e4a1fae279761379977cebaa3e53940cb9e9c9e45"
    )
    result = {"patch": dict(counts), "retained": dict(keep)}
    for face, z in (("upper", 62), ("lower", 0)):
        b = bore(patch["T06_Seat"], z, 14.05)
        assert b["edges"] >= 72 and 28 <= b["inscribed_d_mm"] <= 28.12, b
        result[face] = b
    result["hub"] = bore(patch["T03_Hub"], 9, 6.05)
    assert 12 <= result["hub"]["inscribed_d_mm"] <= 12.12
    for k, r in (("T19_Shim", 6.15), ("T20_Sleeve", 6.15), ("T21_Cap", 11.8), ("T15_Pillar", 2.25)):
        result[k] = bore(patch[k], 0, r)
        assert 2 * r - 0.01 < result[k]["inscribed_d_mm"] <= 2 * r + 0.001
    assert np.isclose(np.ptp(patch["T20_Sleeve"][:, :, 2]), 8.8)
    assert np.isclose(np.ptp(patch["T21_Cap"][:, :, 2]), 13)
    # Test the seven revised locations in the saved print mesh, independently
    # of the source BREP features. Pixel/ray raster previews are not used.
    lip = plate("03")[0]["A04_Lip"]

    def vertical_hits(xy, triangles=lip):
        t = triangles[:, :, :2]
        lo = t.min(axis=1)
        hi = t.max(axis=1)
        m = triangles[((lo <= xy) & (xy <= hi)).all(axis=1)]
        a = m[:, 0, :]
        b = m[:, 1, :] - a
        c = m[:, 2, :] - a
        d = xy - a[:, :2]
        det = b[:, 0] * c[:, 1] - c[:, 0] * b[:, 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = (d[:, 0] * c[:, 1] - d[:, 1] * c[:, 0]) / det
            v = (d[:, 1] * b[:, 0] - d[:, 0] * b[:, 1]) / det
            mask = (u >= -1.0e-8) & (v >= -1.0e-8) & (u + v <= 1.00000001) & (np.abs(det) > 1.0e-8)
        return np.unique(np.round(a[mask, 2] + u[mask] * b[mask, 2] + v[mask] * c[mask, 2], 5)).tolist()

    rays = np.deg2rad(np.arange(0, 360, 5))
    unit = np.stack([np.cos(rays), np.sin(rays)], axis=1)
    relief = [(-48, 95), (-48, -94), (48, -94)]
    for center in relief:
        for xy in [center, *(np.array(center) + 4.1 * unit)]:
            assert not vertical_hits(xy), ("M4 head", xy)
    for center in unit[9::18] * 106:
        for xy in [center, *(center + 1.55 * unit)]:
            assert not vertical_hits(xy), ("M3 body", xy)
        for xy in center + 2.75 * unit:
            assert vertical_hits(xy) == [0.0, 3.0], ("M3 seat", xy)
    result["lip"] = dict(**bore(lip, 10, 96.5), checked_M4=3, checked_M3=4, angles_per_ring=len(unit))
    # The packed RL deck is upside down, so both blind pockets must open
    # upward in their respective print jobs. Check the floor AND its rim.
    deck = plate("09")[0]["A02_Deck_RL"]
    base = plate("06")[0]["A01_Base_RL"]
    for y in (-4.0, 0.0, 4.0):
        for xy in np.array([48.5, -45.4158 + y]) + 4.95 * unit:
            assert vertical_hits(xy, deck) == [0.0, 1.5], ("motor slot", xy)
    for xy in ((43.4, -45.4158), (53.6, -45.4158), (48.5, -54.5158), (48.5, -36.3158)):
        assert vertical_hits(xy, deck) == [0.0, 3.0], ("motor slot rim", xy)
    for r, upper in ((4.65, 4.8), (4.95, 6.0)):
        for xy in np.array([48.5, 74.5]) + r * unit:
            assert vertical_hits(xy, base) == [0.0, upper], ("rear M4 recess", xy)
    # Permute X into the ray direction and check both sides of T21.
    cap = patch["T21_Cap"][:, :, [1, 2, 0]]
    for xy in np.array([0.0, 8.1]) + 3.15 * unit:
        assert not vertical_hits(xy, cap), ("collar tool passage", xy)
    for xy in np.array([0.0, 8.1]) + 3.25 * unit:
        assert len(vertical_hits(xy, cap)) == 4, ("collar tool rim", xy)
    result["x42s"] = dict(
        deck_slot_mm=[10, 18, 1.5],
        base_head_recess_mm=1.2,
        collar_tool_bore_mm=6.4,
        test_angles=len(unit),
    )
    meshes, _ = plate("14")
    for key in ("X02_HoleSlotGauge", "X03_FreeformTest"):
        a, b, c = meshes[key].transpose(1, 0, 2)
        vol = abs(np.einsum("ij,ij->", a, np.cross(b, c))) / 6
        cad = json.loads((ROOT / "evidence" / (key + ".json")).read_text("utf8"))["volume_mm3"]
        err = 100 * abs(vol / cad - 1)
        assert err < 0.10, (key, err)
        result[key] = dict(sw_mm3=cad, mesh_mm3=vol, abs_error_pct=err)
    if write:
        print(json.dumps(result,indent=2))
        (ROOT/"evidence"/"print_audit.json").write_text(json.dumps(result,indent=2)+"\n","utf8")
    return result


if __name__ == "__main__":
    audit()

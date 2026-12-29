"""Check both Gerber legend text sections against actual solder-mask openings.
Conservatively enclose rounded rectangles in boxes and ignore glyph cutouts.
Specific to this project's EasyEDA 4.1 export format (mm, absolute 4:5).
"""

import re, zipfile, xml.etree.ElementTree as ET
from shapely import Polygon, MultiPoint, LineString, box, Point, union_all
from placement import ROOT, NAME, decode, get, json, C
from plot import readlayer


def mask(z, layer):
    drawing, flashes = readlayer(z, layer)
    items = []
    for el in ET.fromstring("<g>" + drawing + "</g>"):
        val = lambda name: float(el.get(name))
        if el.tag == "rect":
            x, y = val("x"), val("y")
            items.append(box(x, y, x + val("width"), y + val("height")))
        else:
            assert el.tag == "circle"
            items.append(Point(val("cx"), val("cy")).buffer(val("r"), quad_segs=48))
    assert len(items) == len(flashes)
    return union_all(items), len(items)


def legend(z, ext):
    s = z.read(next(k for k in z.namelist() if k.endswith("." + ext))).decode()
    assert "%FSLAX45Y45*%" in s and "%MOMM*%" in s
    ap = {int(k): float(d) for k, d in re.findall(r"%ADD(\d+)C,([0-9.]+)\*%", s)}
    body = s.split("G04 Text Start*")[1].split("G04 Text End*")[0]
    assert not re.search(r"^G0[23]", body, re.M)
    positive = True
    region = None
    solids = []
    strokes = []
    for line in body.splitlines():
        if line.startswith("%LP"):
            positive = line.startswith("%LPD")
        elif line.startswith("G54D"):
            width = ap[int(line[4:-1])]
        elif line.startswith("G36"):
            region = []
        elif line.startswith("G37"):
            if positive:
                solids.append(Polygon(region).buffer(0))
            region = None
        elif line.startswith("G01"):
            p = dict(re.findall(r"([XY])(-?\d+)", line))
            pt = (int(p["X"]) / 1e5, -int(p["Y"]) / 1e5)
            if region is not None:
                region.append(pt)
            elif line.endswith("D01*") and positive:
                strokes.append(LineString([prev, pt]).buffer(width / 2, quad_segs=10))
            prev = pt
    assert len(solids) > 100
    return solids, strokes


def check():
    native = next((ROOT / NAME).glob("pcb/*.epcb2"))
    q = next(q for (k, _), q in decode(native).items() if k == "PCB")
    refs = [b["value"] for _, b in get(q, "ATTR") if b["key"] == "Designator" and b["valueVisible"]]
    assert set(refs) == set(C)
    result = {
        "visible_designators": len(refs),
        "method": "Gerber Text sections only. Ignore clear interiors. Bound rounded pads by rectangles. No physical print assessment.",
    }
    with zipfile.ZipFile(ROOT / "out/Gerber_RevE_CHECK_FIRST.zip") as z:
        for layer, ext, m in [(3, "GTO", "GTS"), (4, "GBO", "GBS")]:
            labels = [
                b for i, b in get(q, "STRING") if b["layerId"] == layer and not b["text"].isascii()
            ]
            assert len(labels) == (15 if layer == 3 else 5)
            pads, count = mask(z, m)
            areas, strokes = legend(z, ext)
            for label in labels:
                x, y = label["x"] * 0.0254, -label["y"] * 0.0254
                assert any(a.distance(Point(x, y)) < 2.3 for a in areas), label
            text = union_all(areas + strokes)
            result[ext] = dict(
                legends=[b["text"] for b in labels],
                mask_openings=count,
                filled_contours=len(areas),
                text_mask_gap_mm=round(text.distance(pads), 4),
                filled_mask_gap_mm=round(union_all(areas).distance(pads), 4),
            )
            print(
                ext,
                len(labels),
                len(areas),
                count,
                result[ext]["text_mask_gap_mm"],
                result[ext]["filled_mask_gap_mm"],
            )
            assert text.disjoint(pads), text.intersection(pads).bounds
    (ROOT / "reports/silk.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", "utf8"
    )


if __name__ == "__main__":
    check()

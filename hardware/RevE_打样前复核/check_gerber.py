"""Read-only copper/through-hole reconstruction for Opto3D Rev E.

Python 3, Shapely 2 and NumPy. Specific to the supplied metric EasyEDA 4.1
GTL/GBL and drill formats. No EDA client, network or equipment access.
"""

from __future__ import annotations
import csv
import hashlib
import json
import math
from pathlib import Path
import re
from collections import defaultdict, Counter
from zipfile import ZipFile
import shapely as sh
from shapely import Point, LineString, Polygon, box

ROOT = Path(__file__).resolve().parents[1] / "opto_switch"
GERBER = ROOT / "out/Gerber_RevE_CHECK_FIRST.zip"


def disk(x, y, d):
    return Point(x, y).buffer(d / 2, quad_segs=64)


def aperture(shape, size, p):
    x, y = p
    if shape == "C":
        return disk(x, y, size[0])
    w, h = size
    if shape == "R":
        return box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    assert shape == "O"
    r = min(w, h) / 2
    dx, dy = w / 2 - r, h / 2 - r
    return LineString([(x - dx, y - dy), (x + dx, y + dy)]).buffer(r, quad_segs=64)


def arc(p, q, ij, ccw):
    x, y = p[0] + ij[0], p[1] + ij[1]
    r = math.hypot(*ij)
    a, b = (math.atan2(t[1] - y, t[0] - x) for t in (p, q))
    delta = ((b - a) % (2 * math.pi)) if ccw else -((a - b) % (2 * math.pi))
    if p == q:
        delta = math.copysign(2 * math.pi, 1 if ccw else -1)
    assert abs(r - math.dist(q, (x, y))) < 0.001
    n = max(2, int(math.ceil(abs(delta) / 0.014)))
    return [
        (x + r * math.cos(a + i * delta / n), y + r * math.sin(a + i * delta / n))
        for i in range(1, n)
    ] + [q]


def layer(data):
    assert "%FSLAX45Y45*%" in data and "%MOMM*%" in data
    ap = {}
    copper = []
    region = None
    flashes = []
    counts = Counter()
    for s in data.splitlines():
        if not s or s.startswith(("G04", "%FS", "%MO", "G75", "M02")):
            continue
        if s.startswith("%ADD"):
            i, t, args = re.fullmatch(r"%ADD(\d+)([RCO]),([.\dX]+)\*%", s).groups()
            ap[i] = t, [float(x) for x in args.split("X")]
        elif s.startswith("G54"):
            size, nums = ap[s[4:-1]]
        elif s == "G36*":
            assert region is None
            region = []
        elif s == "G37*":
            assert region and region[0] == region[-1]
            # The export joins voids to their enclosing loop by retraced lines.
            copper.append(Polygon(region).buffer(0))
            counts["regions"] += 1
            region = None
        else:
            m = re.fullmatch(r"G0([123])X(-?\d+)Y(-?\d+)(?:I(-?\d+)J(-?\d+))?D0([123])\*", s)
            if not m:
                raise ValueError(s)
            cmd, x, y, i, j, d = m.groups()
            q = (int(x) / 1e5, int(y) / 1e5)
            if d == "3":
                assert region is None and cmd == "1"
                flashes.append(aperture(size, nums, q))
                copper.append(flashes[-1])
                counts["flashes"] += 1
            elif d == "2":
                if region is not None:
                    assert not region
                    region.append(q)
            else:
                pts = [q] if cmd == "1" else arc(p, q, (int(i) / 1e5, int(j) / 1e5), cmd == "3")
                if region is not None:
                    region.extend(pts)
                else:
                    assert size == "C"
                    copper.append(LineString([p, *pts]).buffer(nums[0] / 2, quad_segs=32))
                    counts["segments"] += 1
            p = q
    assert region is None
    return sh.union_all(copper), flashes, counts


def drills(data):
    tools = {}
    assert "METRIC" in data
    for line in data.splitlines():
        if m := re.fullmatch(r"(T\d+)C([\d.]+)", line):
            tools[m[1]] = float(m[2])
        elif re.fullmatch("T[0-9]+", line):
            d = tools[line]
        elif line.startswith("X"):
            path = [
                (float(x), float(y)) for x, y in re.findall(r"X(-?[0-9.]+)Y(-?[0-9.]+)", line)
            ]
            assert len(path) == (2 if "G85" in line else 1)
            obj = LineString(path) if len(path) == 2 else Point(path[0])
            yield obj.centroid, d, obj.buffer(d / 2, quad_segs=64)


def run():
    assert __debug__
    with ZipFile(GERBER) as z:
        assert z.testzip() is None
        pth = list(drills(z.read("Drill_PTH_Through.DRL").decode()))
        npth = list(drills(z.read("Drill_NPTH_Through.DRL").decode()))
        vias = list(drills(z.read("Drill_PTH_Through_Via.DRL").decode()))
        assert all(
            any(q.distance(p) < 0.001 and abs(s - d) < 0.001 for p, d, _ in pth)
            for q, s, _ in vias
        )
        artwork = [
            layer(z.read(f"Gerber_{side}Layer.G{side[0]}L").decode())
            for side in ("Top", "Bottom")
        ]
        probe = json.loads(z.read("FlyingProbeTesting.json"))
    assert len(pth) == 113 and len(npth) == 5 and len(vias) == 31
    holes = sh.union_all([a[2] for a in pth + npth])
    polys = []
    pad_annulus = []
    for face, (gross, flashes, counts) in enumerate(artwork):
        assert counts["flashes"] == (196 if face == 0 else 113)
        for p, d, rim in pth:
            matches = [t for t in flashes if t.contains(p)]
            assert len(matches) == 1 and matches[0].covers(rim)
            pad_annulus.append((round(matches[0].boundary.distance(rim), 5), p.x, -p.y, face))
        assert all(gross.disjoint(rim) for p, d, rim in npth)
        polys.extend((face, g) for g in sh.get_parts(gross.difference(holes)) if g.area > 1e-7)
    geom = [p for _, p in polys]
    tree = sh.STRtree(geom)
    parents = list(range(len(geom)))

    def root(i):
        while parents[i] != i:
            i = parents[i]
        return int(i)

    # Do not rely on a pad's net label for copper connectivity.
    for p, d, hole in pth:
        contact = hole.buffer(0.004)
        hits = tree.query(contact, predicate="intersects")
        assert len(hits) == 2 and {polys[i][0] for i in hits} == {0, 1}, (p, hits)
        parents[root(hits[0])] = root(hits[1])
    seen = {}
    groups = defaultdict(set)
    net_roots = defaultdict(set)
    with (ROOT / "out/Pinout.csv").open(encoding="utf-8-sig") as f:
        for ref, pin, net, model, x, y in list(csv.reader(f))[1:]:
            point = Point(float(x), -float(y))
            raw = [
                r
                for r in probe["pins"]["rows"]
                if r[1] == ref + "_" + pin
                and point.distance(Point(r[2] * 0.0254, r[3] * 0.0254)) < 0.003
            ]
            assert raw and all(r[6] == net or net == "NC" for r in raw)
            plated = next((h for p, d, h in pth if p.distance(point) < 0.003), None)
            test = point if plated is None else plated.buffer(0.004)
            found = [i for i in tree.query(test, predicate="intersects") if polys[i][0] == 0]
            assert len(found) == 1, (ref, pin, found)
            ident = root(found[0])
            label = net if net != "NC" else ref + "." + pin
            seen[ref, pin, x, y] = ident
            groups[ident].add(label)
            net_roots[label].add(ident)
    shorted = [sorted(s) for s in groups.values() if len(s) > 1]
    disconnected = [k for k, v in net_roots.items() if len(v) > 1]
    assert len(seen) == 165
    labels = {i: groups[root(i)] for i in range(len(geom))}
    clearances = []
    for i, a in enumerate(geom):
        for j in tree.query(a, predicate="dwithin", distance=0.6):
            if j <= i or root(i) == root(j) or polys[i][0] != polys[j][0]:
                continue
            if labels[i] and labels[j]:
                clearances.append(
                    (round(a.distance(geom[j]), 5), sorted(labels[i]), sorted(labels[j]))
                )
    copper_at_mount = []
    for p, d, g in npth:
        if d < 3:
            continue
        copper_at_mount.append(
            [round(p.x), round(-p.y), round(min(geo.distance(p) for geo in geom), 4)]
        )
    result = dict(
        gerber_sha256=hashlib.sha256(GERBER.read_bytes()).hexdigest(),
        pads_checked=len(seen),
        functional_nets=sum("." not in key for key in net_roots),
        nc=sum("." in key for key in net_roots),
        via_count=len(vias),
        plated_count=len(pth),
        mechanical_holes=len(npth),
        copper_regions=[dict(t[2]) for t in artwork],
        unmatched_copper_islands=[
            round(a.area, 6) for i, a in enumerate(geom) if not labels[i]
        ],
        opens=disconnected,
        shorts=shorted,
        nominal_min_annulus_mm=min(pad_annulus),
        nearest_distinct_pad_networks_mm=min(clearances),
        mount_to_copper_mm=copper_at_mount,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    assert not shorted and not disconnected
    return result


if __name__ == "__main__":
    run()

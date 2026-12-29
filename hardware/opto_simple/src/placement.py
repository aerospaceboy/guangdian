from design import *
from shapely import box, Point, LineString, STRtree, unary_union
from collections import defaultdict


def rotate(x, y, angle):
    a = math.radians(angle)
    return (round(x * math.cos(a) + y * math.sin(a), 6), round(y * math.cos(a) - x * math.sin(a), 6))


def extract(path):
    if isinstance(path[0], list):
        return sum([extract(p) for p in path if p], [])
    if path[0] == "CIRCLE":
        _, x, y, r = path[:4]
        return [(x - r, y - r), (x + r, y + r)]
    if path[0] == "R":
        x, y, w, h = path[1:5]
        return [(x, y), (x + w, y - h)]
    out = [tuple(path[:2])]
    i = 2
    while i < len(path):
        a = path[i]
        if a == "L":
            i += 1
            continue
        if a == "ARC":
            x, y = out[-1]
            theta = math.radians(path[i + 1])
            v, w = path[i + 2 : i + 4]
            i += 4
            if abs(math.sin(theta / 2)) < 1e-6:
                out.append((v, w))
                continue
            cx = (x + v) / 2 - (w - y) / (2 * math.tan(theta / 2))
            cy = (y + w) / 2 + (v - x) / (2 * math.tan(theta / 2))
            n = max(4, int(abs(theta) * 5))
            for k in range(1, n + 1):
                ang = theta * k / n
                out.append(
                    (
                        cx + math.cos(ang) * (x - cx) - math.sin(ang) * (y - cy),
                        cy + math.sin(ang) * (x - cx) + math.cos(ang) * (y - cy),
                    )
                )
        elif isinstance(a, (int, float)) and i + 1 < len(path):
            out.append(tuple(path[i : i + 2]))
            i += 2
        else:
            break
    return out


def bound(arr):
    xs, ys = zip(*arr)
    return min(xs), min(ys), max(xs), max(ys)


def padbox(p):
    x, y = p["x"], p["y"]
    return box(x - p["w"] / 2, y - p["h"] / 2, x + p["w"] / 2, y + p["h"] / 2)


def layout():
    pads = []
    rect = {}
    npth = []
    silk = []
    for r, t in C.items():
        fp = lib[t["id"]][2]
        a = t["angle"]

        def xy(x, y):
            dx, dy = rotate(x * 0.0254, -y * 0.0254, a)
            return (t["x"] + dx, t["y"] + dy)

        points = []
        for eid, b in get(fp, "PAD"):
            num = b["num"]
            x, y = xy(b["centerX"], b["centerY"])
            pd = b["defaultPad"]
            if "path" in pd:
                x1, y1, x2, y2 = bound([xy(*p) for p in extract(pd["path"])])
                w, h = x2 - x1, y2 - y1
            else:
                w, h = pd["width"] * 0.0254, pd["height"] * 0.0254
                if (b["padAngle"] + a) % 180:
                    w, h = h, w
            pin = dict(
                ref=r,
                num=num,
                id=eid,
                net=t["pins"].get(num, ""),
                x=x,
                y=y,
                w=w,
                h=h,
                th=b["layerId"] == 12,
                kind=pd["padType"],
                hole=(b.get("hole") or {}).get("width", 0) * 0.0254,
            )
            pads.append(pin)
            points.extend([(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)])
        for key in ("POLY", "FILL"):
            for eid, b in get(fp, key):
                if b["layerId"] in [3, 48]:
                    pts = [xy(*v) for v in extract(b["path"])]
                    if pts:
                        points += pts
                    if b["layerId"] == 3 and len(pts) > 1:
                        silk.append(LineString(pts).buffer(b.get("width", 7) * 0.0127))
                if key == "FILL" and b["layerId"] == 12:
                    path = b["path"]
                    if isinstance(path[0], list):
                        path = path[0]
                    if path[0] == "CIRCLE":
                        npth.append((*xy(path[1], path[2]), path[3] * 0.0254))
        rect[r] = box(*bound(points))
    return pads, rect, npth, silk


pads, rect, npth, silk = layout()
byid = {p["ref"] + "." + p["num"]: p for p in pads}
if __name__ == "__main__":
    for r, b in rect.items():
        for r2, b2 in rect.items():
            if r >= r2:
                continue
            if b.distance(b2) < 0.27:
                print(
                    "gap",
                    r,
                    r2,
                    round(b.distance(b2), 2),
                    tuple(round(v, 2) for v in b.bounds),
                    tuple(round(v, 2) for v in b2.bounds),
                )
        for xy in HOLES:
            if b.distance(Point(xy)) < 4.15:
                print("screw", r, xy, round(b.distance(Point(xy)), 2))
        if not box(0, 0, 100, 72).contains(b):
            print("edge", r, b.bounds)
    print("npth", npth)
    print("silk", len(silk))
    print("pins", len(pads), len(byid))

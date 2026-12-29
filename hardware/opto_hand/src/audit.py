from placement import *
import itertools

tr = json.loads((ROOT / "src/tracks.json").read_text("utf8"))
items = []
for p0 in pads:
    items.append(
        (
            p0["net"] or "NC:" + p0["ref"] + "." + p0["num"],
            -1 if p0["th"] else 0,
            padbox(p0),
            p0["ref"] + "." + p0["num"],
        )
    )
for i, (net, l, x, y, a, b, w) in enumerate(tr):
    items.append(
        (
            net,
            l,
            Point(x, y).buffer(w / 2) if l == -1 else LineString([(x, y), (a, b)]).buffer(w / 2),
            f"t{i}",
        )
    )
tree = STRtree([a[2] for a in items])
parent = list(range(len(items)))


def root(i):
    if parent[i] != i:
        parent[i] = root(parent[i])
    return parent[i]


cl = []
m = 99
uncon = defaultdict(set)
vp = []
for i, (n, l, s, r) in enumerate(items):
    for j in tree.query(s, predicate="dwithin", distance=0.45):
        if i >= j:
            continue
        b, k, u, t = items[j]
        if l >= 0 and k >= 0 and l != k:
            continue
        d = s.distance(u)
        if n != b:
            m = min(m, d)
            if d < 0.153:
                cl.append((r, n, t, b, round(d, 4)))
        elif d < 1e-5:
            parent[root(i)] = root(j)
        if k < 0 and t.startswith("t") and "." in r and d < 0.125:
            vp.append((r, t, round(d, 3)))
for i, (n, l, s, r) in enumerate(items):
    if n != "GND" and not n.startswith("NC:"):
        uncon[n].add(root(i))
broken = [k for k, v in uncon.items() if len(v) > 1]
miss = [
    r
    for i, (n, l, s, r) in enumerate(items)
    if n == "GND" and l == 0 and not any(root(i) == root(j) and v[1] < 0 for j, v in enumerate(items))
]
print(
    "short/spacing",
    len(cl),
    cl[:9],
    round(m, 4),
    "broken nets",
    broken,
    "groundless",
    miss,
    "viaPad",
    vp[:6],
)
print(
    "top/bottom copper lengths",
    *(
        round(sum(math.dist((x, y), (a, b)) for n, l, x, y, a, b, w in tr if l == layer), 2)
        for layer in [0, 1]
    ),
)
if __name__ == "__main__":
    assert not cl and not broken and not miss and not vp

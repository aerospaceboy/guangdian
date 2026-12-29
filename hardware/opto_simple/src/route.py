from placement import *
import subprocess

work = ROOT / "rebuild"
inp = []


def add(*args):
    inp.append(" ".join(str(i) for i in args))


def path(n, pts, w):
    for a, b in zip(pts, pts[1:]):
        add("manual", n, 0, *a, *b, w)


nets = defaultdict(list)
for p0 in pads:
    add("rect", p0["net"] or "_", -1 if p0["th"] else 0, p0["x"], p0["y"], p0["w"], p0["h"])
    if p0["net"]:
        nets[p0["net"]].append((p0["x"], p0["y"]))
for x, y in HOLES:
    add("keep", x, y, 3.85)
for x, y, r in npth:
    add("keep", x, y, r)
# Top-side battery, switch contact and motor bus.
path("BAT", [(18, 11), (18, 10.3), (21.1, 7.2), (25.75, 7.2)], 1.40)
path("FUSED", [(32.35, 7), (36.9, 7)], 1.4)
path("V12", [(43.9, 4.05), (43.9, 4.60), (46.2, 6.9), (56.23, 6.9), (59.98, 10.65)], 1.30)
path("SW12", [(62.52, 3.05), (63.8, 4.33), (63.8, 9.4), (65.35, 10.95), (66.15, 10.95)], 1.3)
path("VM", [(69.85, 10.95), (69.85, 8.35), (67.6, 6.1), (67.6, 5.1)], 1.30)
exclude = "BAT FUSED GND".split()
priority = "V12 SW12 VM V5 REV_G V33 GATE_A GATE_B ADC_VM UART_RX UART_TX L_SAFE LAS_A LAS_B K_ON SW_FEED BP_FUSED BP_5V".split()
assert set(priority + exclude) <= set(nets)


def span(n):
    xy = nets[n]
    x, y = zip(*xy)
    return max(x) - min(x) + max(y) - min(y)


order = priority + sorted(set(nets) - set(priority) - set(exclude), key=lambda n: (span(n), n))
width = {
    "V12": 0.6,
    "SW12": 0.6,
    "VM": 0.58,
    "V5": 0.55,
    "V33": 0.34,
    "L_SAFE": 0.52,
    "LAS_A": 0.48,
    "LAS_B": 0.48,
    "K_ON": 0.36,
    "SW_FEED": 0.36,
    "BP_5V": 0.44,
    "BP_FUSED": 0.44,
}
for n in order:
    if n == "REV_G":
        add("ground")
    add("net", n, width.get(n, 0.27))
exe = work / "route.exe"
if not exe.exists() or exe.stat().st_mtime < (ROOT / "src/route.cpp").stat().st_mtime:
    work.mkdir(exist_ok=True, parents=True)
    subprocess.run(
        ["g++", "-std=c++17", "-O3", "src/route.cpp", "-o", "rebuild/route.exe"], cwd=ROOT, check=True
    )
r = subprocess.run([str(exe)], input="\n".join(inp), text=True, capture_output=True, check=True)
print("router", r.stderr or "all routed")
tr = []
for line in r.stdout.splitlines():
    n, l, *v = line.split()
    tr.append((n, int(l), *map(float, v)))
print(len(tr), "tracks and vias", sum(i[1] < 0 for i in tr), "vias")
if r.stderr.strip():
    raise RuntimeError("Resolve missing nets before saving")
(work / "tracks.json").write_text(json.dumps(tr, separators=(",", ":")), "utf8")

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
# Battery, reverse protector, K2 and motor carry power on wide top copper.
path("BAT", [(18, 11), (18, 10.3), (21.1, 7.2), (25.75, 7.2)], 1.40)
path("FUSED", [(32.35, 7), (36.9, 7)], 1.4)
path(
    "V12",
    [(43.9, 4.05), (43.9, 4.60), (46.2, 6.9), (48.7, 6.9), (51.5, 9.7), (51.5, 13.75), (49.55, 15.7)],
    1.3,
)
path("MOT_F", [(53.25, 15.7), (54.93, 15.7), (59.98, 10.65)], 1.30)
path("VM", [(62.52, 3.05), (65.55, 3.05), (67.60, 5.10)], 1.30)
exclude = "BAT FUSED MOT_F GND".split()
priority = "V12 VM V5 REV_G V33 GATE_A GATE_B ADC_VM UART_RX UART_TX L_FUSE L_SAFE LAS_A LAS_B K_ON K_RET LOOP_OK STOP_IN STOP_DOOR SENS5".split()
assert set(priority + exclude) <= set(nets)


def span(n):
    xy = nets[n]
    x, y = zip(*xy)
    return max(x) - min(x) + max(y) - min(y)


order = priority + sorted(set(nets) - set(priority) - set(exclude), key=lambda n: (span(n), n))
width = {
    "V12": 0.58,
    "VM": 0.58,
    "V5": 0.53,
    "V33": 0.32,
    "SENS5": 0.40,
    "L_FUSE": 0.52,
    "L_SAFE": 0.52,
    "LAS_A": 0.45,
    "LAS_B": 0.45,
    "K_ON": 0.36,
    "K_RET": 0.36,
    "LOOP_OK": 0.36,
    "STOP_IN": 0.36,
    "STOP_DOOR": 0.36,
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

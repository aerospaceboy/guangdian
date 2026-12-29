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
# Short controlled path for input and motor; no vias.
path("VIN", [(18.98, 6), (23.5, 6)], 1.25)
path("FUSED", [(30.1, 6), (35.1, 6)], 1.25)
path("M_SW", [(55.3, 6.5), (56.9, 6.5), (58.2, 5.2), (59.45, 5.2)], 1.15)
path("V12", [(42.1, 4.2), (43.4, 4.2), (48, 8.8), (48.3, 8.8)], 1.04)
path("VM", [(63.15, 5.2), (67.60, 5.2)], 1.1)
# Both plug orientations attached at J7, no vias on USB data lines.
path("USB_N", [(60.25, 65.38), (60.25, 64.65), (60.0, 64.4), (59.25, 64.4)], 0.18)
path(
    "USB_P",
    [(59.75, 65.38), (59.75, 66.32), (60.0, 66.57), (60.5, 66.57), (60.75, 66.32), (60.75, 65.38)],
    0.18,
)
path(
    "USB_N",
    [
        (59.25, 65.38),
        (59.25, 63.25),
        (59.3, 63.20),
        (59.30, 59.82),
        (59.615, 59.505),
        (59.615, 54.65),
        (60.25, 54.015),
        (60.25, 53.10),
    ],
    0.18,
)
path(
    "USB_P",
    [
        (60.75, 65.38),
        (60.75, 64.15),
        (61.2, 63.7),
        (61.20, 59.82),
        (60.885, 59.505),
        (60.885, 54.65),
        (61.52, 54.015),
        (61.52, 53.10),
    ],
    0.18,
)
exclude = "VIN FUSED M_SW USB_N USB_P GND".split()
priority = "V12 VM VBUS CC1 CC2 HOST_TX HOST_RX PC_TX PC_RX ARM_BUF ARM_SENSE V33 V5 BP_5V BP_SRC BP_FUSED PUL DIR ENA UART_TX UART_RX LB GATE_A GATE_B LA RUN_N COM REV_G MOT_G MOTOR_BASE L_FUSE L_SAFE LAS_A LAS_B K_ON LOOP_OK STOP_IN STOP_DOOR SENS5".split()
assert set(priority + exclude) <= set(nets)


def span(n):
    xy = nets[n]
    x, y = zip(*xy)
    return max(x) - min(x) + max(y) - min(y)


order = priority + sorted(set(nets) - set(priority) - set(exclude), key=lambda n: (span(n), n))
width = {
    "V12": 0.59,
    "VM": 0.57,
    "V5": 0.45,
    "BP_5V": 0.4,
    "BP_FUSED": 0.4,
    "BP_SRC": 0.4,
    "V33": 0.21,
    "SENS5": 0.355,
    "L_FUSE": 0.45,
    "L_SAFE": 0.45,
    "LAS_A": 0.40,
    "LAS_B": 0.40,
    "K_ON": 0.32,
    "LOOP_OK": 0.32,
    "COM": 0.35,
    "STOP_IN": 0.32,
    "STOP_DOOR": 0.32,
}
for n in order:
    if n == "HOST_TX":
        add("ground")
    add("net", n, width.get(n, 0.2))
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
(work / "tracks.json").write_text(json.dumps(tr, separators=(",", ":")), "utf8")

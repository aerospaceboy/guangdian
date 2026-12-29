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
# Full speed USB. Keep both data tracks on L1 with continuous L2 reference.
path("USB_N", [(60.25, 65.38), (60.25, 64.5), (60.00, 64.25), (59.25, 64.25)], 0.2)
path(
    "USB_P",
    [(59.75, 65.38), (59.75, 66.3), (60.00, 66.55), (60.50, 66.55), (60.75, 66.3), (60.75, 65.38)],
    0.2,
)
for n, d in [("USB_N", -1), ("USB_P", 1)]:
    path(
        n,
        [
            (60.00 + d * 0.75, 65.38),
            (60.00 + d * 0.75, 61),
            (60.00 + d * 0.95, 60.8),
            (60.00 + d * 0.95, 56.25),
            (60.00 + d * 0.8, 56.1),
            (60.00 + d * 0.8, 50.25),
        ],
        0.22,
    )
    path(
        "DM" if d == -1 else "DP",
        [
            (60.00 + d * 0.8, 48.75),
            (60.00 + d * 0.8, 47),
            (60.00 + d * 0.25, 46.45),
            (60.00 + d * 0.25, 45.2),
        ],
        0.2,
    )
exclude = "VIN FUSED M_SW USB_N USB_P DM DP GND".split()
priority = "OSC_IN OSC_OUT AVDD V12 VM VBUS CC1 CC2 BOOT0 STATUS PUL DIR ENA UART_TX UART_RX V33 V5 LB GATE_A GATE_B LA RUN_N NRST COM VBUS_SENSE REV_G MOT_G MOTOR_BASE L_FUSE L_SAFE LAS_A LAS_B K_ON LOOP_OK STOP_IN STOP_DOOR SENS5".split()


def span(n):
    xy = nets[n]
    x, y = zip(*xy)
    return max(x) - min(x) + max(y) - min(y)


order = priority + sorted(set(nets) - set(priority) - set(exclude), key=lambda n: (span(n), n))
width = {
    "V12": 0.59,
    "VM": 0.57,
    "V5": 0.45,
    "V33": 0.205,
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
    if n == "PUL":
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
# Bring the local USB return directly back to its bypass. Escape the ESD reference
# on the underside for 1.6 mm rather than running between D- and D+ on the top.
tr = [
    i
    for i in tr
    if not (
        (i[0] == "VBUS" and i[2] >= 58.39 and 49.4 <= i[3] <= 55.9 and i[4] >= 58.39)
        or (i[0] in ("USB_P", "USB_N") and i[3] >= 50 and i[3] <= 60.81 and i[5] < 60.81)
    )
]


def fixed(net, layer, points, width=0.2):
    for a, b in zip(points, points[1:]):
        tr.append((net, layer, *a, *b, width))


fixed("GND", 0, [(61.25, 45.2), (61.25, 46.22), (62.83, 47.8), (62.90, 47.8)])
fixed("VBUS", 0, [(58.40, 51.8), (58.40, 55.9)])
fixed("VBUS", 0, [(60.00, 57.25), (60.00, 56.0)])
fixed("VBUS", 1, [(60.00, 56), (58.50, 56), (58.40, 55.9)])
for xx, yy in [(60.00, 56), (58.40, 55.9)]:
    tr.append(("VBUS", -1, xx, yy, xx, yy, 0.64))
for n, d in [("USB_N", -1), ("USB_P", 1)]:
    fixed(
        n,
        0,
        [
            (60.00 + d * 0.95, 60.8),
            (60.00 + d * 0.95, 55.85),
            (60.00 + d * 0.28, 55.18),
            (60.00 + d * 0.28, 51.48),
            (60.00 + d * 0.8, 50.96),
            (60.00 + d * 0.8, 50.25),
        ],
        0.22,
    )
print(len(tr), "tracks and vias", sum(i[1] < 0 for i in tr), "vias")
if r.stderr.strip():
    raise RuntimeError("Resolve missing nets before saving")
(work / "tracks.json").write_text(json.dumps(tr, separators=(",", ":")), "utf8")

"""Plot exported phototools of this board; millimetres throughout."""

from placement import *
import re, zipfile, os, math


def readlayer(z, ext):
    k = next(k for k in z.namelist() if k.endswith("." + ext))
    doc = z.read(k).decode()
    assert "%FSLAX45Y45*%" in doc and "%MOMM*%" in doc
    aperture = {}
    ap = None
    reg = None
    out = []
    fl = []
    ax = ay = 0
    clear = False
    for line in doc.splitlines():
        if line.startswith("%LP"):
            clear = line.startswith("%LPC")
        elif line.startswith("%ADD"):
            q = re.match(r"%ADD(\d+)([^,*]+)(?:,([^*]*))?", line)
            tag = q[2]
            params = [float(n) for n in (q[3] or "").split("X") if n]
            aperture[int(q[1])] = (tag, params)
        elif line.startswith("G54D"):
            ap = aperture[int(line[4:-1])]
        elif line.startswith("G36"):
            reg = []
        elif line.startswith("G37"):
            if reg:
                # The Chinese glyphs use one dark outline followed by zero or
                # more negative closed contours for the counters of each letter.
                if clear and ext in ("GTO", "GBO"):
                    assert out[-1].startswith('<path fill-rule="evenodd"')
                    out[-1] = out[-1][:-3] + " " + " ".join(reg) + ' Z"/>'
                else:
                    out.append('<path fill-rule="evenodd" d="' + " ".join(reg) + ' Z"/>')
            reg = None
        elif line.startswith(("G01", "G02", "G03")):
            args = dict(re.findall(r"([XYIJ])(-?\d+)", line))
            x = int(args["X"]) / 1e5 if "X" in args else ax
            y = -int(args["Y"]) / 1e5 if "Y" in args else ay
            cmd = line[-4:-1]
            if cmd == "D03":
                fl.append((x, y))
                tp, pa = ap
                if tp == "C":
                    out.append(f'<circle cx="{x}" cy="{y}" r="{pa[0]/2}"/>')
                else:
                    if tp == "RoundRect":
                        w = 2 * max(abs(pa[1]), abs(pa[3])) + pa[0]
                        h = 2 * max(abs(pa[2]), abs(pa[4])) + pa[0]
                        r = pa[0] / 2
                    elif tp.startswith("PolygonMacro"):
                        w, h, r = 0.60, 1.30, 0
                    else:
                        w, h = pa[:2]
                        r = min(w, h) / 2 if tp == "O" else 0
                    out.append(
                        f'<rect x="{x-w/2:.4f}" y="{y-h/2:.4f}" width="{w:.4f}" height="{h:.4f}" rx="{r:.4f}"/>'
                    )
            elif cmd == "D02":
                if reg != None:
                    reg.append(f"M{x} {y}")
            elif cmd == "D01":
                if line.startswith("G01"):
                    seg = f"L{x} {y}"
                else:
                    dx = int(args["I"]) / 1e5
                    dy = -int(args["J"]) / 1e5
                    r = math.hypot(dx, dy)
                    cw = int(line[2] == "2")
                    large = int(
                        (
                            (math.atan2(y - ay - dy, x - ax - dx) - math.atan2(-dy, -dx))
                            * (1 if cw else -1)
                        )
                        % (2 * math.pi)
                        > math.pi
                    )
                    seg = f"A{r:.5f} {r:.5f} 0 {large} {cw} {x} {y}"
                if reg != None:
                    reg.append(seg)
                else:
                    out.append(
                        f'<path d="M{ax} {ay} {seg}" stroke="currentColor" fill="none" stroke-width="{ap[1][0]}"/>'
                    )
            ax = x
            ay = y
    return "".join(out), fl


def plot(z, back=False):
    def layer(ext, c):
        p, _ = readlayer(z, ext)
        return f'<g color="{c}" fill="{c}">{p.replace("currentColor",c)}</g>'

    s = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 102 74" width="2040" height="1480" stroke-linecap="round" stroke-linejoin="round">'
    s += '<rect x="-1" y="-1" width="102" height="74" fill="#f1f4f5"/>'
    if back:
        s += '<g transform="translate(100,0) scale(-1,1)">'
    s += '<rect width="100" height="72" rx="1.5" fill="#092d32"/>'
    s += layer("GBL" if back else "GTL", "#115448")
    s += layer("GBS" if back else "GTS", "#edbd62")
    s += layer("GBO" if back else "GTO", "#fafff9")

    def cut(x, y, r, c="#152027"):
        return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>'

    # Excellon slot callouts are center-to-center, with round caps.
    tools = {}
    for cmd in z.read("Drill_PTH_Through.DRL").decode().splitlines():
        if re.match(r"^T[0-9]+C", cmd):
            name, diameter = cmd.split("C")
            tools[name] = float(diameter)
        elif re.fullmatch("T[0-9]+", cmd):
            diameter = tools[cmd]
        elif cmd.startswith("X"):
            coords = [(float(x), -float(y)) for x, y in re.findall(r"X(-?[0-9.]+)Y(-?[0-9.]+)", cmd)]
            if "G85" in cmd:
                (x, y), (u, v) = coords
                s += f'<path d="M{x} {y} L{u} {v}" stroke="#152027" stroke-width="{diameter}"/>'
            else:
                s += cut(*coords[0], diameter / 2)
    for x, y, r in npth + [(x, y, 1.75) for x, y in HOLES]:
        s += cut(x, y, r, "#f1f4f5")
    return s + ("</g>" if back else "") + "</svg>"


if __name__ == "__main__":
    z = zipfile.ZipFile(sys.argv[1])
    for k, back in [("Top", False), ("Bottom", True)]:
        (ROOT / "out" / f"PCB_{k}.svg").write_text(plot(z, back), "utf8")

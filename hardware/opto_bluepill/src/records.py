from pathlib import Path
import json, math, sys, collections


def decode(f):
    d = {}
    for line in Path(f).read_text("utf-8-sig").split("\n"):
        if not line.strip():
            continue
        h, n = json.JSONDecoder().raw_decode(line)
        data = line[n + 2 :].rstrip("|")
        a = json.loads(data) if data else None
        if h["type"] == "DOCHEAD":
            q = d.setdefault((a["docType"], a["uuid"]), {})
        key = (h["type"], h.get("id"))
        if h.get("ticket", 0) >= q.get(key, (-1,))[0]:
            q[key] = (h.get("ticket", 0), h, a)
    return {k: [(h, b) for _, h, b in v.values() if b is not None] for k, v in d.items()}


def get(q, typ):
    return [(a.get("id"), b) for a, b in q if a["type"] == typ]


def meta(q):
    return get(q, "META")[0][1]


def library(folder):
    d = {}
    for f in list(folder.rglob("*.esch2")) + list(folder.rglob("*.epcb2")):
        d.update(decode(f))
    out = {}
    for (typ, id), q in d.items():
        if typ != "DEVICE":
            continue
        a = meta(q)["attributes"]
        cid = a.get("Supplier Part")
        if cid and a.get("Footprint"):
            out[cid] = (q, d["SYMBOL", a["Symbol"]], d["FOOTPRINT", a["Footprint"]])
    return out, d

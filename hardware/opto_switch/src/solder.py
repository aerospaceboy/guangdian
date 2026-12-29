from placement import *

W = ROOT
import csv, base64, hashlib

top = (W / "out/PCB_Top.png").read_bytes()
tip = {
    "J1": "中心正极为 4 脚，5 个金属化长孔全部接负极。确认 DC 插头与定位柱方向。",
    "J2": "方焊盘为 1 脚，3 至 6 脚不接。核实 8 芯同向线 V+。",
    "C1": "电解电容有极性。长脚通常为正，负极色带对地。",
    "D7": "激光支路 5V 电源灯，不指示是否出光，1 脚阴极。",
    "U5": "从 U5 开始。1 脚圆点位于右上角，贴片间距 1.27 mm。",
    "U3": "U3、U4 为 DIP-4，方向相同。两只光耦 1 脚均在右上角。",
    "H1": "先焊两端并断电试插，USB 向左，SWD 朝右。H2.18 由底板供电，连接电脑时必须断开 USB 的 5V 电源线。",
    "Q1": "大焊盘为漏极，注意反接保护的源漏方向。",
    "U1": "按 VIN / GND / 5V 输出核对方向。",
    "SW1": "C2848932 横向侧拨，拨柄伸出左板边。五脚全部焊好，靠电池一端为开。断电测开位 1、2 脚导通，关位 2、3 脚导通。",
    "J4": "左 J4，右 J5。两者方孔均为受控 5V。",
    "K2": "下位机总电源继电器，1、2 为线圈，3、4 为常开触点。",
}
items = []
sm = {
    r["Designator"]: r["SMD"] == "Yes"
    for r in csv.DictReader((W / "out/PickAndPlace.csv").open(encoding="utf-8-sig"))
}
for row in list(csv.reader((W / "out/BOM_RevE.csv").open(encoding="utf-8-sig")))[1:]:
    refs = row[0].split(",")
    k = refs[0]
    items.append(
        dict(
            cid=row[2],
            mpn=row[3],
            pkg=row[6],
            info=row[4],
            type="贴片" if sm[k] else "直插",
            parts=[dict(r=r, b=[max(0, round(x, 3)) for x in rect[r].bounds]) for r in refs],
            tip=tip.get(
                k, "注意阴极标志和器件朝向。" if k.startswith("D") else "对照框内位号和焊盘方向。"
            ),
        )
    )
items.sort(key=lambda x: (x["type"] != "贴片", x["cid"] != "C7661", x["pkg"], x["cid"]))
assert len(items) == 28 and sum(len(d["parts"]) for d in items) == 47
html = (
    (W / "src/solder.template.html")
    .read_text("utf8")
    .replace("%%IMAGE%%", base64.b64encode(top).decode())
    .replace("%%LIST%%", json.dumps(items, ensure_ascii=False))
    .replace("%%KEY%%", hashlib.sha256(top).hexdigest()[:8])
)
(W / "out/HandSolder.html").write_text(html, "utf8")

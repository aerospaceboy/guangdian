"""Shop list derived from layout instance counts and model-based stack lengths."""

import csv
from collections import Counter
from layout import R, items

# key, joint, qty, length under head, thickness to entry thread, nut height or insert length,
# blind hole depth (0 = open), acceptance / fitting notes. Measurements in millimetres.
JOINTS = [
    ("S01_Camera6", "相机底锁", 2, 6, 3.8, 3, 3, "头Ø5.5×2，机身孔深按3。原M3×8勿直接装。"),
    ("S02_Clamp", "激光压块", 8, 18, 11.45, 8, 8.9, "M3嵌件L8，量夹缝和滚花，确认不滑转。"),
    (
        "S04_Slide",
        "空叉座至型材",
        6,
        20,
        15 + 0.6 + 2.4,
        2,
        2.3,
        "Ø8.5×0.6垫，槽口至槽母2.4，需量槽底深度。",
    ),
    (
        "S05_Pivot",
        "三组俯仰枢轴和弧槽",
        12,
        16,
        1 + 8 + 0.3,
        7.8,
        8.2,
        "Ø9×1垫，M4嵌件。锁紧后复测俯角。",
    ),
    ("S09_Table", "台面四孔", 4, 8, 2.35 + 1.65, 3.2, 0, "头Ø7.6×2.4，沉孔深2.65，四头低于盘面。"),
    ("S11_Anchor", "型材底端", 3, 20, 6, 14, None, "M6头Ø10×4。端孔有效深度须大于14并留退刀余量。"),
    (
        "S12_Motor",
        "T14电机锁紧",
        4,
        10,
        6 + 0.6,
        4,
        4,
        "垫片Ø7×0.6；头高≤1.4，宽≤5.5。图示孔深≥4，需量实长。",
    ),
    (
        "S13_Top",
        "型材顶端",
        3,
        16,
        6 - 2.5,
        12.5,
        None,
        "头Ø10.5×3，沉台深2.5。端孔须大于12.5并留余量。",
    ),
    (
        "S14_Axial",
        "光轴顶端",
        1,
        10,
        5 - 3.25,
        8.25,
        None,
        "超薄头Ø16×3，实测有效牙深大于8.25。CAD刀孔深12仅为包络。",
    ),
    ("S15_Pinch", "法兰侧锁", 1, 16, 12, 3.2, 0, "头Ø7×2.8，AF7螺母两平面平行盘面。"),
    ("S17_Cap", "隔板走线罩", 2, 8, 3, 6, 6.6, "向下穿，左右各一颗。"),
    ("S23_Floor", "底板走线罩", 2, 12, 6, 6, 6.6, "底面向上穿。"),
    ("S22_Sheet", "左右板固定", 16, 6, 0.5, 6, 6.6, "两块侧板各8。"),
    ("S22_Sheet", "后板固定", 8, 6, 0.5, 6, 6.6, "板边密封，不叠加未计厚垫片。"),
    ("S22_Sheet", "顶盖固定", 8, 6, 0.5, 6, 6.6, "八处连接块，压实封边后核对外廓。"),
    ("S22_Sheet", "右侧板联锁角座", 2, 6, 0.5, 6, 6.6, "先按实物确定触发舌行程。"),
    ("S22_Sheet", "前门触发舌", 2, 6, 0.5, 6, 6, "安装模板，按采购件复核。"),
    ("S23_Floor", "连接块到底板", 8, 12, 6, 6, 6.6, "旋至嵌件末端，确认不顶底。"),
    ("S24_PCB", "控制板至托盘", 4, 6, 1.6, 6, 6.6, "PCB按1.6，孔距86×58待实测。"),
    ("S25_Clip", "理线座至型材", 3, 12, 6 + 1.6 + 2.4, 2, 2.3, "Ø9×1.6垫，复核槽深。"),
    ("S27_Switch", "门联锁背装", 2, 14, 9, 6, 6, "背装孔距20为模板。按开关厂家安装面操作。"),
    ("G10_Knob", "快拆门手拧", 4, 6, 0.5, 6, 6.6, "螺纹M3，头Ø12×6，逐件实测。"),
    (
        "B01_Seat",
        "主轴座到底板",
        4,
        35,
        6 + 13 + 7 + 1,
        5,
        0,
        "6+13+7+1，向上穿，Ø10×1垫和AF8防松螺母在上。",
    ),
    ("B04_M4x95", "电机柱", 4, 95, 6 + 70.5 + 6, 3.2, 0, "由底向上，全牙杆，T15大端朝底。"),
    (
        "B04_M4x115",
        "四角隔柱",
        4,
        115,
        6 + 93.5 + 3,
        3.2,
        0,
        "由底向上，先定位再锁，注意底孔有径向余量。",
    ),
    ("B04_M4x16", "常规底板压片", 20, 16, 6 + 4, 3.2, 0, "10片，底面向上穿。"),
    ("B04_M4x16", "控制托盘", 4, 16, 6 + 4, 3.2, 0, "由底向上穿，先于电控板。"),
    ("B04_M4x14", "底板中央倒装压片前", 1, 14, 10, 3.2, 0, "头Ø8×2朝上，Y=-74。"),
    ("B04_M4x14", "底板中央倒装压片后", 1, 14, 8.8, 3.2, 0, "头Ø8×2朝上，Y=-94 额外沉1.2。"),
    ("B04_M4x14", "顶部压片", 4, 14, 6 + 4 - 1.8, 3.2, 0, "头Ø8×2朝上，沉孔深1.8，螺母在下。"),
    ("B04_M4x12", "隔板压片", 20, 12, 3 + 4, 3.2, 0, "头Ø8×2.4向上，螺母在下。"),
    ("B05_M3x10", "A04防夹环", 4, 10, 3 + 3, 2.4, 0, "外耳安装，先锁底部螺母再落隔板。"),
    ("B05_M3x8", "T10霍尔座", 2, 8, 3 + 3 - 1.7, 2.4, 0, "头Ø5.5×2，必须进入沉槽。"),
]


def generate():
    needed = Counter(it["k"] for it in items)
    supplied = Counter()
    rows = []
    for k, place, n, L, t, nut, stop, note in JOINTS:
        supplied[k] += n
        thread = L - t
        assert thread > 0 and (not stop or thread < stop)
        if stop == 0:
            assert thread > nut
        rows.append(
            [
                k,
                place,
                n,
                L,
                round(t, 3),
                round(thread, 3),
                round(min(nut, thread), 3),
                round(thread - nut, 3) if stop == 0 else "",
                round(stop - thread, 3) if stop else "实测" if stop is None else "",
                note,
            ]
        )
    for k, n in supplied.items():
        assert n == needed[k], (k, n, needed[k])
    assert needed["S16_Nut"] == sum(r[2] for r in JOINTS if r[6] == 0 and r[5] == 3.2)
    assert needed["B05_Nut"] == sum(r[2] for r in JOINTS if r[6] == 0 and r[5] == 2.4)
    assert needed["S10_Tnut"] == supplied["S04_Slide"] + supplied["S25_Clip"]
    assert (
        needed["S21_ShellInsert"]
        == supplied["S22_Sheet"] - 2 + supplied["G10_Knob"] + supplied["S23_Floor"] - 2
    )
    assert needed["S18_SeatInsert"] == supplied["S17_Cap"] + supplied["S24_PCB"] + 2
    out = R / "09_完整BOM采购清单" / "V35_紧固件逐处核算.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "BOM图号",
                "安装位置",
                "数量",
                "头下长mm",
                "至首牙夹厚mm",
                "进入量mm",
                "名义啮合上限mm",
                "穿出螺母mm",
                "盲孔或槽底余量mm",
                "装配要求（长度不含头高，实物复核）",
            ]
        )
        w.writerows(rows)
    print(f"{len(rows)} joint rows / {sum(supplied.values())} screws matched to BOM.")


if __name__ == "__main__":
    generate()

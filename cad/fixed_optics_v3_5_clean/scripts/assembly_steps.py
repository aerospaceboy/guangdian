"""Order shared by build notes, print instructions, and the offline viewer."""

from __future__ import annotations
from layout import layout, rotmat
import numpy as np

STEPS = [
    (
        "底板与受力压片",
        "05–07，旧 A07，14B 的 A08",
        "拼齐四块底板，先找平。11 片底板压片中只有中心 (0,−84) 这一片装在底面，用两颗 M4×14 头朝上，Y=−94 处沉 1.2。其余 10 片用 M4×16 由下向上穿。四角粘好增高块和旧脚垫，确认最低螺栓不触地。",
    ),
    (
        "轴承座台外预装",
        "04B，旧 T07，两只 S6001-2Z",
        "T06 两端压入轴承，穿入主轴。下外圈用旧 T07 定位，内圈装 T20。T21 厚 13，侧孔沿 X，对准固定环顶丝。调隙后托住底环直至下一步夹紧。此处不热装嵌件。",
    ),
    (
        "主轴座与电机桥",
        "旧 T14，04B 的 T15，M5×35，M4×95",
        "未装大轮时，底面向上穿 M5×35，穿过 T21 和 T06，法兰上放 Ø10 平垫和 AF8 螺母。用头高≤1.4 的 M3×10 加 0.6 垫将 42ZDT48A 与 T14 松装，4 根 T15 大端朝下，先在中位落入。穿好 M4×95 并交叉紧固。",
    ),
    (
        "双轮与同步带",
        "16T、72T、384-3M-9、T19",
        "装一只 T19。先缩短中心距，带与两轮在轴外啮合后一起落下。对齐中面并按实物锁轴。装带后用细直杆锁电机，按厂家要求张紧。±4 mm 是无带机械行程。",
    ),
    (
        "底层电控与走线",
        "14A 的 P10、E06，底部接线胶套",
        "先装底罩 E06，封闭面朝上，出口向后。再装托盘与板卡。穿线先过胶套，留出插头与尾板活动空间，固定线束，避免扫入运动部件。",
    ),
    (
        "隔板前先锁法兰，再装立柱",
        "T03，侧锁 M4×16，2020×466，旧 A03",
        "预放四个台面螺母，轴顶与 T03 齐平。侧锁第 5 个螺母，平面水平。趁隔板未装锁紧并沿 +X 抽出薄扳手，确认不滑。三柱用 M6×20，四角 A03 用 M4×115。",
    ),
    (
        "隔板台外拼装后下落",
        "08–10、03、14A 的 E05、14B 的 T10",
        "10 片隔板压片都在下方，M4×12 从上穿。台外先装 E05、霍尔座和防夹环，核对三处避让。09 盘避轴槽朝下，中心孔套过已锁法兰。整层沿三根立柱平行下落，接线并锁四角。",
    ),
    (
        "磁标与载物台",
        "02，磁标，M4×8，M8×10",
        "确认第 6 步的法兰已锁紧，工具已撤出。如需调整，先提起隔板。安装磁标，四颗 M4×8 交叉锁紧，再检查 M8 旋入量及盘面。",
    ),
    (
        "空叉座与槽母",
        "旧 01 叉座，M5×20，Ø8.5×0.6 调节垫",
        "在外侧槽放理线夹槽母，内侧槽放两个叉座槽母。先装理线夹和空叉座。由叉口内侧使用短工具。核对滑槽旋合及底隙后再装光学头。",
    ),
    (
        "光学头水平推入",
        "旧 01 相机架与激光夹，M3×6、M3×18",
        "台外装好相机与激光夹。保持设计俯角，先相机、后 A 和 B，从各自叉口水平方向推入。相机禁止自上而下硬塞。锁好枢轴、弧槽和线夹，再接 USB 弯头。",
    ),
    (
        "顶部三角拉板",
        "11–12，两片 A07，M4×14、M6×16",
        "台外先拼合两半拉板，螺母在下面，低头螺钉落入沉孔。左激光尾线从 A06 的 16 宽开口引出，右激光尾线在内侧向后折下，禁止镜像照搬。检查槽母已装，再装到立柱顶面。测量顶盖下方余量，导线不要从螺钉上方跨过。",
    ),
    (
        "固定侧板和后背",
        "14B 的 P12 与 G09，0.5 铝板",
        "先在板件上准备 16 个连接块。联锁与角座在右侧板外装前完成试配。先锁底部连接块，再锁左右和后板，封闭拼缝。门开关按实物确定孔位。",
    ),
    (
        "顶盖、前门与复核",
        "顶盖、前门、触发舌、4 颗手拧螺钉",
        "顶盖用八颗 M3×6 固定，前门用四颗手拧螺钉。先断电手转一圈，检查螺头、霍尔、挡边和线束。完成遮光、联锁、急停和复位实测后方可进行光学联调。",
    ),
]


def classify(it):
    k = it["k"]
    x, y, z = it["pos"]
    if k.startswith(("A01_", "A08_", "G06_")):
        return 1
    if k == "A07_Splice":
        return 1 if z < -60 else 7 if z < 100 else 11
    if k == "S16_Nut":
        if it["g"] == "spin":
            return 6
        if z > 300:
            return 11
        if z in (-12.5, -22.7):
            return 7
        if z == -32.5:
            return 3
        if (x in (-155, -45)) and y in (-201, -143):
            return 5
        return 1
    if k.startswith("B01_") or k == "B04_M4x95":
        return 3
    if k == "B04_M4x16":
        return 5 if x in (-155, -45) and y in (-201, -143) else 1
    if k == "B04_M4x14":
        return 11 if z > 0 else 1
    if k.startswith(("T01_", "T02_", "T06_", "T07_", "T17_", "T20_", "T21_")):
        return 2
    if k.startswith(("S17_", "S18_")):
        return 5 if z < -60 else 7
    if k.startswith(("T11_", "T12_", "T14_", "T15_", "T18_", "S12_", "S19_")):
        return 3
    if k.startswith(("T05_", "T13_", "T16_", "T19_")):
        return 4
    if k.startswith(("P10_", "S24_", "E03_", "E06_")):
        return 5
    if k == "E04_Boot":
        return 5 if z < -60 else 7
    if k == "S23_Floor":
        return 5 if y == -195 else 12
    if k.startswith(("T03_", "S15_", "A03_", "A05_", "S11_", "B04_M4x115")):
        return 6
    if k.startswith(("A02_", "A04_", "E05_", "T09_", "T10_", "B05_", "B04_M4x12")):
        return 7
    if it["g"] == "spin":
        return 8
    if k.startswith(("P03_", "P11_", "S04_", "S10_", "S20_", "S25_", "S26_")):
        return 9
    if it["g"] == "optic" or k.startswith(("S01_", "S02_", "S03_", "S05_", "S06_", "S08_")):
        return 10
    if k.startswith(("A06_", "S13_")):
        return 11
    if k.startswith(("G03_", "G04_", "G08_", "G10_")):
        return 13
    if k == "S22_Sheet" and (z == 365 or y == 125.5):
        return 13
    if it["g"] == "cover":
        return 12
    raise KeyError(k)


def fly(it, step):
    x, y, z = it["pos"]
    k = it["k"]
    if k.startswith(("S", "B")) or k == "G10_Knob":
        return (
            rotmat(it["rz"], 2) @ rotmat(it["ry"], 1) @ rotmat(it["rx"], 0) @ np.array([0.0, 0.0, 28.0])
        ).tolist()
    if step == 1 and z <= -119:
        return [0, 0, -60]
    if step == 1 and k == "A07_Splice":
        return [0, 0, 48]
    if step == 1:
        return [35 if x > 0 else -35, 0, -30] if k != "A01_Base_FR" else [0, 0, -60]
    if step == 7:
        return [0, 0, 135]
    if step == 9:
        return [0, 0, 70]
    if step == 10:
        nearest = min(layout.values(), key=lambda a: np.linalg.norm(np.array(it["pos"]) - a[0]))
        return (75 * rotmat(nearest[1], 2)[:, 1]).tolist()
    if k == "G02_Rear":
        return [0, -110, 0]
    if k in ("G03_Door", "G08_Key"):
        return [0, 110, 0]
    if step == 12:
        return [100 if x > 0 else -100, 0, 0]
    return [0, 0, 85]

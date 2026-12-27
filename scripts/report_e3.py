"""Build the offline E3 verification handout from recorded JSON evidence only."""

from __future__ import annotations
import argparse
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.reporting import _fonts, Page, TEAL, GRAY, INK, PALE, EDGE, BG, WARN

ORANGE = "#C76324"
GOLD = "#FFF1E1"
E2 = "#8AA4B6"
WHITE = "#FFFFFF"
MODELS = ("disc", "cube", "cone", "pockets", "through", "free")
NAMES = ("圆柱", "方体", "圆锥", "偏心盲孔与方槽", "偏心通孔", "连续曲面")


class Report(Page):
    def begin(self, n, heading, subtitle):
        self.rect(0, 0, self.w, 7, TEAL)
        self.text(34, 37, "光电三维测量    /    V3.5    ·    E3", 10, TEAL, True)
        self.text(561, 37, f"离线验证    /    2026-12-27    /    {n:02d}", 9, GRAY, False, "right")
        self.text(34, 80, heading, 23, INK, True)
        self.text(34, 107, subtitle, 10, GRAY, width=525)
        self.stroke(34, 121, 561, 121)

    def end(self, n, note):
        self.stroke(34, 789, 561, 789)
        self.text(34, 811, note, 8.5, GRAY, width=454)
        self.text(561, 811, f"{n:02d}   /   04", 9, TEAL, True, "right")
        self.c.showPage()

    def key(self, x, y, label, color):
        self.rect(x, y - 8, 12, 8, color, 2)
        self.text(x + 18, y, label, 9, GRAY)

    def note(self, y, heading, lines, warn=False):
        self.rect(34, y, 527, 34 + len(lines) * 17, GOLD if warn else PALE, 5)
        self.text(48, y + 20, heading, 10, WARN if warn else TEAL, True)
        for j, line in enumerate(lines):
            self.text(48, y + 39 + j * 17, line, 9.5, INK, width=495)

    def precision(self, records, baseline):
        self.begin(
            1,
            "六种工件的体积误差",
            "V3.5 名义光路与实拍内参。用 36 个工位拟合转轴，再按 0.5° 生成整圈图像，未使用体积补偿。",
        )
        peak = max(abs(e) for key in MODELS for e in records[key]["errors_pct"])
        self.metric(34, 139, 168, "三法最大绝对相对误差", f"{peak:.3f}%", True)
        self.metric(213, 139, 168, "六件均满足各自参考值", "6 / 6")
        self.metric(392, 139, 169, "每件采集工位", "720")
        self.section(234, "高度场主值的绝对相对误差")
        self.key(430, 234, "E2", E2)
        self.key(505, 234, "E3", TEAL)
        x0, x1 = 143, 514
        for i in range(5):
            x = x0 + (x1 - x0) * i / 4
            self.stroke(x, 256, x, 440, EDGE, 0.55)
            self.text(x, 251, f"{.1*i:.1f}%", 8.5, GRAY, False, "center")
        table = []
        for i, k in enumerate(MODELS):
            row = records[k]
            err = list(map(abs, row["errors_pct"]))
            y = 270 + i * 31
            self.text(34, y + 3, NAMES[i], 10, INK, True, width=106)
            for color, q, dy in ((E2, baseline[k], -8), (TEAL, err[0], 2)):
                w = q * (x1 - x0) / 0.4
                self.rect(x0, y + dy, max(1, w), 7, color, 1.5)
                self.rect(x0 + w + 2, y + dy - 1, 39, 9, WHITE)
                self.text(
                    x0 + w + 5, y + dy + 6.5, f"{q:.3f}%", 8.3, GRAY if color == E2 else TEAL, True
                )
            table.append(
                [
                    NAMES[i],
                    f"{row['truth_mm3']/1000:.3f}",
                    f"{row['live']['volume_cm3']:.3f}",
                    *[f"{e:.3f}%" for e in err],
                    f"{(.3 if i<3 else .5 if i<5 else .8):.1f}%",
                ]
            )
        self.section(469, "三种积分方法对照")
        self.table(
            486,
            [103, 82, 82, 69, 65, 65, 61],
            ["工件", "真值 cm³", "主值 cm³", "高度场", "分层", "网格", "参考上限"],
            table,
            line=26,
        )
        self.note(
            688,
            "如何解读",
            [
                "此表来自图像仿真。控制器使用实际 C 代码，串口、时钟、电压、驱动应答和图像均为模拟。",
                "三种积分共享同一份测量点云，同时受标定、遮挡及分度误差影响。现场精度要用独立标准件验证。",
            ],
        )
        self.end(1, "主值为高度场积分。表内百分数均与解析体积比较。X02 和 X03 的适用范围见下页。")

    def limitations(self, r, model):
        self.begin(
            2,
            "双光复核与试块的可测范围",
            "对照同一位置的两路高度，在融合之前发现错位。缺少回波的区域保留未知标记。",
        )
        offset = r["offset"]["live"]["channel_agreement"]
        cone = r["cone"]["live"]["channel_agreement"]
        dark = r["shadow"]["live"]
        sat = r["glare"]["live"]["signal_quality"]["laser_a"]
        self.section(150, "模拟异常与处理")
        self.table(
            167,
            [140, 202, 185],
            ["工况", "观测结果", "处理"],
            [
                [
                    "正常圆锥斜面",
                    f"共同表面 {cone['common_body_cells']:,} 格，高差 {cone['bias_mm']:+.3f} mm",
                    "通过斜面同位置比较",
                ],
                [
                    "右光条竖向错开 1 px",
                    f"两路中位高差 {offset['bias_mm']:+.3f} mm",
                    "复核光平面和基准面",
                ],
                ["局部反光过曝", f"左侧 {sat['clipped_frames']} 个工位饱和", "提示检查曝光和反射"],
                [
                    "圆柱顶面无回波区",
                    f"缺测 {100*dark['missing_fraction']:.3f}%，上界 {dark['missing_bound_cm3']:.2f} cm³",
                    "保留缺测，不启用补偿",
                ],
            ],
            line=28,
        )
        self.rect(34, 325, 527, 48, BG, 5)
        self.text(
            48,
            345,
            f"无回波区的主值误差为 {abs(r['shadow']['errors_pct'][0]):.3f}%，三法极差仅 {dark['spread_pct']:.3f}%。",
            10,
            INK,
            True,
        )
        self.text(
            48,
            363,
            "真实通孔需要观测到底面。缺测上界只覆盖未知格点，无法估计材料反射和隐藏空腔。",
            9,
            GRAY,
        )
        self.section(402, "V3.5 两件试块的几何对照")
        # Equal-scale vertical sections of the nominal solids through y=0.
        self.rect(34, 417, 251, 193, BG, 5)
        self.rect(297, 417, 264, 193, BG, 5)
        self.text(48, 439, "X02    孔槽试块", 11, TEAL, True)
        self.text(312, 439, "X03    双峰试块", 11, TEAL, True)

        def section(x, ranges, scale):
            for x0, x1, z0, z1, color in ranges:
                self.rect(
                    x + x0 * scale, 580 - z1 * scale, (x1 - x0) * scale, (z1 - z0) * scale, color
                )
            self.stroke(x - 81, 581, x + 81, 581, GRAY, 0.7)

        section(
            158,
            [
                (-40, 40, 0, 120, TEAL),
                (-27.5, -12.5, 115, 120, BG),
                (-7.5, 7.5, 115, 120, BG),
                (12.5, 27.5, 115, 120, BG),
            ],
            1.07,
        )
        section(
            428,
            [
                (-45, 45, 0, 45, TEAL),
                (-32, 32, 45, 57, TEAL),
                (-32, -9, 57, 65, TEAL),
                (9, 32, 57, 65, TEAL),
                (-34, -2, 65, 100, TEAL),
                (4, 32, 65, 95, TEAL),
                (-34, -32, 45, 65, ORANGE),
                (-9, -2, 57, 65, ORANGE),
                (4, 9, 57, 65, ORANGE),
            ],
            1.07,
        )
        self.text(160, 600, "中央剖面    ·    名义高度 120 mm", 9, GRAY, False, "center")
        self.key(341, 600, "实体", TEAL)
        self.key(414, 600, "顶面不可见的空腔", ORANGE)
        gauge = r["gauge"]
        twin = r["overhang"]
        self.text(
            34,
            634,
            f"X02    实体 {gauge['truth_mm3']/1000:.3f} cm³，模拟读数 {gauge['live']['volume_cm3']:.3f} cm³，主值误差 {abs(gauge['errors_pct'][0]):.3f}%。",
            10,
            INK,
            True,
        )
        self.text(
            34,
            655,
            f"X03    实体 {twin['truth_mm3']/1000:.3f} cm³，模拟读数 {twin['live']['volume_cm3']:.3f} cm³，主值偏差 {twin['errors_pct'][0]:+.3f}%。",
            10,
            INK,
            True,
        )
        v = model["specimens"]["X03_FreeformTest"]
        self.note(
            677,
            "X03 有局部倒扣，仅用于复核遮挡",
            [
                f"若完整看见最高表面，向下积分仍会多计 {v['hidden_mm3']/1000:.3f} cm³。实际遮挡又会导致漏算，偏差可能反向。",
                "程序不扣除固定差值。此件可用于检查台阶、遮挡和不确定区域，不作为无倒扣标定标准件。",
            ],
            True,
        )
        self.end(
            2, "名义实体来自已存 SolidWorks 体积记录，并用 STL 复核。剖面只显示经过轴心的一条截线。"
        )

    def speed(self, perf, old, new, general, contest):
        self.begin(
            3,
            "速度与独立验证",
            "五组历史实拍单光条用于比较中心线提取速度。体积与整机时间来自模拟验证。",
        )
        l = perf["sensors"]["2000"]
        s = perf["replays"]
        prev = sum(i["E2_s"] for i in s)
        now = sum(i["E3_s"] for i in s)
        self.metric(34, 138, 167, "2000 μs  实拍中位耗时", f"{l['E3_median_ms']:.2f} ms", True)
        self.metric(211, 138, 170, "三件复算耗时合计", f"{now:.2f} s")
        self.metric(391, 138, 170, "并行测试时的三件计时", f"{contest['elapsed_s']:.2f} s")
        self.section(230, "E2 与 E3 使用相同输入")
        rows = [
            [
                f"实拍  {k} μs",
                f"{perf['sensors'][k]['E2_median_ms']:.2f} ms",
                f"{perf['sensors'][k]['E3_median_ms']:.2f} ms",
                f"{perf['sensors'][k]['speedup']:.2f} 倍",
            ]
            for k in ("1000", "2000", "5000", "10000", "20000")
        ]
        rows.append(["三件截面复算", f"{prev:.2f} s", f"{now:.2f} s", f"{prev/now:.2f} 倍"])
        self.table(247, [166, 124, 124, 113], ["项目", "E2", "E3", "提速"], rows, line=23)
        self.text(
            34,
            425,
            f"每种曝光交替测量 {perf['repetitions']} 轮，共 {perf['image_trials']} 次。原始坐标、强度、阈值、差分图与掩码逐项一致。",
            9,
            GRAY,
            width=527,
        )
        self.text(
            34,
            441,
            "复算为三个独立样例的中位时间之和，不含导出与绘图。整机模拟还包括生成图像、保存截面和导出结果。",
            9,
            GRAY,
            width=527,
        )
        self.section(470, "标定的取舍")
        values = [
            ("9 个独立高度的 Z 向 RMS", "overall_z_rms_mm"),
            ("棋盘内点 RMS，左右均值", "plane_rmse_mm"),
            ("转轴中心偏差", "axis_center_error_mm"),
            ("转轴径向残差", "axis_radial_rmse_mm"),
        ]

        def fmt(r, k):
            x = r[k]
            v = sum(x) / len(x) if isinstance(x, list) else x
            return f"{v:.4f}"

        self.table(
            485,
            [261, 133, 133],
            ["项目", "E2 / mm", "E3 / mm"],
            [[n, fmt(old, k), fmt(new, k)] for n, k in values],
            line=23,
        )
        self.text(
            34,
            620,
            "棋盘拟合残差和转轴径向残差略有增加。九个独立高度使用无噪声射线，只检验标定和几何变换。",
            9.4,
            GRAY,
            width=527,
        )
        self.section(652, "独立成像模型与实物边界")
        self.text(
            34,
            678,
            "另外五种偏心或旋转样件采用独立光学模糊模型、亮度变化和背景纹理。三法中最大绝对相对误差",
            9.6,
            INK,
            width=527,
        )
        self.text(
            34,
            698,
            f"从 E2 的 {general[0]:.3f}% 降到 E3 的 {general[1]:.3f}%。更换姿态与噪声后，E3 的最大值为 {general[2]:.3f}%。",
            9.6,
            INK,
            width=527,
        )
        self.rect(34, 719, 527, 49, GOLD, 5)
        self.text(
            47, 740, "装机后需重新标定双光平面和转轴，并用已知真值的独立工件复核。", 10, WARN, True
        )
        self.text(
            47,
            757,
            "模拟时钟不包含真实电机响应、相机阻塞和人工换件。600 秒现场指标仍待验证。",
            9.3,
            WARN,
        )
        self.end(3, "数据来自本机实拍文件回放、独立成像仿真和虚拟工作站。未驱动任何实物设备。")

    def desktop(self, folder, program, ref, pair):
        self.begin(
            4,
            "虚拟整机的三件流程",
            "窗口操作验收使用 360 个工位标定转轴。每件采集 720 个工位，三件共 6480 帧，全部回放一致。",
        )
        cases = ("圆柱", "偏心盲孔与方槽", "连续曲面")
        self.section(152, "打包程序生成的高度图")
        for i, label in enumerate(cases):
            x = 34 + i * 180
            self.rect(x, 166, 167, 135, BG, 4)
            self.image(x + 19.5, 170, 128, 127, folder / f"example_{i+1}.png")
            self.text(x + 83.5, 319, f"{i+1}    {label}", 10, TEAL, True, "center")
        readings = []
        for i, (row, orig, item) in enumerate(
            zip(program["scans"], ref["rows"], program["competition"]["items"])
        ):
            if row["case"] != orig["case"] or not row["replay_identical"]:
                raise ValueError("Unverified data")
            readings.append(
                [
                    cases[i],
                    f"{row['truth_cm3']:.3f}",
                    f"{item['raw_cm3']:.3f}",
                    f"{orig['errors_pct'][0]:.3f}%",
                    f"{row['errors_pct'][0]:.3f}%",
                ]
            )
        self.table(
            336,
            [121, 100, 106, 100, 100],
            ["工件", "真值 cm³", "E3 主值 cm³", "E2 主值误差", "E3 主值误差"],
            readings,
            line=24,
        )
        self.text(
            34,
            452,
            "圆柱主值误差略增。孔槽件和曲面误差降低。与第一页的差异来自两条验收路径的轴标定采样密度。",
            9.5,
            GRAY,
            width=526,
        )
        self.section(488, "相同条件下的版本计时对照")
        self.text(
            34,
            512,
            "两个版本分别预热，用同一台电脑依次测量。每轮新建目录、重新标定，按 0.5° 采集并保存 NPZ。",
            9.4,
            INK,
            width=526,
        )
        if [v["version"] for v in pair["runs"]] != ["E2", "E3", "E3", "E2"]:
            raise ValueError("Timing experiment incomplete")
        avg = pair["mean_s"]
        marks = []
        for version in ("E2", "E3"):
            rows = [v for v in pair["runs"] if v["version"] == version]
            marks.append(
                [
                    version,
                    "、".join(str(v["trial"]) for v in rows),
                    *[f"{v['seconds']:.2f} s" for v in rows],
                    f"{avg[version]:.2f} s",
                ]
            )
        self.table(
            529,
            [80, 99, 112, 112, 124],
            ["版本", "顺序", "第 1 次", "第 2 次", "均值"],
            marks,
            line=26,
        )
        rate = pair["gain_pct"]
        self.text(
            34,
            631,
            f"三件计时均值{'减少' if rate>=0 else '增加'} {abs(rate):.1f}%。计时从标定完成后开始，终点为第三件结果被接收。",
            10.3,
            TEAL,
            True,
            width=526,
        )
        self.text(
            34,
            651,
            "每轮均包含图像模拟、处理和结果写盘。未纳入标定、事后复算、真实设备延迟和人工换件。",
            9.5,
            GRAY,
            width=526,
        )
        self.note(
            681,
            "上机验收顺序",
            [
                "先核对供电与防护，断开激光负载测试转台，再用装好的设备重新拟合双光平面和回转轴。",
                "使用独立标准件复测偏差和重复性。保留第一圈原图，记录包括换件在内的真实总时间。",
            ],
        )
        self.end(4, "E3 为电脑端算法版本，沿用 E2 下位机协议。串口、相机和光源均未在本轮接入。")


def render(data, output):
    def read(name):
        return json.loads((data / (name + ".json")).read_text("utf-8-sig"))

    records = {r["run"]: r for r in read("scan_matrix")["runs"]}
    old = read("baseline")
    if not all(
        max(abs(v) for v in records[k]["errors_pct"]) < bound
        for k, bound in zip(MODELS, (0.3, 0.3, 0.3, 0.5, 0.5, 0.8))
    ):
        raise ValueError("Six-shape result does not pass the stated limits")
    _fonts()
    p = Report("光电三维测量 · E3 算法离线验证")
    p.precision(records, old)
    p.limitations(records, read("cad_check"))
    newcases = read("independent")
    peaks = [
        max(abs(v) for row in newcases[label]["events"] for v in row["errors_pct"])
        for label in ("E2", "E3", "E3_shifted")
    ]
    p.speed(
        read("comparison"),
        read("depth_e2"),
        read("depth_e3"),
        peaks,
        read("gui_contest")["competition"],
    )
    p.desktop(data, read("gui_contest"), read("e2_desktop_reference"), read("paired"))
    p.c.save()
    with output.open("xb") as fp:
        fp.write(p.buffer.getvalue())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "docs/validation/e3")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    render(args.data, args.out)

"""Render the four-page E4 brief from checked local numerical records."""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.reporting import _fonts, Page, TEAL, GRAY, INK, PALE, EDGE, BG, WARN

GOLD = "#FFF2DF"
ORANGE = "#C66328"
SLATE = "#92AABB"
NAMES = {
    "disc": "圆柱",
    "cube": "方体",
    "cone": "圆锥",
    "pockets": "偏心盲孔和方槽",
    "through": "偏心通孔",
    "free": "连续起伏曲面",
}
LIMITS = [0.30, 0.30, 0.30, 0.50, 0.50, 0.80]


class Brief(Page):
    def head(self, page, title, subtitle):
        self.rect(0, 0, self.w, 7, TEAL)
        self.text(34, 36, "光电三维测量     /     V3.5    ·    E4", 10, TEAL, True)
        self.text(
            561,
            36,
            f"离线验证     /     2026-12-27     /     {page:02d}",
            9,
            GRAY,
            False,
            "right",
        )
        self.text(34, 80, title, 23, INK, True)
        self.text(34, 107, subtitle, 10, GRAY, width=525)
        self.stroke(34, 121, 561, 121)

    def foot(self, page, note):
        self.stroke(34, 789, 561, 789)
        self.text(34, 812, note, 8.5, GRAY, width=462)
        self.text(561, 812, f"{page:02d}   /   04", 9, TEAL, True, "right")
        self.c.showPage()

    def note(self, y, title, *items, warn=False):
        self.rect(34, y, 527, len(items) * 17 + 36, GOLD if warn else PALE, 5)
        self.text(48, y + 21, title, 10, WARN if warn else TEAL, True)
        for j, item in enumerate(items):
            self.text(48, y + 40 + 17 * j, item, 9.5, INK, width=497)

    def accuracy(self, matrix, independent, depth):
        self.head(
            1,
            "六种模拟工件的体积误差",
            "以已标定的相机内参投影模拟光条。每件 720 个工位，经过提取、三角化、融合和三法积分。",
        )
        peak = max(abs(x) for key in NAMES for x in matrix[key]["errors_pct"])
        self.metric(34, 140, 169, "六件三法最大绝对误差", f"{peak:.4f}%", True)
        self.metric(213, 140, 168, "独立高度验证 RMS", f"{depth['overall_z_rms_mm']:.4f} mm")
        self.metric(391, 140, 170, "整圈图像工况通过数", f"{len(matrix)} / 17")
        self.section(236, "未补偿体积    /    各方法相对解析真值的绝对误差")
        rows = []
        for (key, name), limit in zip(NAMES.items(), LIMITS):
            r = matrix[key]
            assert max(map(abs, r["errors_pct"])) < limit and not r["live"]["warnings"]
            rows.append(
                [
                    name,
                    f"{r['live']['volume_cm3']:.3f}",
                    *[f"{abs(x):.4f}%" for x in r["errors_pct"]],
                    f"{limit:.1f}%",
                ]
            )
        self.table(
            251,
            [115, 92, 80, 80, 80, 80],
            ["模拟工件", "主值 / cm³", "高度场", "分层", "网格", "参考上限"],
            rows,
            line=27,
        )
        self.text(
            34,
            462,
            "独立标定使用 7 个模拟棋盘姿态、空盘和 36 个角度的偏心圆柱。三法都使用同一组观测。",
            9.5,
            GRAY,
            width=525,
        )
        self.section(498, "更换工件尺寸、摆位和成像模型")
        rows = []
        for row in independent:
            errors = [abs(x) for r in row["events"] for x in r["errors_pct"]]
            rows.append(
                [
                    f"{row['phase']:g}°",
                    row["seed"],
                    len(row["events"]),
                    f"{max(errors):.4f}%",
                    sum(bool(r["result"]["warnings"]) for r in row["events"]),
                ]
            )
        last = self.table(
            511,
            [108, 117, 82, 122, 98],
            ["附加旋转", "噪声种子", "样件数", "三法最大误差", "有告警件数"],
            rows,
            line=25,
        )
        self.text(
            34,
            last + 20,
            "另一成像模型将投影曲线按弧长加权，再施加可变光学模糊和噪声。孔槽样件额外模拟遮挡。",
            9.5,
            GRAY,
            width=525,
        )
        self.note(
            660,
            "装机后需要再次验证",
            "历史实拍能验证相机标定和光条提取。这里的体积均来自模拟，尚无实机整圈图像和独立体积真值。",
            "X03 存在局部倒扣，遮挡会使顶面不完整。该工况用于检验告警，未列入六件精度统计。",
            warn=True,
        )
        self.foot(
            1,
            "数据见 scan_matrix.json、independent.json 和 depth.json。误差上限沿用项目验收条件。",
        )

    def risks(self, raw, image_case, folder):
        self.head(
            2,
            "局部异常怎样影响测量",
            "在同一份模拟圆柱截面上加入已知扰动。橙框标出双光高差，白框标出半圈高差，红框标出疑似重复层。",
        )
        a, b = raw["versions"]["E3"], raw["versions"]["E4"]
        for j, (case, label) in enumerate(
            [
                ("one_beam", "单侧局部高差"),
                ("both_late", "后半圈共同漂移"),
                ("dense_high", "密集重复回波"),
            ]
        ):
            x = 34 + j * 179
            path = folder / (case + ".png")
            assert path.is_file()
            self.image(x, 143, 169, 158, path)
            self.text(x + 84.5, 324, label, 10, INK, True, "center")
        self.section(367, "同一输入的主值绝对相对误差")
        rows = []
        for k, name, decision in [
            ("clean", "无扰动对照", "正常"),
            ("one_beam", "左光局部 +2.20 mm", "标出异常坐标"),
            ("both_late", "后半圈局部 +0.80 mm", "两路提示复核"),
            ("whole_late", "后半圈整体 +0.24 mm", "提示检查装夹"),
            ("dense_high", "单侧重复层 +19 mm", "排除重复并复核"),
            ("dense_low", "单侧重复层 −15 mm", "排除重复并复核"),
            ("repeated_layer", "两半圈均有重复层", "保留并复核"),
        ]:
            rows.append(
                [
                    name,
                    f"{a[k]['absolute_error_pct']:.4f}%",
                    f"{b[k]['absolute_error_pct']:.4f}%",
                    decision,
                ]
            )
        self.table(381, [176, 95, 95, 161], ["注入条件", "E3", "E4", "E4 处理"], rows, line=25)
        self.text(
            34,
            606,
            "前三个高差工况的三法极差都低于 0.03%。单看三法极差会漏报，复核提示本身不改写读数。",
            9.5,
            GRAY,
            width=525,
        )
        n = b["dense_high"]["repeatability"]["secondary_echo"]["laser_a"]["removed"]
        m = b["repeated_layer"]["repeatability"]["secondary_echo"]["laser_a"]["preserved"]
        old, new = (image_case["runs"][k] for k in ("E3", "E4"))

        def change(k):
            start, end = (abs(x[k]["errors_pct"][0]) for x in (old, new))
            return f"{start:.4f}% 降到 {end:.4f}%"

        self.note(
            627,
            "再从像素验证一次",
            f"上表的两次单侧重复层试验各排除 {n:,} 点。两个半圈都异常时，保留 {m:,} 个候选点并标记复核。",
            "另外在合成照片上叠加第二条光带，再提取和三角化。同一组截面分别交给 E3 和 E4 融合。",
            f"高层回波的体积误差从 {change('high')}。低层回波从 {change('low')}。",
            "只有同工位直接回波、另一光束与另一半圈的观测都支持时才排除重复点。现场仍需检查反光和遮挡。",
            warn=True,
        )
        self.foot(
            2, "数据见 risks.json 和 image_echo.json。光带叠加试验不能代表所有实物的反射特性。"
        )

    def speed(self, r, photos):
        self.head(
            3,
            "实拍光条提取与点云回放",
            "同机交替运行 E3 和 E4。图像端使用多核 CPU，点云端使用 RTX 4060 Laptop GPU 或纯 CPU。",
        )
        cases = ("1000", "2000", "5000", "10000", "20000")
        frames = r["images"]
        self.section(153, "历史单光条照片    /    每帧中位耗时")
        self.rect(372, 145, 13, 7, SLATE)
        self.text(391, 152, "E3", 9, GRAY)
        self.rect(442, 145, 13, 7, TEAL)
        self.text(461, 152, "E4    ·    毫秒", 9, GRAY)
        maximum = max(v for n in cases for v in frames[n]["median_ms"].values())
        for j, key in enumerate(cases):
            y = 182 + j * 48
            row = frames[key]
            self.text(34, y + 8, f"{int(key):,} μs", 10, INK, True)
            self.text(34, y + 22, f"{row['points'][0]:,} 点", 9, GRAY)
            for i, (version, color) in enumerate([("E3", SLATE), ("E4_CPU", TEAL)]):
                val = row["median_ms"][version]
                width = 355 * val / maximum
                self.rect(124, y + i * 14, width, 9, color, 2)
                self.text(132 + width, y + 8 + i * 14, f"{val:.2f}", 9, INK)
        times = r["cycles"] * r["timed_calls_per_cycle"]
        self.text(
            34,
            430,
            f"每版每组计时 {times} 次，另做预热。五组原始坐标、强度、阈值、二值掩码和差分图逐项一致。",
            9.5,
            GRAY,
            width=525,
        )
        self.section(472, "三件截面复算    /    单轮三件总耗时的中位数")
        rows = []
        med = r["median_total_seconds"]
        for k, title in [
            ("E3", "E3 原版"),
            ("E4_CPU", "E4 仅 CPU"),
            ("E4_CUDA", "E4 混合计算"),
        ]:
            v = r["median_stage_seconds"][k]
            rows.append(
                [
                    title,
                    f"{v['echo']:.3f}",
                    f"{v['outliers']:.3f}",
                    f"{v['grid']:.3f}",
                    f"{med[k]:.3f}",
                ]
            )
        self.table(
            488,
            [133, 99, 105, 96, 94],
            ["回放方式", "回波 / s", "去离群 / s", "建图 / s", "总计 / s"],
            rows,
            line=27,
        )
        self.text(
            34,
            619,
            "仅列部分阶段。总计还包含读盘、坐标变换、质量复核、分层和网格积分。各项分别取中位数。",
            9.5,
            GRAY,
            width=525,
        )
        cold = median(r["fresh_driver_ms"])
        photo = {
            item["exposure_us"]: item["saturated_fraction"] for item in photos["single_stripe"]
        }
        self.note(
            638,
            "比较范围",
            f"点云复算包含主机和显卡间的数据传输。首次初始化中位耗时 {cold:.1f} ms，单列在连续复算计时之外。",
            "输入为三件各 720 工位的已有截面。三法原始值、点数、缺测率、高度图和点云预览校验一致。",
            f"历史相机复验采用 {photos['camera']['valid_views']} 张照片，重投影 RMS 为 {photos['camera']['fit_rms_px']:.4f} px。",
            f"历史单光条饱和比例从 2,000 μs 的 {photo[2000]:.2%} 升至 5,000 μs 的 {photo[5000]:.2%}。装机先试 2,000 μs，逐路检查饱和及断线。",
        )
        self.foot(
            3,
            "数据见 comparison.json 和 saved_frames.json。复算不重提光条，不另存图像、点云和报告。",
        )

    def contest(self, r, tests, matrix):
        self.head(
            4,
            "从模拟采集到三件出结果",
            "分别运行独立 Windows 软件包。完成虚拟标定后开启三件计时，逐件处理圆柱、孔槽和自由曲面。",
        )
        self.metric(34, 140, 169, "E3 平均用时", f"{r['mean_s']['E3']:.2f} s")
        self.metric(213, 140, 168, "E4 平均用时", f"{r['mean_s']['E4']:.2f} s", True)
        self.metric(391, 140, 170, "总耗时下降", f"{r['reduction_pct']:.2f}%", True)
        self.section(238, "完整工作站试验    /    每轮 6,480 帧")
        rows = []
        for run in r["runs"]:
            rows.append(
                [
                    run["trial"],
                    run["version"],
                    f"{sum(run['frames_s']):.2f}",
                    f"{sum(run['processing_and_save_s']):.2f}",
                    f"{run['seconds']:.2f}",
                    "一致" if run["replay_identical"] else "异常",
                ]
            )
        self.table(
            253,
            [56, 63, 109, 113, 100, 86],
            ["次序", "版本", "模拟取帧 / s", "处理写入 / s", "总计 / s", "复算"],
            rows,
            line=26,
        )
        self.text(
            34,
            407,
            "计时含虚拟图像生成、处理、结果保存和报告。未计开机、前置标定、结果复算、真实换件和电机等待。",
            9.2,
            GRAY,
            width=525,
        )
        self.section(451, "如何选择采集方式")
        self.table(
            466,
            [100, 119, 308],
            ["工况", "建议步距", "操作要点"],
            [
                ["装机调试", "0.5°", "首轮保留 BMP 原图，检查反射、遮挡与双光标定。"],
                ["计时演练", "0.5°", "已验证标定后可用 NPZ。每件包含 1,440 份截面。"],
                ["局部复查", "0.25°", "工位翻倍。核对测量时间，不假定加密必然更准。"],
                ["快速预览", "1°", "仅作预览。出现半圈高差或缺测时先排查原因。"],
            ],
            line=28,
        )
        frames = sum(row["frames"] for row in matrix.values())
        self.note(
            643,
            "离线验证边界",
            f"离线回归通过 {tests['passed']} 项。17 组图像工况共 {frames:,} 帧，逐轮核对首次计算和回放。",
            "计时只比较同机两轮均值。更换电脑、磁盘或真实相机后，用时需要重新测量。",
            "装机后应先检查供电和安全保护，再独立标定双激光与转轴，最后用有真值的标准件实测。",
            warn=True,
        )
        self.foot(
            4,
            "数据见 paired.json、regression.json 和 portable.json。全程未向任何实物发送运动或出光命令。",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / "docs/validation/e4")
    cli = p.parse_args()

    def read(key):
        return json.loads((cli.data / (key + ".json")).read_text("utf8"))

    _fonts()
    b = Brief("Opto3D E4 算法优化与离线验证")
    matrix = read("scan_matrix")
    assert len(matrix) == 17
    b.accuracy(matrix, read("independent"), read("depth"))
    b.risks(read("risks"), read("image_echo"), cli.data)
    b.speed(read("comparison"), read("saved_frames"))
    b.contest(read("paired"), read("regression"), matrix)
    b.c.save()
    (cli.data / "E4_算法优化与离线验证.pdf").write_bytes(b.buffer.getvalue())


if __name__ == "__main__":
    main()

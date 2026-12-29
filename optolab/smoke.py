"""Exercise the actual desktop controls on synthetic fixtures. No hardware access."""

from __future__ import annotations
import hashlib
import sys
import time
from pathlib import Path
import traceback
import numpy as np
from PyQt5.QtGui import QFontDatabase
from opto3d.utils.atomic import write_json


def block_io():
    def deny(*args, **kwargs):
        raise RuntimeError("测试禁止访问设备")

    def hook(name, args):
        if name in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise RuntimeError("离线验证禁止网络连接")

    sys.addaudithook(hook)
    from opto3d.camera import hik_camera, mvs_sdk
    import serial, serial.tools.list_ports

    serial.Serial.open = deny
    serial.tools.list_ports.comports = deny
    for module in (hik_camera, mvs_sdk):
        for name in ("load_mvs_sdk", "enumerate_cameras", "get_sdk_version"):
            if hasattr(module, name):
                setattr(module, name, deny)


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def exercise(app, w, folder, full):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    block_io()
    info = dict(ok=False, hardware=False, network=False, full=full, pages=[], exports=[])
    t0 = time.monotonic()

    def wait(check=True):
        start = time.monotonic()
        while w.job:
            app.processEvents()
            if time.monotonic() - start > 400:
                w.cancel()
                raise TimeoutError("界面任务未结束")
            time.sleep(0.012)
        for _ in range(3):
            app.processEvents()
        if check and w.last_error:
            raise RuntimeError(w.last_error)

    def click(b):
        require(b.isEnabled() and b.isVisible(), "按钮不可用 " + b.text())
        b.click()
        wait()

    def capture(tag):
        wait()
        require(w.grab().save(str(folder / (tag + ".png"))), "未能保存窗口截图")
        info["pages"].append(tag)

    def protect():
        return {
            str(p.relative_to(w.examples)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in w.examples.rglob("*")
            if p.is_file()
        }

    def output(action):
        before = w.last_output
        action()
        wait()
        require(w.last_output and w.last_output != before, "没有新输出")
        stage = w.last_output
        for f in ("实验报告.html", "明细.csv"):
            require((stage / f).stat().st_size > 45, "缺少导出文件 " + f)
        info["exports"].append(stage.name.split("_")[0])
        return stage

    try:
        w.resize(1340, 845)
        wait()
        if sys.platform == "win32":
            require("Microsoft YaHei UI" in QFontDatabase().families(), "缺少中文字体")
        saved = protect()
        require(w.ready_demo and len(w.catalog.records) == 12, "示例报告未载入")
        w.pick_export = lambda: str(folder)
        batch = w.stats.series
        require(len(batch.counted) == 4 and len(batch.excluded) == 2, "首测数量错误")
        info["repeatability"] = {
            "mean": batch.mean,
            "std": batch.deviation,
            "n": len(batch.counted),
        }
        capture("01_复测统计")
        dest = output(w.stats.export)
        click(w.stats.clear)
        require(not w.stats.series.chosen, "无法清除选择")
        w.stats.apply_plan(dest / "复测方案.json")
        wait()
        require(
            w.stats.series.mean == batch.mean and len(w.stats.series.chosen) == 6, "不能恢复分组"
        )
        click(w.nav[1])
        d = w.pair.data
        require(
            d
            and abs(d.pose.dx - 5.6) < 0.15
            and abs(d.pose.dy + 3.2) < 0.15
            and abs(d.pose.angle - 13) < 0.15,
            "换位识别不正确",
        )
        info["registration"] = [d.pose.dx, d.pose.dy, d.pose.angle]
        capture("02_高度对照")
        w.pair.set_pair(6, 7)
        click(w.pair.auto)
        q = w.pair.data
        require(q and q.gained.sum() > 100 and q.lost.any(), "未标出互补观测")
        info["x02"] = q.metrics(0.2)
        capture("03_X02")
        pair = output(w.pair.export)
        require((pair / "三维复核.html").is_file() and w.surface.isVisible(), "缺少三维复核页")
        with np.load(pair / "高差.npz", allow_pickle=False) as file:
            require(np.array_equal(file["delta_mm"], q.delta, equal_nan=True), "导出改变了差值")
        w.pair.set_pair(8, 9)
        w.pair.auto.click()
        wait(False)
        require(w.pair.data is None and not w.pair.exporter.isEnabled(), "误认圆柱角度")
        click(w.pair.shift)
        require(w.pair.data and w.pair.data.pose.angle == 0, "仅平移模式错误")
        click(w.nav[3])
        require(len(w.signal.rows) == 6 and w.signal.rank.index is not None, "曝光诊断错误")
        info["candidate_us"] = w.signal.rows[w.signal.rank.index].source.exposure
        w.signal.table.selectRow(4)
        wait()
        capture("04_光条诊断")
        output(w.signal.export)
        click(w.nav[4])
        w.log.preset.setCurrentIndex(2)
        w.log.example()
        wait()
        require("锁定" in w.log.info.text(), "故障标志未显示")
        capture("05_停机记录")
        output(w.log.export)
        click(w.nav[2])
        w.precision.demo.click()
        app.processEvents()
        require(w.job is not None, "未启动演练")
        w.cancel()
        wait(False)
        require("停止" in w.last_error and w.precision.result is None, "中止后发布了实验")
        info["cancelled"] = True
        if full:
            click(w.precision.demo)
            result = w.precision.result
            require(
                result is not None and result.images and result.base.report["synthetic"],
                "精细复算缺少模拟标识",
            )
            a = result.base.report["volume_cm3"]
            b = result.candidate_cm3
            truth = w.precision.truth
            require(abs(b - truth) < abs(a - truth) and result.shifts > 0, "独立成像样例未改善")
            info["precision"] = {
                "baseline_cm3": a,
                "p1_cm3": result.boundary.previous_cm3,
                "candidate_cm3": b,
                "truth": truth,
                "method": result.selected,
                "compute": result.optical.report["compute"],
                "changed": result.shifts,
            }
            capture("06_精度复算")
            exported = output(w.precision.export)
            require((exported / "三维复核.html").is_file(), "P1 缺少三维复核页")
            w.precision.mode.setCurrentIndex(2)
            capture("07_端点影响")
        w.last_error = ""
        click(w.nav[0])
        w.resize(1070, 710)
        capture("08_小窗口")
        require(saved == protect(), "读取改变了输入文件")
        info["unchanged"] = True
        info["ok"] = True
    except Exception as exc:
        info["error"] = str(exc)
        (folder / "失败记录.txt").write_text(traceback.format_exc(), encoding="utf8")
        w.grab().save(str(folder / "failure.png"))
    finally:
        if w.job:
            w.cancel()
            wait(False)
        w.close()
        app.processEvents()
        info["seconds"] = round(time.monotonic() - t0, 3)
        write_json(folder / "check.json", info)
    return 0 if info["ok"] else 2

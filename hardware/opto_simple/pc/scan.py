"""One manual camera open, one explicit scan. Run with --demo for no I/O."""

import argparse
from contextlib import closing
from pathlib import Path
from queue import Queue, Empty
from tempfile import TemporaryDirectory
from threading import Thread, Event
import time
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
import cv2
from capture import Camera, acquire, match_ports, open_port, new_folder, Stopped
from demo import Demo

STEPS = {"1°": 4, "0.5°": 2, "0.25°": 1}


class Window:
    def __init__(self, root, demo=False):
        self.root = root
        self.demo = demo
        self.stop = Event()
        self.quit = Event()
        self.tasks = Queue()
        self.events = Queue()
        self.preview = None
        self.closing = False
        root.title("光电三维测量 · " + ("离线演示" if demo else "转台采集"))
        root.configure(bg="#eef3f3")
        root.resizable(False, False)
        root.option_add("*Font", ("Microsoft YaHei UI", 10))
        bg = "#eef3f3"
        area = tk.Frame(root, bg=bg, padx=24, pady=18)
        area.pack()

        def label(text, **more):
            return tk.Label(area, text=text, bg=bg, fg="#173b41", anchor="w", **more)

        label(
            "转台采集     /     " + ("离线演示" if demo else "单开关版"),
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(fill="x")
        label(
            "演示使用模拟设备，退出后自动清理图像。"
            if demo
            else "用断电通数据的 USB 线连接下位机。确认防护罩、急停和转台安全后再开始。"
        ).pack(fill="x", pady=(3, 12))
        self.view = tk.Canvas(area, width=512, height=384, bg="#122c35", highlightthickness=0)
        self.view.pack()
        self.view.create_text(
            256, 192, text="相机未打开", fill="#b2cad1", font=("Microsoft YaHei UI", 16)
        )
        row = tk.Frame(area, bg=bg)
        row.pack(fill="x", pady=(15, 12))
        self.port = ttk.Combobox(row, state="readonly", width=12, postcommand=self.reload)
        self.angle = ttk.Combobox(row, state="readonly", width=8, values=list(STEPS))
        self.angle.current(0)
        for name, w in (("串口", self.port), ("步距", self.angle)):
            tk.Label(row, bg=bg, fg="#193e45", text=name).pack(side="left", padx=(0, 6))
            w.pack(side="left", padx=(0, 20))
        self.reload()
        self.bar = ttk.Progressbar(area, maximum=100)
        self.bar.pack(fill="x", pady=(0, 6))
        self.msg = label("请先打开相机并确认预览画面。", wraplength=510, height=3, justify="left")
        self.msg.pack(fill="x")
        buttons = tk.Frame(area, bg=bg)
        buttons.pack(fill="x")

        def button(text, color, handler):
            b = tk.Button(
                buttons,
                text=text,
                bg=color,
                fg="white",
                disabledforeground="#b5c9c9",
                activeforeground="white",
                activebackground="#305c68",
                bd=0,
                pady=8,
                command=handler,
            )
            b.pack(side="left", padx=3, expand=True, fill="x")
            return b

        self.open_button = button("打开相机", "#246076", self.open)
        self.start_button = button("开始扫描", "#047966", self.start)
        self.stop_button = button("停止", "#a54137", self.abort)
        self.mode("closed")
        root.protocol("WM_DELETE_WINDOW", self.shutdown)
        self.thread = Thread(target=self.worker)
        self.thread.start()
        root.after(30, self.tick)

    def reload(self):
        items = ["模拟串口"] if self.demo else match_ports()
        self.port["values"] = items
        if self.port.get() not in items:
            self.port.set(items[0] if len(items) == 1 else "")

    def mode(self, state):
        self.state = state
        self.open_button.config(state="normal" if state == "closed" else "disabled")
        self.start_button.config(state="normal" if state == "ready" else "disabled")
        self.stop_button.config(state="normal" if state == "running" else "disabled")
        for cb in (self.port, self.angle):
            cb.config(state="disabled" if state == "running" else "readonly")

    def open(self):
        self.mode("opening")
        self.msg.config(text="正在打开相机…")
        self.tasks.put(("open", None, None))

    def start(self):
        if self.state != "ready":
            return
        self.reload()
        if not self.port.get():
            self.msg.config(text="请确认开关已打开，并从列表选择下位机串口。")
            return
        self.stop.clear()
        self.bar["value"] = 0
        self.mode("running")
        self.msg.config(text="正在核对下位机并准备采集…")
        self.tasks.put(("start", self.port.get(), STEPS[self.angle.get()]))

    def abort(self):
        self.stop.set()
        self.msg.config(text="正在停止，请勿触碰转台。")

    def shutdown(self):
        self.closing = True
        self.mode("opening")
        self.quit.set()
        self.abort()

    def worker(self):
        cam = None

        def update(k, total, frame):
            self.preview = frame
            self.events.put(("progress", (k, total)))

        try:
            while not self.quit.is_set():
                try:
                    op, name, step = self.tasks.get(timeout=0.10)
                except Empty:
                    op = "preview"
                if self.quit.is_set():
                    break
                try:
                    if op == "open":
                        cam = Demo() if self.demo else Camera()
                        cam.open()
                        self.preview = cam.frame()
                        self.events.put(("ready", "预览正常。合上防护罩后，点击“开始扫描”。"))
                    elif op == "start" and cam:
                        if self.demo:
                            with TemporaryDirectory(prefix="opto_demo_") as tmp:
                                acquire(cam, cam, self.stop, step, Path(tmp) / "demo", update)
                            message = "演示完成，模拟图像已清理。"
                        else:
                            target = new_folder(
                                Path(__file__).resolve().parent.parent / "scans", step
                            )
                            with closing(open_port(name)) as dev:
                                manifest = acquire(cam, dev, self.stop, step, target, update)
                            message = f"采集完成，数据已保存到 {manifest}"
                        self.events.put(("ready", message))
                    elif op == "preview" and cam:
                        self.preview = cam.frame()
                except Stopped as exc:
                    self.events.put(("ready", str(exc)))
                except Exception as exc:
                    if cam:
                        try:
                            cam.close()
                        except Exception:
                            pass
                    cam = None
                    self.preview = None
                    self.events.put(("closed", str(exc)))
        finally:
            if cam:
                cam.close()

    def tick(self):
        if self.closing:
            if self.thread.is_alive():
                self.root.after(25, self.tick)
            else:
                self.root.destroy()
            return
        while True:
            try:
                mode, value = self.events.get_nowait()
            except Empty:
                break
            if mode == "progress":
                k, total = value
                self.bar["value"] = k * 100 / total
                self.msg.config(text=f"正在采集    {k} / {total} 个角度")
            else:
                self.mode(mode)
                if mode == "closed":
                    self.view.delete("all")
                    self.view.create_text(256, 192, text="相机已关闭", fill="#b2cad1")
                self.msg.config(text=value)
        frame = self.preview
        if frame is not None:
            self.preview = None
            rgb = cv2.cvtColor(cv2.resize(frame, (512, 384)), cv2.COLOR_BGR2RGB)
            self.photo = ImageTk.PhotoImage(Image.fromarray(rgb))
            self.view.delete("all")
            self.view.create_image(0, 0, anchor="nw", image=self.photo)
        self.root.after(35, self.tick)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    Window(root, args.demo)
    root.mainloop()

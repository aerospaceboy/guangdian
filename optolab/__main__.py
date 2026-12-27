from pathlib import Path
import argparse
import os


def main(argv=None):
    p = argparse.ArgumentParser(description="光测实验室，离线分析 E6 数据")
    p.add_argument("--folder", type=Path)
    p.add_argument("--examples", type=Path)
    p.add_argument("--self-test", type=Path, metavar="OUTPUT")
    p.add_argument("--full", action="store_true", help="增加一次完整的独立成像复算")
    p.add_argument("--cpu", action="store_true")
    args = p.parse_args(argv)
    if args.cpu:
        os.environ["OPTO3D_COMPUTE"] = "cpu"
    if args.self_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        if args.folder:
            p.error("自检不加载用户目录")
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtCore import Qt
    from .window import Window
    import cv2

    cv2.setNumThreads(1)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(["OptoLab"])
    app.setStyle("Fusion")
    window = Window(examples=args.examples, folder=args.folder)
    window.show()
    if args.self_test:
        from .smoke import exercise

        return exercise(app, window, args.self_test, args.full)
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())

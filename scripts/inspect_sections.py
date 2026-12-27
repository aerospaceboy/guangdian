"""给已有 report.json 和 height.npz 生成离线截面页，保留所有原件。"""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.station.sections import FILENAME, from_folder


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="测量结果目录")
    cli.add_argument("--output", type=Path, help="新的 .html 文件")
    args = cli.parse_args()
    target = args.output or args.folder / FILENAME
    if target.suffix.lower() != ".html" or target.exists():
        cli.error("请指定一个尚不存在的 .html 文件")
    content = from_folder(args.folder)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf8", newline="\n") as f:
        f.write(content)
    print(target.resolve())


if __name__ == "__main__":
    main()

"""Small completion records and calibration files share a same-directory replace."""

from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, mode="w", newline="", encoding="utf8", delete=False
        ) as f:
            temp = Path(f.name)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return path


def write_json(path, data):
    return write_text(path, json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")

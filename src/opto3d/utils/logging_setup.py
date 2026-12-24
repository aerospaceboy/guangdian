"""Unified console + file logging setup."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from opto3d.utils.config_loader import resolve_project_path


def setup_logging(name: str = "opto3d", log_dir: str | Path = "data/logs", level: int = logging.INFO) -> logging.Logger:
    """Configure a logger that writes to both stdout and a timestamped log file."""
    logger = logging.getLogger(name)
    logger.setLevel(level)

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    resolved_dir = resolve_project_path(log_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    log_file = resolved_dir / f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger

"""YAML configuration loading utilities."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

import yaml


def project_root() -> Path:
    """Return the repository root directory."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def resolve_project_path(path_like: str | Path) -> Path:
    """Resolve a relative path against the repository root."""
    path = Path(path_like)
    if path.is_absolute():
        return path
    return project_root() / path


def load_yaml_config(config_path: str | Path) -> dict[str, Any]:
    """Load a YAML configuration file and validate it is a mapping."""
    resolved = resolve_project_path(config_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Configuration file not found: {resolved}")
    with resolved.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a YAML mapping in {resolved}, got {type(data).__name__}")
    return data

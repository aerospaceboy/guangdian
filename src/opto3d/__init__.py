"""Opto3D dual-stripe scanning and volume measurement."""

__version__ = "0.4.0"
ALGORITHM_VERSION = "E4"


def compute_label(report):
    """Only advertise work actually completed on the device."""
    trace = report.get("compute", {})
    count = sum(trace.get(k) == "cuda" for k in ("echo", "neighbors", "surface"))
    if count == 3:
        return "CUDA + CPU"
    if count:
        return "部分 CUDA + CPU"
    return "CPU"

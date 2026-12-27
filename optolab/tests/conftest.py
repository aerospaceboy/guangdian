from pathlib import Path
import os, sys
import pytest

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import socket
    import serial
    import serial.tools.list_ports as ports
    import opto3d.camera as camera
    from opto3d.camera import hik_camera, mvs_sdk

    def denied(*args, **kwargs):
        pytest.fail("OptoLab tests must not contact external services or instruments")

    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setattr(serial.Serial, "open", denied)
    monkeypatch.setattr(ports, "comports", denied)
    for mod in (camera, hik_camera, mvs_sdk):
        for name in ("enumerate_cameras", "load_mvs_sdk", "get_sdk_version"):
            if hasattr(mod, name):
                monkeypatch.setattr(mod, name, denied)

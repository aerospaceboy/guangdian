from pathlib import Path
import sys
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from opto3d.motion.emm_v5 import EmmV5, MockTurntable, Transmission
from opto3d.calibration.axis_calib import AxisCalibration, calibrate_axis, unit
from opto3d.reconstruction.fusion import Profile, rewind, fuse


class FakePort:
    def __init__(self, states):
        self.states = iter(states)
        self.writes = []
        self.data = b""

    def reset_input_buffer(self):
        self.data = b""

    def write(self, data):
        self.writes.append(data.hex())
        if data[1] not in (0xFE, 0x9C):
            state = next(self.states, None)
            if state is not None:
                self.data = data[:2] + bytes([state, 107])
        return len(data)

    def read(self, count):
        data, self.data = self.data[:2], self.data[2:]
        return data


def test_pulses_and_feedback():
    tx = Transmission()
    assert [tx.pulses(a) for a in [0.25, 0.5, 1]] == [10, 20, 40]
    with pytest.raises(ValueError):
        tx.pulses(0.001)
    port = FakePort([2, 7, 3, 3, 2, 1, 3, 3])
    motor = EmmV5(port, poll_s=0.001)
    motor.home()
    motor.move(0.5, rpm=120, accel=80)
    assert (
        port.writes
        == ["019a03006b"]
        + ["013b6b"] * 3
        + ["01fd010078500000001400006b"]
        + ["013a6b"] * 3
    )
    mock = MockTurntable()
    mock.home()
    for _ in range(1440):
        mock.move(0.25)
    assert mock.angle_deg == 360


def test_timeout_stall_and_homing_fault():
    port = FakePort([])
    with pytest.raises(TimeoutError):
        EmmV5(port).move(0.25, timeout=0.02)
    assert port.writes[-1] == "01fe98006b"
    for home, state in [(False, 5), (True, 11)]:
        port = FakePort([2, state])
        motor = EmmV5(port, poll_s=0.001)
        with pytest.raises(IOError):
            motor.home() if home else motor.move(0.5)
        assert port.writes[-1] == "01fe98006b"
        if home:
            assert port.writes[-2] == "019c486b"


@pytest.mark.parametrize("nmarks", [1, 8])
def test_axis_fit_and_rewind(tmp_path, nmarks):
    rng = np.random.default_rng(27)
    n = unit([0.1, 0.2, 1])
    c = np.array([1.0, 2.0, 350.0])
    angles = np.arange(0, 360, 15)
    marks = rng.uniform([15, -30, 5], [45, 30, 35], (nmarks, 3))
    rot = Rotation.from_rotvec(np.deg2rad(angles)[:, None] * n).as_matrix()
    q = (
        c
        + np.einsum("nij,kj->nki", rot, marks)
        + rng.normal(0, 0.003, (len(angles), nmarks, 3))
    )
    platform = c + rng.uniform([-40, -40, 0], [40, 40, 0], (60, 3))
    cal = calibrate_axis(angles, q if nmarks > 1 else q[:, 0], platform)
    cal.save(tmp_path / "axis.yaml")
    cal = AxisCalibration.load(tmp_path / "axis.yaml")
    assert np.linalg.norm(cal.c - c) < 0.01 and np.linalg.norm(cal.n - n) < 0.0002
    assert cal.axial_rmse_mm < 0.01 and cal.radial_rmse_mm < 0.01
    assert np.allclose(rewind(q[5], angles[5], cal), marks, atol=0.02)
    with pytest.raises(ValueError):
        calibrate_axis(angles, np.repeat(q[:1], len(q), 0), platform)


def test_reflections_and_isolated_spikes():
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    p = np.array([[i / 10, j / 10, 10.0] for i in range(20) for j in range(20)])
    a = Profile(0, "a", np.vstack([p, [0.2, 0.2, 6], [20, 20, 10]]))
    b = Profile(0, "b", p)
    result = fuse([a, b], axis)
    assert len(result) == 2 * len(p) and np.allclose(result[:, 2], 10.0)

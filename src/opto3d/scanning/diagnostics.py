"""Strict readback of the Blue Pill's last job. No I/O and no retry logic."""

from dataclasses import dataclass
import re

_MODES = {
    "B": "上电后尚未执行动作",
    "P": "静态双光采集",
    "S": "整圈扫描",
    "+": "正向点动",
    "-": "反向点动",
}
_REASONS = {
    "R": "无记录",
    "O": "完成",
    "U": "USB 断连或串口关闭",
    "A": "收到中止指令",
    "V": "电压越界，检查供电和采样",
    "P": "激光供电故障",
    "L": "开光超时",
    "I": "等待命令超时",
    "F": "通信帧异常或接收超时",
    "C": "命令顺序错误",
    "K": "运动确认帧异常",
    "N": "驱动状态无应答",
    "M": "驱动未就绪或报警",
    "T": "到位超时",
}
_PATTERN = re.compile(
    r"E6 ([BPS+-])([A-Z]) (\d{5}) (\d{5}) (\d{5}) (\d{4}) (\d{3}) (\d{4}) ([01])", re.ASCII
)


@dataclass(frozen=True)
class JobRecord:
    mode: str
    reason: str
    last_mv: int
    minimum_mv: int
    pulses: int
    steps: int
    max_light_ms: int
    max_motion_ms: int
    laser_latched: int
    raw: str

    @classmethod
    def parse(cls, line):
        m = _PATTERN.fullmatch(line) if isinstance(line, str) else None
        if not m or m[2] not in _REASONS:
            raise ValueError("无法识别 E6 停机记录")
        q = cls(m[1], m[2], *map(int, m.groups()[2:]), line)
        done = q.reason == "O"
        if (
            (q.reason == "R") != (q.mode == "B")
            or q.minimum_mv > q.last_mv
            or q.pulses > 14400
            or q.steps > 1440
            or (not q.steps and q.pulses)
            or (q.mode in "BP" and (q.steps or q.max_motion_ms))
            or (q.mode == "B" and (q.last_mv or q.max_light_ms))
            or (
                q.mode in "+-"
                and (
                    q.max_light_ms
                    or q.steps > 1
                    or (q.steps and q.pulses not in (10, 20, 40, 200, 600))
                )
            )
            or (q.mode == "S" and q.steps and q.pulses not in {k * q.steps for k in (10, 20, 40)})
            or (
                done
                and (not 10800 <= q.minimum_mv <= q.last_mv <= 13000 or q.max_light_ms >= 180)
            )
            or (done and q.mode == "S" and q.pulses != 14400)
            or (done and q.mode in "+-" and q.steps != 1)
            or (done and q.mode in "PS" and q.max_light_ms < 4)
            or (done and q.steps and q.max_motion_ms < 35)
        ):
            raise ValueError("E6 停机记录中的动作、计数或时序矛盾")
        return q

    def require(self, mode, pulses, steps):
        if self.laser_latched:
            raise ValueError("激光供电故障已锁定，请断电排查")
        if (self.mode, self.reason, self.pulses, self.steps) != (mode, "O", pulses, steps):
            raise ValueError("下位机完成记录与指令不一致，请检查传动及通信，勿自动重试")
        return self

    def describe(self):
        fault = "激光故障已锁定，断电排查。 " if self.laser_latched else ""
        if self.mode == "B":
            return fault + _MODES[self.mode]
        counts = f" · 已确认 {self.steps} 步 / {self.pulses} 脉冲" if self.mode != "P" else ""
        light = f" · 最长开光指令 {self.max_light_ms} ms" if self.mode not in "+-" else ""
        motion = f" · 最长步进 {self.max_motion_ms} ms" if self.mode != "P" else ""
        return (
            f"{fault}{_MODES[self.mode]} · {_REASONS[self.reason]}{counts}"
            f" · 最低 {self.minimum_mv/1000:.3f} V{light}{motion}"
        )


def scan_record(meta, positions):
    """Controller counts are corroboration of commands, never measured angles."""
    record = JobRecord.parse(meta.get("controller_record"))
    return record.require("S", 14400, positions)

"""시뮬레이션 시각(ns)과 손 입력으로 조종 상태, 속도, 집게 명령을 결정한다."""

import math
from dataclasses import dataclass
from typing import Optional, Tuple

from sim.workcell import GRASP_Z
from teleop.pinch import PINCH_CLOSE, PINCH_OPEN, PinchFilter
from teleop.protocol import valid_motion

RATE_HZ = 50.0
JUMP = 0.15  # 한 프레임 동안 허용하는 손 이동량 (화면 너비 단위)
Velocity = Tuple[float, float, float]


@dataclass(frozen=True)
class ControlConfig:
    gain: float = 0.6             # 화면 너비당 손끝 이동 거리 (m)
    height_speed: float = 0.08   # W / S 키를 누르고 있을 때의 속도 (m/s)
    pinch_close: float = PINCH_CLOSE
    pinch_open: float = PINCH_OPEN
    kp: float = 4.0              # 남은 거리를 따라잡는 비례 이득 (1/s)
    max_speed: float = 0.25      # 평면 속력 상한 (m/s)
    max_lag: float = 0.10        # 남은 이동 거리 상한 (m)
    hand_timeout: float = 0.2    # 마지막 유효 입력 이후 정지까지의 시간 (s)

    def __post_init__(self):
        for name, value in vars(self).items():
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} 값은 유한한 양수여야 합니다.")
        if self.pinch_close >= self.pinch_open:
            raise ValueError("pinch_close는 pinch_open보다 작아야 합니다.")


@dataclass(frozen=True)
class Event:
    kind: str
    reason: str = ""
    last_input_ns: int = 0


def limit(x, y, maximum):
    length = math.hypot(x, y)
    if length <= maximum:
        return x, y
    return x * maximum / length, y * maximum / length


class HandController:
    """마지막 유효 입력 시각이 있으면 조종 중이다. 대기 중에는 속도 명령을 발행하지 않는다."""

    def __init__(self, config=ControlConfig()):
        self.config = config
        self.pinch = PinchFilter(config.pinch_close, config.pinch_open)
        self.last_input_ns = None
        self.space = False
        self.previous = None
        self.height = 0
        self.remaining = (0.0, 0.0)

    @property
    def active(self):
        return self.last_input_ns is not None

    def _stop(self, reason):
        event = Event("stop", reason, self.last_input_ns)
        self.last_input_ns = None
        self.remaining = (0.0, 0.0)
        self.height = 0
        return event

    def _expired(self, now_ns):
        if not self.active:
            return False
        elapsed = now_ns - self.last_input_ns
        return elapsed < 0 or elapsed > self.config.hand_timeout * 1e9

    def on_hand(self, hand, now_ns: int, *, gripper_ready=True) -> Optional[Event]:
        """손이 보이지 않을 때도 키 상태를 갱신해야, 누른 채 돌아온 키를 새 입력으로 세지 않는다."""
        pressed = hand.space and not self.space
        self.space = hand.space
        self.height = 0
        # 다음 타이머보다 먼저 도착한 지연 프레임이 이전 입력 시각을 덮어쓰지 못하게 한다.
        if self._expired(now_ns):
            return self._stop("hand_lost")
        # rosbag이나 다른 /hand 발행자는 UDP 검증을 거치지 않는다.
        if not hand.visible or not valid_motion(hand.x, hand.y, hand.pinch, hand.height):
            self.pinch.update(None)
            return None
        if not self.active:
            if not pressed:
                return None
            self.previous = (hand.x, hand.y)
            self.last_input_ns = now_ns
            self.pinch.reset()
            return Event("resume")

        dx, dy = hand.x - self.previous[0], hand.y - self.previous[1]
        distance = math.hypot(dx, dy)
        # 0.66 - 0.51 처럼 경계값의 뺄셈에서 생기는 반올림 오차를 허용한다.
        if distance > JUMP and not math.isclose(distance, JUMP, rel_tol=1e-14):
            return self._stop("hand_jumped")
        self.previous = (hand.x, hand.y)
        self.last_input_ns = now_ns
        self.height = hand.height
        # 화면 위쪽(-y)은 로봇 앞쪽(+x), 화면 오른쪽(+x)은 로봇 오른쪽(-y)이다.
        x, y = self.remaining
        cfg = self.config
        self.remaining = limit(x - cfg.gain * dy, y - cfg.gain * dx, cfg.max_lag)
        command = self.pinch.update(hand.pinch, ready=gripper_ready)
        return Event(command) if command else None

    def tick(self, now_ns: int, z: Optional[float] = None) -> Tuple[Optional[Velocity], Optional[Event]]:
        if self._expired(now_ns):
            return None, self._stop("hand_lost")
        if not self.active:
            return None, None
        cfg = self.config
        x, y = self.remaining
        vx, vy = limit(cfg.kp * x, cfg.kp * y, cfg.max_speed)
        self.remaining = (x - vx / RATE_HZ, y - vy / RATE_HZ)
        vz = cfg.height_speed * self.height
        if vz < 0:
            # 집는 높이까지만 하강한다. TF를 읽지 못하면 하강을 보류한다.
            vz = 0.0 if z is None else max(vz, min(0.0, cfg.kp * (GRASP_Z - z)))
        return (vx, vy, vz), None

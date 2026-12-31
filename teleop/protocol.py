"""추적기의 UDP 데이터그램을 검증한다. 시퀀스 판정에는 수신 측의 단조 시계를 쓴다."""

import json
import math
from dataclasses import dataclass
from typing import Optional

MAX_PACKET_BYTES = 1024
RESTART_GAP = 0.5  # 마지막 정상 패킷 뒤 이만큼 조용하면 추적기 재시작을 허용한다 (s).


@dataclass(frozen=True)
class HandFrame:
    visible: bool
    space: bool
    x: float = 0.0
    y: float = 0.0
    pinch: float = 0.0
    height: int = 0


def valid_motion(x, y, pinch, height):
    if type(height) is not int or height not in (-1, 0, 1):
        return False
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (x, y, pinch)):
        return False
    # 두 축 모두 화면 너비 단위다. 세로 영상에서는 y가 1을 넘을 수 있다.
    return 0 <= x <= 1 and y >= 0 and pinch >= 0


def decode(data):
    if len(data) > MAX_PACKET_BYTES:
        raise ValueError("패킷 길이 초과")
    packet = json.loads(data.decode("utf-8"))
    if not isinstance(packet, dict):
        raise ValueError("객체가 아님")
    seq, visible, space = packet["seq"], packet["hand"], packet["space"]
    # JSON의 true도 Python에서는 int의 하위 타입이다.
    if type(seq) is not int or seq < 0 or type(visible) is not bool or type(space) is not bool:
        raise ValueError("순번 또는 상태 형식 오류")
    if not visible:
        return seq, HandFrame(False, space)

    x, y, pinch, height = packet["x"], packet["y"], packet["pinch"], packet["height"]
    if not valid_motion(x, y, pinch, height):
        raise ValueError("좌표, 벌림 또는 높이 키 오류")
    return seq, HandFrame(True, space, float(x), float(y), float(pinch), height)


class PacketStream:
    def __init__(self):
        self.last_seq = -1
        self.last_time = 0.0

    def accept(self, data: bytes, now: float) -> Optional[HandFrame]:
        try:
            seq, frame = decode(data)
        except (ValueError, KeyError, OverflowError, RecursionError):
            return None
        if seq <= self.last_seq and now - self.last_time < RESTART_GAP:
            return None
        self.last_seq, self.last_time = seq, now
        return frame

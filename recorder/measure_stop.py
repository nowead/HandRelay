#!/usr/bin/env python3
"""기록에서 팔이 멈춘 순간마다 세 시각을 잰다. CSV 만 읽으므로 ROS 없이 실행할 수 있다.

  python3 recorder/measure_stop.py records/run1 records/run1_replay

  마지막 입력  손 제어가 마지막으로 따라간 손 입력을 받은 시각 (events.csv)
  정지 요청    손 제어가 명령을 끊은 시각 (events.csv)
  실제 정지    모든 관절의 속도가 STOP_SPEED 아래로 내려가 STILL_TIME 동안 그대로인 첫 시각 (states.csv)
  대기 중 이동  멈춘 뒤 다음 재개까지 집게가 벗어난 가장 먼 거리. 대기 중에 "처음 자세로" 를 누르면 그 이동도 들어간다
재개부터 기록했으면 첫 재개가 0초다. 조종 중 기록을 시작했으면 CSV 의 t 를 그대로 쓴다.
"""
import csv
import io
import math
import sys
from bisect import bisect_left
from pathlib import Path

ARM_VELOCITIES = tuple(f"panda_joint{i}_vel" for i in range(1, 8))
STOP_SPEED = 0.01  # 관절 속도가 이보다 작으면 멈춘 것으로 본다 (rad/s)
STILL_TIME = 0.5  # 이만큼 이어져야 멈춘 것이다. 방향을 바꾸느라 잠깐 느려진 순간을 거른다 (초)
MAX_SAMPLE_GAP = 0.05  # 100 Hz 에서 5주기보다 긴 관측 공백은 정지 시간에 넣지 않는다
EPSILON = 1e-9  # CSV 의 마이크로초 단위보다 작은 부동소수점 오차만 허용한다


def load(path):
    # pathlib.Path 와 zipfile.Path 모두 지원한다.
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def arm_is_still(state):
    try:
        return all(abs(float(state[j])) < STOP_SPEED for j in ARM_VELOCITIES)
    except (KeyError, TypeError, ValueError):
        # 누락되거나 읽지 못한 속도 값으로는 정지를 증명할 수 없다.
        return False


def first_still(times, still, begin, end):
    """[begin, end) 안에서 연속 관측으로 확인한 첫 정지 구간의 시작 인덱스."""
    start = None
    for k in range(begin, end):
        if not still[k]:
            start = None
            continue
        if start is None or times[k] - times[k - 1] > MAX_SAMPLE_GAP + EPSILON:
            start = k
        if times[k] - times[start] >= STILL_TIME - EPSILON:
            return start
    return None


def detect_stops(events, states):
    """정지마다 마지막 입력, 요청, 정지 시각과 대기 중 이동을 구한다. 시각은 CSV 의 t 다."""
    events = [e for e in events if e["type"] in ("resume", "stop")]
    times = [float(s["t"]) for s in states]
    # 시계가 되감기거나 시각이 손상된 기록에서는 시간 구간을 확정할 수 없다.
    if any(not math.isfinite(t) or (i and t <= times[i - 1]) for i, t in enumerate(times)):
        times = []
    still = [arm_is_still(state) for state in states] if times else []

    def position(k):
        return tuple(float(states[k][axis]) for axis in "xyz")

    stops = []
    for i, event in enumerate(events):
        if event["type"] != "stop":
            continue
        requested = float(event["t"])
        until = float(events[i + 1]["t"]) if i + 1 < len(events) else math.inf
        last_input = float(event["last_input_t"])
        stop = {
            "reason": event["reason"],
            "last_input": last_input,
            "requested": requested,
            "stopped": None,
            "position": None,
            "drift": None,
        }
        stops.append(stop)
        if not math.isfinite(last_input) or not last_input <= requested < until:
            continue
        begin, end = bisect_left(times, requested), bisect_left(times, until)
        first = first_still(times, still, begin, end)
        if first is not None:
            stop["stopped"] = times[first]
            stop["position"] = position(first)
            stop["drift"] = max(math.dist(stop["position"], position(k)) for k in range(first, end))
    return stops


def find_stops(folder):
    return detect_stops(load(folder / "events.csv"), load(folder / "states.csv"))


def measure(folder):
    """표시용 정지 목록과 첫 재개 기준인지 여부. 이미 조종 중이던 기록도 정지 시간은 잴 수 있다."""
    folder = Path(folder)
    if not (folder / "events.csv").exists():
        return [], False
    events = load(folder / "events.csv")
    if not events:
        return [], False
    stops = detect_stops(events, load(folder / "states.csv"))
    if events[0]["type"] != "resume":
        return stops, False
    start = float(events[0]["t"])
    for stop in stops:
        for key in ("last_input", "requested", "stopped"):
            if stop[key] is not None:
                stop[key] -= start
    return stops, True


def main():
    if len(sys.argv) < 2:
        sys.exit("사용법: measure_stop.py <기록 폴더> [<기록 폴더> ...]")
    for folder in sys.argv[1:]:
        print(folder)
        stops, from_resume = measure(folder)
        if not stops:
            print("  정지 이벤트 없음")
            continue
        print("  첫 재개 기준" if from_resume else "  기록 기준 (첫 재개 누락, 재시험 불가)")
        for n, s in enumerate(stops, 1):
            line = f"  {n}. {s['reason']:<12} 마지막 입력 {s['last_input']:6.2f}  정지 요청 {s['requested']:6.2f}"
            if s["stopped"] is None:
                print(line + "  실제 정지 확인 못 함")
                continue
            x, y, z = s["position"]
            print(
                line + f"  실제 정지 {s['stopped']:6.2f}  (합 {s['stopped'] - s['last_input']:.2f}초)"
                f"  집게 ({x:.3f}, {y:+.3f}, {z:.3f})  대기 중 이동 {s['drift'] * 1000:.1f} mm"
            )


if __name__ == "__main__":
    main()

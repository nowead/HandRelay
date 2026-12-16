#!/usr/bin/env python3
"""기록에서 팔이 멈춘 순간마다 세 시각을 잰다. CSV 만 읽으므로 ROS 없이 실행할 수 있다.

  python3 recorder/measure_stop.py records/run1 records/run1_replay

  마지막 입력  손 제어가 마지막으로 따라간 손 입력을 받은 시각 (events.csv)
  정지 요청    손 제어가 명령을 끊은 시각 (events.csv)
  실제 정지    모든 관절의 속도가 STOP_SPEED 아래로 내려가 STILL_TIME 동안 그대로인 첫 시각 (states.csv)
  대기 중 이동  멈춘 뒤 다음 재개까지 집게가 벗어난 가장 먼 거리. 대기 중에 "처음 자세로" 를 누르면 그 이동도 들어간다
시각은 모두 첫 재개부터 흐른 시간(초)이다. 그래서 원래 기록과 다시 튼 기록을 바로 비교할 수 있다.
"""
import csv
import math
import sys
from pathlib import Path

STOP_SPEED = 0.01  # 관절 속도가 이보다 작으면 멈춘 것으로 본다 (rad/s)
STILL_TIME = 0.5  # 이만큼 이어져야 멈춘 것이다. 방향을 바꾸느라 잠깐 느려진 순간을 거른다 (초)


def load(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def control_events(folder):
    return [e for e in load(folder / "events.csv") if e["type"] in ("resume", "stop")]


def find_stops(folder):
    """정지마다 {reason, last_input, requested, stopped, position, drift}. 시각은 CSV 의 t 와 같다."""
    events = control_events(folder)
    states = load(folder / "states.csv")
    joints = [name for name in states[0] if name.startswith("panda_joint") and name.endswith("_vel")]
    times = [float(s["t"]) for s in states]
    speeds = [max(abs(float(s[name])) for name in joints) for s in states]
    positions = [tuple(float(s[axis]) for axis in "xyz") for s in states]

    stops = []
    for i, event in enumerate(events):
        if event["type"] != "stop":
            continue
        requested = float(event["t"])
        until = float(events[i + 1]["t"]) if i + 1 < len(events) else math.inf
        waiting = [k for k, t in enumerate(times) if requested <= t < until]
        moving = [k for k in waiting if speeds[k] >= STOP_SPEED]
        first = next((k for k in waiting if not any(0 <= times[m] - times[k] < STILL_TIME for m in moving)), None)
        still = [k for k in waiting if first is not None and k >= first]
        stop = {
            "reason": event["reason"],
            "last_input": float(event["last_input_t"]),
            "requested": requested,
            "stopped": None,  # 멈추기 전에 기록이 끝났거나 재개됐다
            "position": None,
            "drift": None,
        }
        if still:
            stop["stopped"] = times[still[0]]
            stop["position"] = positions[still[0]]
            stop["drift"] = max(math.dist(positions[still[0]], positions[k]) for k in still)  # 대기 중에 움직인 거리 (m)
        stops.append(stop)
    return stops


def measure(folder):
    """find_stops 의 시각을 첫 재개부터 흐른 시간으로 바꾼 것. 재개로 시작하지 않는 기록이면 None."""
    folder = Path(folder)
    if not (folder / "events.csv").exists():
        return None
    events = control_events(folder)
    if not events or events[0]["type"] != "resume":
        return None
    start = float(events[0]["t"])
    stops = find_stops(folder)
    for stop in stops:
        for key in ("last_input", "requested", "stopped"):
            if stop[key] is not None:
                stop[key] -= start
    return stops


def main():
    if len(sys.argv) < 2:
        sys.exit("사용법: measure_stop.py <기록 폴더> [<기록 폴더> ...]")
    for folder in sys.argv[1:]:
        print(folder)
        stops = measure(folder)
        if stops is None:
            print("  잴 수 없음: 재개(Space)부터 들어 있는 기록이 아니다")
            continue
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

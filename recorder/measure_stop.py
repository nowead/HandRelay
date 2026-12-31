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


def finite_time(value):
    try:
        t = float(value)
    except (TypeError, ValueError):
        return None
    return t if math.isfinite(t) else None


def state_times(states):
    """이분 탐색 전에 전체 시간축을 검사한다. 행 번호는 헤더 다음부터 1로 센다."""
    times = []
    for row, state in enumerate(states, 1):
        t = finite_time(state.get("t"))
        if t is None:
            code, issue = "invalid_timestamp", "시각 오류"
        elif times and t == times[-1]:
            code, issue = "duplicate_timestamp", "시각 중복"
        elif times and t < times[-1]:
            code, issue = "reversed_timestamp", "시각 역행"
        else:
            times.append(t)
            continue
        return [], {"code": code, "row": row, "message": f"관절 기록 {row}행 {issue}"}
    return times, None


def arm_is_still(state):
    """True는 정지, False는 움직임, None은 관측 불가다."""
    try:
        speeds = [abs(float(state[j])) for j in ARM_VELOCITIES]
    except (KeyError, TypeError, ValueError):
        return None
    if not all(map(math.isfinite, speeds)):
        return None
    return max(speeds) < STOP_SPEED


def observe_stop(states, times, begin, end, boundary):
    """[begin, end)에서 첫 정지 구간을 찾는다. 미확인일 때만 관측 근거를 반환한다."""
    start = gap_row = invalid_row = None
    moving = 0
    longest = max_gap = 0.0
    for k in range(begin, end):
        if k > begin:
            gap = times[k] - times[k - 1]
            if gap > MAX_SAMPLE_GAP + EPSILON:
                start = None
                if gap > max_gap:
                    gap_row = k + 1
            max_gap = max(max_gap, gap)

        still = arm_is_still(states[k])
        if not still:
            start = None
            if still is None:
                invalid_row = invalid_row or k + 1
            else:
                moving += 1
            continue
        if start is None:
            start = k
        duration = times[k] - times[start]
        if duration >= STILL_TIME - EPSILON:
            return start, None
        longest = max(longest, duration)

    # 여러 이상이 겹칠 수 있다. 요약 문구와 별도로 같은 구간의 관측값을 모두 보존한다.
    gap_ms = round(max_gap * 1000, 3) if end - begin >= 2 else None
    still_ms = round(longest * 1000, 3)
    if begin == end:
        code, text = "no_samples", "정지 요청 이후 관절 샘플 없음"
    elif invalid_row is not None:
        code, text = "invalid_velocity", f"관절 기록 {invalid_row}행 속도 오류"
    elif gap_row is not None:
        code, text = "sample_gap", f"관절 기록 {gap_row}행 직전 {gap_ms:g}ms 공백"
    elif moving == end - begin:
        code, text = "moving", "모든 샘플에서 관절 속도 기준 미충족"
    else:
        limit = {"resume": "재개", "stop": "다음 정지 요청", "recording_end": "관절 기록 종료"}
        code, text = "short_observation", f"{limit[boundary]} 전 관측 시간 부족"
    if begin != end:
        text += f" · 최장 연속 정지 관측 {still_ms:g}ms"
    return None, {
        "code": code, "message": text, "boundary": boundary,
        "samples": end - begin, "moving_samples": moving,
        "longest_still_ms": still_ms, "max_gap_ms": gap_ms,
        "gap_row": gap_row, "invalid_velocity_row": invalid_row,
    }


def detect_stops(events, states):
    """정지마다 마지막 입력, 요청, 정지 시각과 대기 중 이동을 구한다. 시각은 CSV 의 t 다."""
    events = [e for e in events if e["type"] in ("resume", "stop")]
    times, clock_issue = state_times(states)

    def position(k):
        return tuple(float(states[k][axis]) for axis in "xyz")

    stops = []
    for i, event in enumerate(events):
        if event["type"] != "stop":
            continue
        requested = finite_time(event.get("t"))
        following = events[i + 1] if i + 1 < len(events) else None
        until = finite_time(following.get("t")) if following else math.inf
        last_input = finite_time(event.get("last_input_t"))
        stop = {
            "reason": event["reason"],
            "last_input": last_input,
            "requested": requested,
            "stopped": None,
            "position": None,
            "drift": None,
            "diagnostic": None,
        }
        stops.append(stop)
        if None in (last_input, requested, until) or not last_input <= requested < until:
            stop["diagnostic"] = {"code": "invalid_event_time", "message": "마지막 입력·정지 요청·다음 이벤트 시각 오류"}
            continue
        if clock_issue:
            stop["diagnostic"] = clock_issue
            continue
        begin, end = bisect_left(times, requested), bisect_left(times, until)
        boundary = following["type"] if following and end < len(times) else "recording_end"
        first, stop["diagnostic"] = observe_stop(states, times, begin, end, boundary)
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
    start = finite_time(events[0].get("t"))
    if events[0]["type"] != "resume" or start is None:
        return stops, False
    for stop in stops:
        for key in ("last_input", "requested", "stopped"):
            if stop[key] is not None:
                stop[key] -= start
    return stops, True


def display_time(t):
    return f"{t:6.2f}" if t is not None else "  오류"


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
            line = f"  {n}. {s['reason']:<12} 마지막 입력 {display_time(s['last_input'])}  정지 요청 {display_time(s['requested'])}"
            if s["stopped"] is None:
                print(line + "  실제 정지 확인 못 함 · " + s["diagnostic"]["message"])
                continue
            x, y, z = s["position"]
            print(
                line + f"  실제 정지 {s['stopped']:6.2f}  (합 {s['stopped'] - s['last_input']:.2f}초)"
                f"  집게 ({x:.3f}, {y:+.3f}, {z:.3f})  대기 중 이동 {s['drift'] * 1000:.1f} mm"
            )


if __name__ == "__main__":
    main()

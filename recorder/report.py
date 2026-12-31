#!/usr/bin/env python3
"""운반, 손 가려짐, 전체 정지 통계를 CSV 에서 다시 계산한다. Python 표준 라이브러리만 쓴다.

  python3 recorder/report.py                       # 로컬 records/
  python3 recorder/report.py examples/trials.zip    # 공개 예제
"""
import argparse
import math
import sys
import zipfile
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from recorder.measure_stop import EPSILON, MAX_SAMPLE_GAP, detect_stops, load  # noqa: E402
from sim.workcell import BLOCK, GOAL, in_goal  # noqa: E402

LIFTED = 0.01  # 블록이 바닥에서 이만큼 뜨면 든 것으로 본다 (m)
LANDED = 0.003  # 든 블록이 바닥에서 이만큼까지 내려오면 내려놓았거나 떨어뜨린 것이다 (m)
EMPTY = 0.01  # 닫은 집게의 손가락 사이가 이보다 좁으면 빈 집게다 (m)
AFTER_RESUME = 0.3  # 재개한 뒤 이 시간 동안 집게가 움직인 거리를 본다 (초)


def xyz(row):
    return tuple(float(row[axis]) for axis in "xyz")


def row_at(rows, t):
    """t 까지 온 마지막 줄."""
    return next((row for row in reversed(rows) if float(row["t"]) <= t), None)


def count_lifts(heights):
    """블록이 바닥을 떠난 횟수. 2 이상이면 옮기다 떨어뜨리고 다시 집은 것이다."""
    lifts, up = 0, False
    for z in heights:
        if not up and z > BLOCK[2] + LIFTED:
            lifts, up = lifts + 1, True
        elif up and z < BLOCK[2] + LANDED:
            up = False
    return lifts


def judge_carry(block_rows, states, events):
    """(성공했는가, 든 횟수, 설명)"""
    blocks = [(float(row["t"]), xyz(row)) for row in block_rows]
    if not blocks or not states:
        return False, 0, "블록 또는 관절 기록 없음"
    lifts = count_lifts(p[2] for _, p in blocks)
    if lifts == 0:
        return False, lifts, "블록을 들지 못함"
    hand = states[-1]
    width = float(hand["panda_finger_joint1"]) + float(hand["panda_finger_joint2"])
    grips = [e["type"] for e in events if e["type"] in ("close", "open")]
    if grips[-1:] == ["close"] and width > EMPTY:
        return False, lifts, "기록이 끝날 때까지 놓지 않음"

    end, last = blocks[-1]
    if end - blocks[0][0] < 1.0 - EPSILON:
        return False, lifts, "블록 관측 시간 부족"
    previous = end
    for t, p in reversed(blocks):
        if previous - t > MAX_SAMPLE_GAP + EPSILON:
            return False, lifts, "마지막 1초의 블록 기록 누락"
        if t < end - 1.0 - EPSILON:
            break
        if not math.dist(p, last) <= 0.001:
            return False, lifts, "기록이 끝날 때 블록이 아직 움직임"
        if t <= end - 1.0 + EPSILON:
            break
        previous = t
    off = f"블록 중심이 목표에서 {math.dist(last[:2], GOAL) * 100:.1f} cm"
    return in_goal(last), lifts, off if in_goal(last) else f"목표 구역 밖. {off}"


def occlusions(stops, states, hands, events):
    """정지마다 정지 시간, 대기 중 이동, 재개 전후의 손과 집게 변화를 표시한다."""
    hands = [h for h in hands if h["visible"] == "1"]
    resumes = [float(e["t"]) for e in events if e["type"] == "resume"]
    for stop in stops:
        if stop["stopped"] is None:
            yield f"{stop['reason']}  실제 정지 확인 못 함 · {stop['diagnostic']['message']}"
            continue
        asked, done = stop["requested"] - stop["last_input"], stop["stopped"] - stop["requested"]
        line = f"{stop['reason']}  {asked:.2f} + {done:.2f} = {asked + done:.2f}초   대기 중 {stop['drift'] * 1000:.1f} mm"
        resume = next((t for t in resumes if t > stop["requested"]), None)
        if resume is None:
            yield line + "   재개하지 않음"
            continue
        lost, found = row_at(hands, stop["last_input"]), row_at(hands, resume)
        if lost is None or found is None or resume + AFTER_RESUME > float(states[-1]["t"]) + EPSILON:
            yield line + "   재개 전후 관측 부족"
            continue
        hand = math.hypot(float(found["x"]) - float(lost["x"]), float(found["y"]) - float(lost["y"]))
        jump = math.dist(xyz(row_at(states, resume)), xyz(row_at(states, resume + AFTER_RESUME)))
        yield line + f"   손이 {hand * 100:.0f}% 옮겨져 재개, {AFTER_RESUME}초 뒤까지 집게 {jump * 1000:.1f} mm"


def stop_summary(stops):
    durations = [s["stopped"] - s["last_input"] for s in stops if s["stopped"] is not None]
    summary = f"정지 요청 {len(stops)}건 · 정지 확인 {len(durations)}건 · 미확인 {len(stops) - len(durations)}건"
    if durations:
        summary += f"\n  마지막 입력 → 실제 정지   중앙값 {median(durations):.3f}초   범위 {min(durations):.3f} ~ {max(durations):.3f}초"
    return summary


def report(root):
    folders = sorted(
        (
            f for f in root.iterdir()
            if f.is_dir() and f.name.startswith(("carry", "occlusion")) and "_replay" not in f.name
        ),
        key=lambda f: f.name,
    )
    if not folders:
        raise ValueError("carry 또는 occlusion 기록이 없습니다.")
    carries, hidden, all_stops = [], [], []
    for folder in folders:
        events = load(folder / "events.csv")
        states = load(folder / "states.csv")
        stops = detect_stops(events, states)
        all_stops.extend(stops)
        if folder.name.startswith("carry"):
            result = judge_carry(load(folder / "block.csv"), states, events)
            issues = [(n, s["diagnostic"]["message"]) for n, s in enumerate(stops, 1) if s["diagnostic"]]
            carries.append((folder.name, *result, issues))
        else:
            lines = occlusions(stops, states, load(folder / "hand.csv"), events)
            hidden.append((folder.name, list(lines)))

    print(f"블록 운반 {len(carries)}회")
    for name, ok, lifts, detail, issues in carries:
        again = f"   {lifts}번 들어 올림" if lifts > 1 else ""
        print(f"  {name:<12} {'성공' if ok else '실패'}  {detail}{again}")
        for index, message in issues:
            print(f"    정지 {index} 미확인 · {message}")
    successes = sum(ok for _, ok, *_ in carries)
    once = sum(ok and n == 1 for _, ok, n, *_ in carries)
    print(f"  성공 {successes} / {len(carries)}, 한 번에 옮긴 것 {once}")

    print(f"\n손 가려짐 {len(hidden)}회   (마지막 입력 → 정지 요청) + (→ 실제 정지)")
    for name, lines in hidden:
        for line in lines or ["정지 요청 없음"]:
            print(f"  {name:<12} {line}")

    print(f"\n전체 기록 {len(folders)}개 · {stop_summary(all_stops)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, nargs="?", default=ROOT / "records", help="기록 디렉토리 또는 ZIP")
    args = parser.parse_args()
    try:
        if args.source.is_dir():
            report(args.source)
        elif args.source.is_file():
            with zipfile.ZipFile(args.source) as archive:
                report(zipfile.Path(archive))
        else:
            parser.error("기록이 없습니다. 예제 실행은 python3 recorder/report.py examples/trials.zip")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.error(f"기록을 읽지 못했습니다. {error}")


if __name__ == "__main__":
    main()

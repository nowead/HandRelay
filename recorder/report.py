#!/usr/bin/env python3
"""반복 시험의 기록을 모아 완료 기준의 숫자를 뽑는다. ROS 가 있는 컨테이너에서 실행한다.

  ./scripts/shell.sh python3 recorder/report.py

records/carry*      손으로 블록을 옮긴 기록. 성공 기준은 sim/pick_place.py 와 같다:
                    놓은 뒤, 블록 중심이 목표 구역 안의 바닥에 있고 마지막 1초 동안 움직이지 않는다.
records/occlusion*  손을 가린 기록. 정지마다 세 시각의 간격, 재개할 때까지 집게가 움직인 거리,
                    사라진 곳과 재개한 곳 사이에서 손이 옮겨진 거리(화면 너비의 %), 재개 직후 집게가 움직인 거리.
재시험한 기록(*_replay*)은 넣지 않는다.
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "sim"), str(ROOT / "recorder")]
from measure_stop import find_stops, load  # noqa: E402
from pick_place import BLOCK, GOAL, in_goal  # noqa: E402

LIFTED = 0.01  # 블록이 바닥에서 이만큼 뜨면 든 것으로 본다 (m)
LANDED = 0.003  # 든 블록이 바닥에서 이만큼까지 내려오면 내려놓았거나 떨어뜨린 것이다 (m)
EMPTY = 0.01  # 닫은 집게의 손가락 사이가 이보다 좁으면 빈 집게다 (m)
AFTER_RESUME = 0.3  # 재개한 뒤 이 시간 동안 집게가 움직인 거리를 본다 (초)


def xyz(row):
    return tuple(float(row[axis]) for axis in "xyz")


def row_at(rows, t):
    """t 까지 온 마지막 줄."""
    return next((row for row in reversed(rows) if float(row["t"]) <= t), rows[0])


def count_lifts(heights):
    """블록이 바닥을 떠난 횟수. 2 이상이면 옮기다 떨어뜨리고 다시 집은 것이다."""
    lifts, up = 0, False
    for z in heights:
        if not up and z > BLOCK[2] + LIFTED:
            lifts, up = lifts + 1, True
        elif up and z < BLOCK[2] + LANDED:
            up = False
    return lifts


def judge_carry(folder):
    """(성공했는가, 든 횟수, 설명)"""
    blocks = [(float(row["t"]), xyz(row)) for row in load(folder / "block.csv")]
    lifts = count_lifts(p[2] for _, p in blocks)
    if lifts == 0:
        return False, lifts, "블록을 들지 못함"
    hand = load(folder / "states.csv")[-1]
    width = float(hand["panda_finger_joint1"]) + float(hand["panda_finger_joint2"])
    grips = [e["type"] for e in load(folder / "events.csv") if e["type"] in ("close", "open")]
    if grips[-1:] == ["close"] and width > EMPTY:
        return False, lifts, "기록이 끝날 때까지 놓지 않음"
    end, last = blocks[-1]
    if any(math.dist(p, last) > 0.001 for t, p in blocks if t >= end - 1.0):
        return False, lifts, "기록이 끝날 때 블록이 아직 움직임"
    off = f"블록 중심이 목표에서 {math.dist(last[:2], GOAL) * 100:.1f} cm"
    return in_goal(last), lifts, off if in_goal(last) else f"목표 구역 밖. {off}"


def occlusions(folder):
    """정지마다 요약 한 줄."""
    states, hands = load(folder / "states.csv"), [h for h in load(folder / "hand.csv") if h["visible"] == "1"]
    resumes = [float(e["t"]) for e in load(folder / "events.csv") if e["type"] == "resume"]
    for stop in find_stops(folder):
        if stop["stopped"] is None:
            yield f"{stop['reason']}  실제 정지 확인 못 함"
            continue
        asked, done = stop["requested"] - stop["last_input"], stop["stopped"] - stop["requested"]
        line = f"{stop['reason']}  {asked:.2f} + {done:.2f} = {asked + done:.2f}초   대기 중 {stop['drift'] * 1000:.1f} mm"
        resume = next((t for t in resumes if t > stop["requested"]), None)
        if resume is None:
            yield line + "   재개하지 않음"
            continue
        lost, found = row_at(hands, stop["last_input"]), row_at(hands, resume)
        hand = math.hypot(float(found["x"]) - float(lost["x"]), float(found["y"]) - float(lost["y"]))
        jump = math.dist(xyz(row_at(states, resume)), xyz(row_at(states, resume + AFTER_RESUME)))
        yield line + f"   손이 {hand * 100:.0f}% 옮겨져 재개, {AFTER_RESUME}초 뒤까지 집게 {jump * 1000:.1f} mm"


def main():
    folders = [f for f in sorted((ROOT / "records").iterdir()) if "_replay" not in f.name]
    carries = [f for f in folders if f.name.startswith("carry")]
    print(f"블록 운반 {len(carries)}회")
    results = [judge_carry(f) for f in carries]
    for folder, (ok, lifts, detail) in zip(carries, results):
        again = f"   도중에 떨어뜨려 {lifts}번 들어 올림" if lifts > 1 else ""
        print(f"  {folder.name:<12} {'성공' if ok else '실패'}  {detail}{again}")
    print(f"  성공 {sum(ok for ok, _, _ in results)} / {len(results)}, 한 번에 옮긴 것 {sum(ok and n == 1 for ok, n, _ in results)}")

    hidden = [f for f in folders if f.name.startswith("occlusion")]
    print(f"\n손 가려짐 {len(hidden)}회   (마지막 입력 → 정지 요청) + (→ 실제 정지)")
    for folder in hidden:
        for line in occlusions(folder):
            print(f"  {folder.name:<12} {line}")


if __name__ == "__main__":
    main()

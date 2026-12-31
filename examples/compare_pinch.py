"""같은 carry2 입력으로 집게 열림 명령 횟수와 판단 지연을 비교한다. 물리 시뮬레이션은 실행하지 않는다."""

import sys
import zipfile
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recorder.measure_stop import load  # noqa: E402
from teleop.pinch import OPEN_FRAMES, PinchFilter  # noqa: E402


def carry2():
    with zipfile.ZipFile(Path(__file__).with_name("trials.zip")) as archive:
        trial = zipfile.Path(archive) / "carry2"
        hands = load(trial / "hand.csv")
        events = load(trial / "events.csv")
    # 이 기록의 한 번뿐인 조종 구간을 쓴다. 재개한 프레임은 기준점을 잡는 순간이다.
    start, end = [float(e["t"]) for e in events if e["type"] in ("resume", "stop")]
    active = [h for h in hands if start < float(h["t"]) < end]
    recorded = [float(e["t"]) for e in events if e["type"] == "open"]
    return active, recorded


def openings(hands, frames=OPEN_FRAMES):
    """(명령 시각, 첫 벌림 프레임부터 추가로 기다린 ms) 목록."""
    pinch = PinchFilter(open_frames=frames)
    result = []
    for i, hand in enumerate(hands):
        value = float(hand["pinch"]) if hand["visible"] == "1" else None
        if pinch.update(value) == "open":
            start = float(hands[i - frames + 1]["t"])
            t = float(hand["t"])
            result.append((t, round((t - start) * 1000)))
    return result


def main():
    hands, recorded = carry2()
    print(f"carry2 원본의 집게 열림 명령 {len(recorded)}회")
    for frames in range(1, 6):
        results = openings(hands, frames)
        delays = ", ".join(str(delay) for _, delay in results)
        current = "  ← 현재 설정" if frames == OPEN_FRAMES else ""
        print(f"연속 {frames}프레임  {len(results)}회  추가 대기(ms) [{delays}]{current}")


if __name__ == "__main__":
    main()

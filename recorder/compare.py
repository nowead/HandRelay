"""두 실행이 같은 손 입력을 받았는지, 어떤 제어 이벤트에서 달라졌는지 비교한다."""

import argparse
import csv
import json
import math
import sys
from itertools import zip_longest
from pathlib import Path
from statistics import median

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recorder.measure_stop import detect_stops, load  # noqa: E402

HAND_FIELDS = ("visible", "x", "y", "pinch", "height", "space")


def number(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("기록에 유한하지 않은 값이 있습니다.")
    return value


def first_difference(left, right):
    """앞부분만 같고 한쪽이 먼저 끝나는 경우도 포함한다. 첫 데이터 행은 1번이다."""
    for i, (a, b) in enumerate(zip_longest(left, right), 1):
        if a != b:
            return i
    return None


class Trial:
    def __init__(self, folder):
        folder = Path(folder)
        hands = load(folder / "hand.csv")
        self.events = load(folder / "events.csv")
        self.frames = [tuple(number(row[field]) for field in HAND_FIELDS) for row in hands]
        self.last_hand = number(hands[-1]["t"]) if hands else None
        # 재시험은 새 시뮬레이션 시각으로 기록된다. 값과 순서를 비교하고 시각은 추적용으로 남긴다.
        self.signatures = [(row["type"], row["reason"]) for row in self.events]
        stops = detect_stops(self.events, load(folder / "states.csv"))
        self.durations = [
            (stop["stopped"] - stop["last_input"]) * 1000 if stop["stopped"] is not None else None
            for stop in stops
        ]
        self.metrics = {
            "name": folder.name,
            "frames": len(self.frames),
            "events": len(self.events),
            "opens": sum(kind == "open" for kind, _ in self.signatures),
            "stops": len(stops),
            "confirmed": sum(value is not None for value in self.durations),
            "unconfirmed": [
                {"index": index, **stop["diagnostic"]}
                for index, stop in enumerate(stops, 1) if stop["diagnostic"] is not None
            ],
        }

    def event_at(self, index):
        if index > len(self.events):
            return None
        row = self.events[index - 1]
        return {"type": row["type"], "reason": row["reason"], "t": number(row["t"])}


def compare(source, replay):
    before, after = Trial(source), Trial(replay)
    if not before.frames or not before.events:
        raise ValueError("원본에 손 입력과 제어 이벤트가 필요합니다.")
    frame = first_difference(before.frames, after.frames)
    index = first_difference(before.signatures, after.signatures)
    # 입력이 끝난 뒤 대기하는 동안 추가 정지가 기록될 수 있다. 지우지 않고 차이로 표시한다.
    tail_stop = (
        frame is None
        and index == len(before.events) + 1 == len(after.events)
        and before.signatures[-1][0] != "stop"
        and after.signatures[-1] == ("stop", "hand_lost")
        and number(after.events[-1]["t"]) > after.last_hand
    )
    # 한쪽의 미확인 정지를 먼저 지우면 다음 정지와 잘못 짝지을 수 있다.
    common_events = before.signatures[:index - 1] if index else before.signatures
    count = sum(kind == "stop" for kind, _ in common_events) if frame is None else 0
    pairs = [
        (a, b) for a, b in zip(before.durations[:count], after.durations[:count])
        if a is not None and b is not None
    ]

    def metrics(trial, side):
        ms = median(pair[side] for pair in pairs) if pairs else None
        return {**trial.metrics, "paired_median_ms": round(number(ms), 3) if pairs else None}

    return {
        "source": metrics(before, 0),
        "replay": metrics(after, 1),
        "paired_stops": len(pairs),
        "first_input_difference": frame,
        "first_event_difference": {
            "index": index,
            "source": before.event_at(index),
            "replay": after.event_at(index),
        } if index else None,
        "extra_stop_after_input": tail_stop,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="원본 기록 폴더")
    parser.add_argument("replay", type=Path, help="재시험 기록 폴더")
    args = parser.parse_args()
    try:
        result = compare(args.source, args.replay)
    except (OSError, csv.Error, KeyError, TypeError, ValueError) as error:
        parser.error(f"기록을 읽을 수 없습니다. {error}")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()

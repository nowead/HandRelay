"""기록을 생성하고 콘솔에 표시할 요약을 읽는다. rosbag 변환은 호출자가 제공한다."""

import csv
import json
import math
import threading

from recorder.measure_stop import finite_time, measure
from sim.workcell import HOME


class Recordings:
    def __init__(self, root, recorder, export):
        self.root = root
        self.recorder = recorder
        self.export = export
        self.name = None
        self._cache = {}
        self._lock = threading.Lock()

    @property
    def running(self):
        return self.recorder.running

    def ready(self):
        """기본 토픽과 해당 기록 모드의 연결 조건을 충족하면 bag 폴더가 생긴다."""
        return self.running and (self.root / self.name / "bag").is_dir()

    def unused_name(self, base):
        name, n = base, 2
        while (self.root / name).exists():
            name = f"{base}_{n}"
            n += 1
        return name

    def start(self, name, *, wait_for_hand=False):
        folder = self.root / name
        folder.mkdir(parents=True)
        self.name = name
        options = ["--wait-for-hand"] if wait_for_hand else []
        self.recorder.start(str(folder), *options)

    def stop(self):
        if not self.running:
            return
        self.recorder.stop()
        folder = self.root / self.name
        if (folder / "bag").is_dir():
            self.export(folder)
        else:
            folder.rmdir()  # 쓰기 시작하기 전에 끝냈다.

    def rows(self):
        """여러 SSE 연결이 같은 기록을 동시에 읽더라도 완성된 요약만 공유한다."""
        rows = []
        with self._lock:
            cache = {}
            for states in self.root.glob("*/states.csv"):
                folder = states.parent
                if self.running and folder.name == self.name:
                    continue
                try:
                    files = ("states.csv", "events.csv", "commands.csv", "block.csv")
                    key = tuple(version(folder / name) for name in files)
                    previous, row, issue = self._cache.get(folder.name, (None, None, None))
                    if previous != key:
                        row = {"name": folder.name, "time": states.stat().st_mtime, **summarize(folder)}
                        # NaN 등이 SSE 전체를 읽을 수 없게 만드는 일을 막는다.
                        json.dumps(row, allow_nan=False)
                        issue = replay_issue(folder, row)
                except (OSError, csv.Error, ValueError, KeyError, IndexError, TypeError):
                    # 복사나 변환이 끝나지 않은 폴더는 다음 조회에서 다시 읽는다.
                    continue
                cache[folder.name] = key, row, issue
                if not issue and not has_bag(folder):
                    issue = "원본 rosbag 필요"
                rows.append({**row, "can_replay": issue is None, "replay_issue": issue})
            self._cache = cache
        return sorted(rows, key=lambda row: -row["time"])


def version(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_mtime_ns, info.st_size


def has_bag(folder):
    """CSV와 따로 복사하는 rosbag은 목록을 갱신할 때마다 확인한다."""
    bag = folder / "bag"

    def nonempty(path):
        return path.is_file() and path.stat().st_size > 0

    try:
        return nonempty(bag / "metadata.yaml") and any(nonempty(path) for path in bag.glob("*.mcap"))
    except OSError:
        return False


def replay_issue(folder, row):
    if not row["stops"]:
        return "정지 기록 없음"
    if not row["from_resume"]:
        return "기록 기준 · 첫 재개 누락"
    if not (folder / "block.csv").is_file():
        return "블록 기록 필요"
    try:
        initial_pose(folder)
    except (OSError, csv.Error, StopIteration, ValueError, KeyError, TypeError):
        return "시작 자세 확인 필요"
    return None


def initial_pose(folder):
    """팔을 움직이기 전에 관절 7개, 손가락과 블록의 위치를 모두 확인한다."""
    with (folder / "states.csv").open() as stream:
        state = next(csv.DictReader(stream))
        joints = {key: float(state[key]) for key in (*HOME, "panda_finger_joint1")}
    with (folder / "block.csv").open() as stream:
        block = next(csv.DictReader(stream))
        position = tuple(float(block[axis]) for axis in "xyz")
    if not all(math.isfinite(v) for v in (*joints.values(), *position)):
        raise ValueError("시작 자세에 유효하지 않은 좌표가 있습니다.")
    return joints, position


def summarize(folder):
    with open(folder / "commands.csv") as f:
        commands = sum(1 for _ in f) - 1
    with open(folder / "states.csv") as f:
        reader = csv.DictReader(f)
        first = last = next(reader, None)
        for last in reader:
            pass
    stops, from_resume = measure(folder)
    if not first:
        return {"commands": commands, "seconds": None, "change": None, "stops": stops, "from_resume": from_resume}
    begin, end = (finite_time(row.get("t")) for row in (first, last))
    seconds = end - begin if None not in (begin, end) and end >= begin else None
    a, b = ([float(row[key]) for key in "xyz"] for row in (first, last))
    return {
        "commands": commands,
        "seconds": seconds,
        "change": [q - p for p, q in zip(a, b)],
        "stops": stops,
        "from_resume": from_resume,
    }

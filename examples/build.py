"""원본 8회에서 분석에 쓰는 CSV 열만 골라 배포용 예제를 만든다. 저장소 루트에서 실행한다."""

import csv
import io
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIALS = ("carry1", "carry2", "carry3", "carry4", "carry5", "occlusion1", "occlusion2", "occlusion3")
ARM = [f"panda_joint{i}_vel" for i in range(1, 8)]


def columns(trial):
    yield "events.csv", ["t", "type", "reason", "last_input_t"]
    states = ["t", "x", "y", "z", *ARM]
    if trial.startswith("carry"):
        states += ["panda_finger_joint1", "panda_finger_joint2"]
        yield "block.csv", ["t", "x", "y", "z"]
    else:
        yield "hand.csv", ["t", "visible", "x", "y"]
    if trial == "carry2":
        yield "hand.csv", ["t", "visible", "pinch"]
    yield "states.csv", states


def select(path, fields):
    data = io.StringIO()
    writer = csv.writer(data, lineterminator="\n")
    writer.writerow(fields)
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            writer.writerow(row[name] for name in fields)
    return data.getvalue()


def replay_files():
    # 단일 웹캠 조종의 로봇 자세만 제공한다. 절대 시각과 손 입력은 내보내지 않는다.
    parts = [f"link{i}" for i in range(1, 8)] + ["hand", "leftfinger", "rightfinger"]
    pose = ["x", "y", "z", "qx", "qy", "qz", "qw"]
    yield "states.csv", ["t", "x", "y", "z"]
    yield "links.csv", ["t", *[f"panda_{part}_{axis}" for part in parts for axis in pose]]
    yield "block.csv", ["t", *pose]
    yield "events.csv", ["t", "type", "reason", "last_input_t"]
    yield "stops.csv", ["t", "reason", "last_input_t", "stopped_t"]


def build(target, files):
    # 이름과 날짜를 고정해 같은 원본으로 다시 만들 때 실행 환경의 정보가 섞이지 않게 한다.
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for trial, name, fields in files:
            info = zipfile.ZipInfo(f"{trial}/{name}", date_time=(2026, 12, 16, 0, 0, 0))
            info.create_system = 3
            content = select(ROOT / "records" / trial / name, fields)
            archive.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED)
    target.write_bytes(data.getvalue())
    print(f"{target.name}  {target.stat().st_size:,} bytes")


def main():
    examples = ROOT / "examples"
    build(examples / "trials.zip", ((t, name, fields) for t in TRIALS for name, fields in columns(t)))
    build(examples / "replay.zip", (("occlusion1", name, fields) for name, fields in replay_files()))


if __name__ == "__main__":
    main()

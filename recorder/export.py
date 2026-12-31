#!/usr/bin/env python3
"""기록(rosbag)에서 CSV 를 뽑는다. 컨테이너 안에서 실행한다. 콘솔이 기록을 끝낼 때마다 실행하므로 보통은 직접 쓸 일이 없다.

  export.py records/run1          # records/run1/bag 을 읽어 records/run1/*.csv 를 만든다

  states.csv    /joint_states 메시지 하나가 한 줄. 같은 시각의 집게 자세(TF)를 함께 적는다
  commands.csv  Servo 가 받은 트위스트 명령
  hand.csv      손 입력 (/hand)
  events.csv    손 제어의 사건 (/handrelay/events)
  block.csv     블록 자세
  links.csv     팔의 부품마다 panda_link0 에서 본 자세. states.csv 와 줄이 하나씩 짝을 이룬다
  stops.csv     정지마다 마지막 입력, 정지 요청(t), 실제 정지 시각 (measure_stop.py 가 잰 값)

모든 파일의 시간 기준은 같다.
  stamp  시각 (초). Gazebo 가 켜진 뒤 흐른 시뮬레이션 시간이다
  t      첫 관절 상태부터 흐른 시간 (초)
위치는 m, 자세는 쿼터니언, 관절은 rad (손가락은 m), 속도는 m/s 와 rad/s.
"""
import argparse
import csv
import os
import sys
from collections import defaultdict
from pathlib import Path

import rosbag2_py
from rclpy.duration import Duration
from rclpy.serialization import deserialize_message
from rclpy.time import Time
from rosidl_runtime_py.utilities import get_message
from tf2_ros import Buffer, TransformException

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recorder.measure_stop import find_stops  # noqa: E402

# 움직이는 부품. panda_link0 은 바닥에 고정돼 있다
LINKS = [f"panda_link{n}" for n in range(1, 8)] + ["panda_hand", "panda_leftfinger", "panda_rightfinger"]


def read(bag):
    """{토픽: [(기록된 시각 (ns), 메시지), ...]}. 온 적이 없는 토픽은 빈 목록이다."""
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag)), rosbag2_py.ConverterOptions("", ""))
    types = {topic.name: get_message(topic.type) for topic in reader.get_all_topics_and_types()}
    messages = defaultdict(list)
    while reader.has_next():
        topic, data, time = reader.read_next()
        messages[topic].append((time, deserialize_message(data, types[topic])))
    return messages


def ns(stamp):
    return stamp.sec * 10**9 + stamp.nanosec


def pose(p, q):
    return [f"{value:.6f}" for value in (p.x, p.y, p.z, q.x, q.y, q.z, q.w)]


def export(folder, ee_frame="panda_hand", *, trace_samples=False):
    folder = Path(folder)
    messages = read(folder / "bag")
    joint_states = [msg for _, msg in messages["/joint_states"]]
    start = ns(joint_states[0].header.stamp)
    times = lambda time: [f"{time / 1e9:.9f}", f"{(time - start) / 1e9:.6f}"]

    def write(name, header, rows):
        # 다 쓴 다음에 이름을 바꿔서, 콘솔이 쓰다 만 파일을 읽지 않게 한다
        part = folder / f".{name}"
        with open(part, "w", newline="") as f:
            csv.writer(f).writerows([["stamp", "t", *header], *rows])
        part.rename(folder / name)

    write(
        "commands.csv",
        ["frame_id", "vx", "vy", "vz", "wx", "wy", "wz"],
        [
            [*times(ns(m.header.stamp)), m.header.frame_id]
            + [v for part in (m.twist.linear, m.twist.angular) for v in (part.x, part.y, part.z)]
            for _, m in messages["/servo_node/delta_twist_cmds"]
        ],
    )
    write(
        "hand.csv",
        ["visible", "x", "y", "pinch", "height", "space"],
        # 다시 튼 입력에는 처음 기록할 때의 stamp 가 남아 있으므로, 이번에 기록된 시각을 쓴다
        [
            [*times(time), int(m.visible), f"{m.x:.5f}", f"{m.y:.5f}", f"{m.pinch:.3f}", m.height, int(m.space)]
            for time, m in messages["/hand"]
        ],
    )
    write(
        "events.csv",
        ["type", "reason", "last_input_t"],
        [
            [*times(ns(m.stamp)), m.type, m.reason, times(ns(m.last_input))[1] if m.type == "stop" else ""]
            for _, m in messages["/handrelay/events"]
        ],
    )
    write(
        "block.csv",
        ["x", "y", "z", "qx", "qy", "qz", "qw"],
        [
            [*times(ns(m.header.stamp)), *pose(m.pose.position, m.pose.orientation)]
            for _, m in messages["/model/block/pose"]
        ],
    )

    buffer = Buffer(cache_time=Duration(seconds=10**6))
    for topic, add in (("/tf", buffer.set_transform), ("/tf_static", buffer.set_transform_static)):
        for _, msg in messages[topic]:
            for transform in msg.transforms:
                add(transform, "bag")
    names = list(joint_states[0].name)
    rows, link_rows, trace = [], [], []
    for msg in joint_states:
        timestamp = times(ns(msg.header.stamp))
        if trace_samples:
            # 원본 관절 메시지 순서 보존. TF가 없으면 대응하는 상태 행을 비워 둔다.
            trace.append([*timestamp, ""])
        try:
            # robot_state_publisher 가 관절 상태의 시각을 그대로 붙여 보낸다
            hand, *links = [
                buffer.lookup_transform_core("panda_link0", frame, Time.from_msg(msg.header.stamp)).transform
                for frame in (ee_frame, *LINKS)
            ]
        except TransformException:  # 기록의 처음과 끝에서 TF 가 짝이 없는 줄
            continue
        position, velocity = dict(zip(msg.name, msg.position)), dict(zip(msg.name, msg.velocity))
        rows.append(
            [*timestamp, *pose(hand.translation, hand.rotation)]
            + [f"{position[name]:.6f}" for name in names]
            + [f"{velocity[name]:.6f}" for name in names]
        )
        link_rows.append([*timestamp, *[v for link in links for v in pose(link.translation, link.rotation)]])
        if trace_samples:
            trace[-1][-1] = len(rows)
    if trace_samples:
        write("joint_trace.csv", ["state_row"], trace)
    write("links.csv", [f"{link}_{axis}" for link in LINKS for axis in ("x", "y", "z", "qx", "qy", "qz", "qw")], link_rows)
    # 콘솔은 states.csv 가 있는 폴더를 기록으로 보므로 마지막에 쓴다
    write("states.csv", ["x", "y", "z", "qx", "qy", "qz", "qw", *names, *[f"{name}_vel" for name in names]], rows)
    write(  # states.csv 를 읽어서 잰다
        "stops.csv",
        ["reason", "last_input_t", "stopped_t"],
        [
            [f"{start / 1e9 + s['requested']:.9f}", f"{s['requested']:.6f}", s["reason"], f"{s['last_input']:.6f}"]
            + ["" if s["stopped"] is None else f"{s['stopped']:.6f}"]
            for s in find_stops(folder)
        ],
    )

    # 컨테이너는 root 로 돌지만 기록은 저장소 주인의 것이어야 호스트에서 지울 수 있다
    owner = folder.parent.parent.stat()
    for path in (folder.parent, folder, *folder.rglob("*")):
        os.chown(path, owner.st_uid, owner.st_gid)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="기록(rosbag)에서 CSV 를 뽑는다.")
    ap.add_argument("folder", help="기록 폴더 (records/이름)")
    ap.add_argument("--frame", default="panda_hand", help="states.csv 에 위치를 적을 좌표계")
    args = ap.parse_args()
    export(args.folder, args.frame)

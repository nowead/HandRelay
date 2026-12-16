#!/usr/bin/env python3
"""보낸 명령과 그 결과(관절 상태, 집게 위치)를 시각과 함께 CSV 로 남긴다. 컨테이너 안에서 실행한다.

  recorder.py records/z_plus      # 이 폴더에 두 파일을 만든다. 종료는 Ctrl-C (콘솔의 "기록 끝" 도 같다)

  commands.csv  Servo 가 받은 트위스트 명령. 메시지 하나가 한 줄.
  states.csv    /joint_states 메시지 하나가 한 줄. 같은 시각의 집게 자세(TF)를 함께 적는다.

두 파일의 시간 기준은 같다.
  stamp  메시지에 찍힌 시각 (초). Gazebo 가 켜진 뒤 흐른 시뮬레이션 시간이다.
  t      첫 메시지부터 흐른 시간 (초)
위치는 m, 자세는 쿼터니언, 관절은 rad (손가락은 m), 속도는 m/s 와 rad/s.
"""
import collections
import csv
import os
import sys

import rclpy
from geometry_msgs.msg import TwistStamped
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import JointState
from tf2_ros import Buffer, TransformException, TransformListener

# 집게 자세(TF)는 관절 상태보다 조금 늦게 도착한다. 이 개수만큼 기다려도 없으면 그 줄은 버린다.
MAX_PENDING = 200


class Recorder(Node):
    def __init__(self, out_dir):
        super().__init__("recorder")
        self.base_frame = self.declare_parameter("base_frame", "panda_link0").value
        self.ee_frame = self.declare_parameter("ee_frame", "panda_hand").value

        # 컨테이너는 root 로 돌지만 기록은 저장소 주인의 것이어야 호스트에서 지울 수 있다.
        # 이미 있는 가장 가까운 상위 폴더의 주인을 따른다.
        self.out_dir = os.path.abspath(out_dir)
        created = []
        existing = self.out_dir
        while not os.path.exists(existing):
            created.append(existing)
            existing = os.path.dirname(existing)
        self.owner = os.stat(existing)
        os.makedirs(self.out_dir, exist_ok=True)
        for path in created:
            os.chown(path, self.owner.st_uid, self.owner.st_gid)
        self.commands_file, self.commands = self.open_csv("commands.csv")
        self.states_file, self.states = self.open_csv("states.csv")
        self.commands.writerow(["stamp", "t", "frame_id", "vx", "vy", "vz", "wx", "wy", "wz"])

        self.start = None  # 첫 메시지의 시각. 시뮬레이션 시계는 /clock 을 받기 전에 0 이라 지금 시각을 쓸 수 없다
        self.joint_names = None
        self.pending = collections.deque()  # 집게 자세를 아직 못 찾은 관절 상태
        self.command_count = 0
        self.first_position = None
        self.last_position = None
        self.dropped = 0

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.create_subscription(TwistStamped, "/servo_node/delta_twist_cmds", self.on_command, 100)
        self.create_subscription(JointState, "/joint_states", self.on_joint_state, 100)
        # 팔이 멈춰 있어도 TF 는 계속 오므로, 밀린 줄은 타이머에서도 처리한다.
        self.create_timer(0.02, self.write_ready_states)
        self.get_logger().info(f"기록 중: {self.out_dir} ({self.base_frame} 에서 본 {self.ee_frame}). 종료는 Ctrl-C")

    def open_csv(self, name):
        path = os.path.join(self.out_dir, name)
        f = open(path, "w", newline="", buffering=1)
        os.chown(path, self.owner.st_uid, self.owner.st_gid)
        return f, csv.writer(f)

    def times(self, stamp):
        """(메시지 시각, 기록 시작부터 흐른 시간) 을 문자열로 돌려준다."""
        if self.start is None:
            self.start = Time.from_msg(stamp)
        elapsed = (Time.from_msg(stamp) - self.start).nanoseconds / 1e9
        return f"{stamp.sec}.{stamp.nanosec:09d}", f"{elapsed:.6f}"

    def on_command(self, msg):
        v, w = msg.twist.linear, msg.twist.angular
        self.commands.writerow([*self.times(msg.header.stamp), msg.header.frame_id, v.x, v.y, v.z, w.x, w.y, w.z])
        self.command_count += 1

    def on_joint_state(self, msg):
        if self.joint_names is None:
            self.joint_names = list(msg.name)
            self.states.writerow(["stamp", "t", "x", "y", "z", "qx", "qy", "qz", "qw", *self.joint_names])
        self.pending.append(msg)
        self.write_ready_states()

    def write_ready_states(self):
        while self.pending:
            msg = self.pending[0]
            try:
                # 관절 상태와 같은 시각의 집게 자세. robot_state_publisher 가 관절 상태의 시각을 그대로 붙여 보낸다.
                tf = self.tf_buffer.lookup_transform(self.base_frame, self.ee_frame, Time.from_msg(msg.header.stamp))
            except TransformException:
                if len(self.pending) <= MAX_PENDING:
                    return
                self.pending.popleft()
                self.dropped += 1
                continue
            self.pending.popleft()
            p, q = tf.transform.translation, tf.transform.rotation
            position = dict(zip(msg.name, msg.position))
            self.states.writerow(
                [*self.times(msg.header.stamp)]
                + [f"{value:.6f}" for value in (p.x, p.y, p.z, q.x, q.y, q.z, q.w)]
                + [f"{position[name]:.6f}" for name in self.joint_names]
            )
            self.last_position = (p.x, p.y, p.z)
            if self.first_position is None:
                self.first_position = self.last_position

    def close(self):
        self.commands_file.close()
        self.states_file.close()
        print(f"\n기록 끝: {self.out_dir}")
        print(f"  명령 {self.command_count}개 (commands.csv)")
        if self.first_position is None:
            print("  집게 위치를 하나도 받지 못했다. 시뮬레이터가 켜져 있는지 확인한다.")
            return
        fmt = lambda values: "(" + ", ".join(f"{value:+.3f}" for value in values) + ")"
        change = [b - a for a, b in zip(self.first_position, self.last_position)]
        print(f"  집게 위치 처음 {fmt(self.first_position)} -> 마지막 {fmt(self.last_position)} m")
        print(f"  변화       {fmt(change)} m (states.csv)")
        if self.dropped:
            print(f"  집게 자세를 찾지 못해 버린 줄: {self.dropped}")


def main():
    args = rclpy.utilities.remove_ros_args(sys.argv)[1:]
    if len(args) != 1:
        sys.exit("사용법: recorder.py <기록 폴더>")
    rclpy.init()
    recorder = Recorder(args[0])
    try:
        rclpy.spin(recorder)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        recorder.close()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""손 입력부터 로봇의 움직임까지 한 번의 시도를 rosbag 으로 남긴다. 컨테이너 안에서 실행한다.

  recorder.py records/run1 --ros-args -p use_sim_time:=true      # records/run1/bag 을 만든다. 종료는 Ctrl-C

늘 흐르는 토픽이 모두 들어오면 bag 폴더를 열고 쓰기 시작한다.
--wait-for-hand 모드는 손 입력, 이벤트, 속도 명령의 발행자와 구독자가 연결된 것도 확인한다.
(ros2 bag record 는 토픽마다 듣기 시작하는 때가 달라서, 기록의 앞부분이 최대 2.6초 비는 것을 확인했다.)
만든 기록은 ros2 bag info 와 ros2 bag play 로 쓸 수 있다. CSV 는 export.py 로 뽑는다.
"""
import argparse
import signal
import sys
import time
from functools import partial

import rclpy
import rosbag2_py
from geometry_msgs.msg import PoseStamped, TwistStamped
from handrelay_msgs.msg import ControlEvent, HandInput
from moveit_msgs.msg import ServoStatus
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.signals import SignalHandlerOptions
from rclpy.utilities import remove_ros_args
from sensor_msgs.msg import JointState
from std_srvs.srv import Trigger
from tf2_msgs.msg import TFMessage

# 시뮬레이터가 켜져 있으면 늘 흐르는 토픽
ALWAYS = {
    "/joint_states": JointState,
    "/tf": TFMessage,
    "/tf_static": TFMessage,
    "/model/block/pose": PoseStamped,
    "/servo_node/status": ServoStatus,
}
# 조종할 때만 흐르는 토픽
SOMETIMES = {
    "/hand": HandInput,
    "/handrelay/events": ControlEvent,
    "/servo_node/delta_twist_cmds": TwistStamped,
}


class Recorder(Node):
    def __init__(self, folder, *, wait_for_hand=False):
        super().__init__("recorder")
        self.folder = folder
        self.writer = None
        self.waiting = set(ALWAYS)  # 아직 들어오지 않은 토픽
        self.hand_sources = {}
        self.static = []  # 처음에 한 번만 오는 토픽이라, 쓰기 시작할 때까지 들고 있는다
        for topic, kind in {**ALWAYS, **SOMETIMES}.items():
            qos = QoSProfile(depth=100)
            if topic == "/tf_static":
                qos.durability = DurabilityPolicy.TRANSIENT_LOCAL
            sub = self.create_subscription(kind, topic, partial(self.on_message, topic), qos, raw=True)
            if wait_for_hand and topic in SOMETIMES:
                self.hand_sources[topic] = sub

        # 구독자에게 발행자가 보여도 그 반대쪽의 연결 처리는 아직 진행 중일 수 있다.
        self.probes = {}
        if wait_for_hand:
            for name in ("/hand_bridge/recording_ready", "/hand_teleop/recording_ready"):
                self.probes[name] = (self.create_client(Trigger, name), None)
            self.poll = self.create_timer(0.05, self.check_publishers)

    def check_publishers(self):
        # 센서 콜백을 막지 않고 발행자마다 한 번에 한 요청만 보낸다.
        for name, (client, pending) in list(self.probes.items()):
            if pending is not None:
                if not pending.done():
                    continue
                if pending.result().success:
                    del self.probes[name]
                    continue
            if client.service_is_ready():
                self.probes[name] = (client, client.call_async(Trigger.Request()))
        if not self.probes:
            self.poll.cancel()

    def missing_sources(self):
        missing = [topic for topic, sub in self.hand_sources.items() if not sub.get_publisher_count()]
        return missing + list(self.probes)

    def on_message(self, topic, data):
        now = self.get_clock().now().nanoseconds
        if self.writer is None:
            if topic == "/tf_static":
                self.static.append(data)
            self.waiting.discard(topic)
            if self.waiting or not now or self.missing_sources():
                # 손을 움직이기 전에는 입력이 없다. 첫 메시지 대신 실제 구독 연결을 기다린다.
                return
            self.open()
            for static in self.static:
                self.writer.write("/tf_static", static, now)
            if topic == "/tf_static":
                return
        self.writer.write(topic, data, now)

    def open(self):
        self.writer = rosbag2_py.SequentialWriter()
        self.writer.open(
            rosbag2_py.StorageOptions(uri=f"{self.folder}/bag", storage_id="mcap"), rosbag2_py.ConverterOptions("", "")
        )
        for number, (topic, kind) in enumerate({**ALWAYS, **SOMETIMES}.items()):
            package, name = kind.__module__.split(".")[0], kind.__name__
            self.writer.create_topic(
                rosbag2_py.TopicMetadata(id=number, name=topic, type=f"{package}/msg/{name}", serialization_format="cdr")
            )
        self.get_logger().info(f"기록 중: {self.folder}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--wait-for-hand", action="store_true", help="손 조종의 세 발행자가 연결된 뒤 기록 시작")
    args = parser.parse_args(remove_ros_args(sys.argv)[1:])
    # raw 메시지를 복사하는 도중 신호가 오면 현재 콜백까지 마친 뒤 MCAP을 닫는다.
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    recorder = Recorder(args.folder, wait_for_hand=args.wait_for_hand)
    deadline = time.monotonic() + 15
    executor = rclpy.get_global_executor()
    executor.add_node(recorder)
    try:
        while not stopping and rclpy.ok():
            executor.spin_once(timeout_sec=0.1)
            if args.wait_for_hand and recorder.writer is None and time.monotonic() >= deadline:
                waiting = sorted(recorder.waiting) + recorder.missing_sources()
                raise TimeoutError(f"기록 시작 시간 초과. 대기 중인 토픽과 서비스 {waiting or ['/clock']}")
    finally:
        if recorder.writer:
            recorder.writer.close()
        recorder.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()

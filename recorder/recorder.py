#!/usr/bin/env python3
"""손 입력부터 로봇의 움직임까지 한 번의 시도를 rosbag 으로 남긴다. 컨테이너 안에서 실행한다.

  recorder.py records/run1 --ros-args -p use_sim_time:=true      # records/run1/bag 을 만든다. 종료는 Ctrl-C

늘 흐르는 토픽이 모두 들어온 순간부터 쓰기 시작하고, 그때 bag 폴더가 생긴다. 켠 뒤 그때까지 3초쯤 걸릴 수 있다.
(ros2 bag record 는 토픽마다 듣기 시작하는 때가 달라서, 기록의 앞부분이 최대 2.6초 비는 것을 확인했다.)
만든 기록은 ros2 bag info 와 ros2 bag play 로 쓸 수 있다. CSV 는 export.py 로 뽑는다.
"""
import signal
import sys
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
    def __init__(self, folder):
        super().__init__("recorder")
        self.folder = folder
        self.writer = None
        self.waiting = set(ALWAYS)  # 아직 들어오지 않은 토픽
        self.static = []  # 처음에 한 번만 오는 토픽이라, 쓰기 시작할 때까지 들고 있는다
        for topic, kind in {**ALWAYS, **SOMETIMES}.items():
            qos = QoSProfile(depth=100)
            if topic == "/tf_static":
                qos.durability = DurabilityPolicy.TRANSIENT_LOCAL
            self.create_subscription(kind, topic, partial(self.on_message, topic), qos, raw=True)

    def on_message(self, topic, data):
        now = self.get_clock().now().nanoseconds
        if self.writer is None:
            if topic == "/tf_static":
                self.static.append(data)
            self.waiting.discard(topic)
            if self.waiting or not now:  # 시계(/clock)도 들어와야 한다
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
    args = remove_ros_args(sys.argv)[1:]
    if len(args) != 1:
        sys.exit("사용법: recorder.py <기록 폴더>")
    # raw 메시지를 복사하는 도중 신호가 오면 현재 콜백까지 마친 뒤 MCAP을 닫는다.
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    recorder = Recorder(args[0])
    executor = rclpy.get_global_executor()
    executor.add_node(recorder)
    try:
        while not stopping and rclpy.ok():
            executor.spin_once(timeout_sec=0.1)
    finally:
        if recorder.writer:
            recorder.writer.close()
        recorder.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()

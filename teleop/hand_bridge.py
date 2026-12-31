#!/usr/bin/env python3
"""손 추적기가 UDP 로 보낸 손 입력을 ROS 토픽 /hand 로 옮긴다. 컨테이너 안에서 실행한다.

손 제어(hand_teleop.py)는 /hand 만 읽는다. 그래서 웹캠에서 온 입력과 기록에서 다시 튼 입력을 구별하지 않는다.
추적기에는 패킷마다 손 제어의 상태를 답해서 영상 창에 보이게 한다. 손 제어가 꺼져 있으면 답하지 않는다.
"""
import json
import signal
import socket
import sys
import threading
import time
from pathlib import Path

import rclpy
from handrelay_msgs.msg import ControlEvent, HandInput
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teleop.protocol import MAX_PACKET_BYTES, PacketStream  # noqa: E402
from teleop.recording_ready import serve_recording_status  # noqa: E402


class HandBridge(Node):
    def __init__(self):
        super().__init__("hand_bridge")
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", self.declare_parameter("port", 5005).value))
        self.sock.settimeout(0.25)
        self.control = {"active": False, "reason": None, "gripper": False}
        self.pub = self.create_publisher(HandInput, "/hand", 10)
        serve_recording_status(self, self.pub)
        self.create_subscription(ControlEvent, "/handrelay/events", self.on_event, 10)

    def on_event(self, event):
        if event.type == "resume":
            self.control = {"active": True, "reason": None, "gripper": False}
        elif event.type == "stop":
            self.control = {"active": False, "reason": event.reason, "gripper": False}
        else:
            self.control = {**self.control, "gripper": True}

    def receive(self):
        stream = PacketStream()
        while rclpy.ok():
            try:
                # 한 바이트 더 받아 잘린 패킷을 정상 JSON과 구별한다.
                data, sender = self.sock.recvfrom(MAX_PACKET_BYTES + 1)
            except socket.timeout:
                continue
            stamp = self.get_clock().now().to_msg()
            frame = stream.accept(data, time.monotonic())
            if frame is None:
                continue
            self.pub.publish(HandInput(stamp=stamp, **vars(frame)))
            if self.count_publishers("/handrelay/events"):
                try:
                    self.sock.sendto(json.dumps(self.control).encode(), sender)
                except OSError as error:
                    self.get_logger().warning(f"상태 응답 전송 실패 {error}", throttle_duration_sec=5.0)


def main():
    # 신호와 수신 루프가 동시에 ROS 컨텍스트를 닫지 않도록 메인 스레드에서 한 번만 종료한다.
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    node = HandBridge()

    def spin():
        try:
            rclpy.spin(node)
        except ExternalShutdownException:
            pass

    executor = threading.Thread(target=spin, daemon=True)
    executor.start()
    try:
        node.receive()
    except KeyboardInterrupt:
        pass
    finally:
        node.sock.close()
        rclpy.try_shutdown()
        executor.join()
        node.destroy_node()


if __name__ == "__main__":
    main()

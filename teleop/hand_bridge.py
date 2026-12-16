#!/usr/bin/env python3
"""손 추적기가 UDP 로 보낸 손 입력을 ROS 토픽 /hand 로 옮긴다. 컨테이너 안에서 실행한다.

손 제어(hand_teleop.py)는 /hand 만 읽는다. 그래서 웹캠에서 온 입력과 기록에서 다시 튼 입력을 구별하지 않는다.
추적기에는 패킷마다 손 제어의 상태를 답해서 영상 창에 보이게 한다. 손 제어가 꺼져 있으면 답하지 않는다.
"""
import json
import socket
import threading
import time

import rclpy
from handrelay_msgs.msg import ControlEvent, HandInput
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node


class HandBridge(Node):
    def __init__(self):
        super().__init__("hand_bridge")
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", self.declare_parameter("port", 5005).value))
        self.control = {"active": False, "reason": None, "gripper": False}
        self.pub = self.create_publisher(HandInput, "/hand", 10)
        self.create_subscription(ControlEvent, "/handrelay/events", self.on_event, 10)

    def on_event(self, event):
        if event.type == "resume":
            self.control = {"active": True, "reason": None, "gripper": False}
        elif event.type == "stop":
            self.control = {"active": False, "reason": event.reason, "gripper": False}
        else:
            self.control = {**self.control, "gripper": True}

    def receive(self):
        last_seq, last_time = 0, 0.0
        while True:
            data, sender = self.sock.recvfrom(1024)
            msg = HandInput(stamp=self.get_clock().now().to_msg())
            try:
                packet = json.loads(data)
                seq = int(packet["seq"])
                msg.space = bool(packet["space"])
                msg.visible = bool(packet["hand"])
                if msg.visible:
                    msg.x, msg.y, msg.pinch = float(packet["x"]), float(packet["y"]), float(packet["pinch"])
                    msg.height = int(packet["height"])
            except (ValueError, KeyError, TypeError):
                continue
            # 순서가 뒤바뀐 패킷은 버린다. 한동안 조용했다면 추적기가 다시 시작한 것이므로 받아들인다.
            now = time.monotonic()
            if seq <= last_seq and now - last_time < 0.5:
                continue
            last_seq, last_time = seq, now
            self.pub.publish(msg)
            if self.count_publishers("/handrelay/events"):
                self.sock.sendto(json.dumps(self.control).encode(), sender)


def main():
    rclpy.init()
    node = HandBridge()
    threading.Thread(target=node.receive, daemon=True).start()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass


if __name__ == "__main__":
    main()

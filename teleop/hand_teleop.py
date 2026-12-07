#!/usr/bin/env python3
"""UDP 로 받은 손 위치를 MoveIt Servo 트위스트 명령으로 바꿔 보낸다. 컨테이너 안에서 실행한다.

손이 움직인 만큼 손끝이 따라 움직인다(절대 위치가 아니라 이동량을 따른다).
로봇 뒤에 서서 로봇과 같은 방향을 보고 있다고 가정한 대응이다.
  손을 오른쪽으로      -> 손끝 -y (로봇의 오른쪽)
  손을 위로            -> 손끝 +z
  손을 카메라 쪽으로   -> 손끝 +x (로봇의 앞)
손이 안 보이면 명령을 보내지 않는다. 그러면 Servo 가 incoming_command_timeout 뒤에 팔을 세운다.
"""
import json
import math
import socket
import time

import rclpy
from geometry_msgs.msg import TwistStamped
from moveit_msgs.srv import ServoCommandType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node

RATE_HZ = 50.0
# 한 프레임 사이에 손이 이보다 멀리(화면 너비 단위) 옮겨졌으면 다른 손을 잡은 것으로 보고 이동량을 버린다.
JUMP = 0.15
# 손 크기는 떨림이 커서 새 값을 이 비율만큼만 반영한다.
SIZE_SMOOTHING = 0.3


class HandTeleop(Node):
    def __init__(self):
        super().__init__("hand_teleop")
        param = lambda name, default: self.declare_parameter(name, default).value
        self.frame_id = param("frame_id", "panda_link0")
        self.gain = param("gain", 0.6)  # 손이 화면 너비만큼 움직일 때 손끝이 가는 거리 (m)
        self.depth_gain = param("depth_gain", 0.3)  # 손이 e 배 커 보일 때 손끝이 앞으로 가는 거리 (m). 0 이면 끔
        self.kp = param("kp", 4.0)  # 남은 거리를 따라잡는 빠르기 (1/s)
        self.max_speed = param("max_speed", 0.25)  # 손끝 속도 상한 (m/s)
        self.max_lag = param("max_lag", 0.10)  # 밀려 있을 수 있는 거리 상한 (m)
        self.hand_timeout = param("hand_timeout", 0.2)  # 이 시간 동안 손 소식이 없으면 놓친 것으로 본다 (s)

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", param("port", 5005)))
        self.sock.setblocking(False)

        self.last_seq = 0
        self.last_packet_time = 0.0
        self.last_hand_time = None  # 마지막으로 손이 보인 시각. None 이면 손이 없다.
        self.prev = None  # 직전 (x, y, log(size))
        self.remaining = [0.0, 0.0, 0.0]  # 손끝이 아직 가야 할 거리 (m)
        self.tracking = False

        self.pub = self.create_publisher(TwistStamped, "/servo_node/delta_twist_cmds", 10)
        self.switch_to_twist()
        self.create_timer(1.0 / RATE_HZ, self.tick)
        self.get_logger().info("손 위치를 기다리는 중")

    def switch_to_twist(self):
        client = self.create_client(ServoCommandType, "/servo_node/switch_command_type")
        while not client.wait_for_service(timeout_sec=1.0):
            self.get_logger().info("servo_node 를 기다리는 중 (sim.sh 가 떠 있어야 한다)")
        future = client.call_async(ServoCommandType.Request(command_type=ServoCommandType.Request.TWIST))
        rclpy.spin_until_future_complete(self, future)
        if not future.result().success:
            raise RuntimeError("Servo 를 트위스트 입력 모드로 바꾸지 못했다")

    def read_packets(self):
        """도착해 있는 패킷을 모두 읽어 손 이동량을 remaining 에 더한다."""
        while True:
            try:
                data, _ = self.sock.recvfrom(1024)
            except BlockingIOError:
                return
            try:
                packet = json.loads(data)
                seq = int(packet["seq"])
                hand = None
                if packet["hand"]:
                    hand = (float(packet["x"]), float(packet["y"]), math.log(float(packet["size"])))
            except (ValueError, KeyError, TypeError):
                continue

            now = time.monotonic()
            # 순서가 뒤바뀐 패킷은 버린다. 한동안 조용했다면 추적기가 다시 시작한 것이므로 받아들인다.
            if seq <= self.last_seq and now - self.last_packet_time < 0.5:
                continue
            self.last_seq, self.last_packet_time = seq, now

            if hand is None:
                self.last_hand_time = None
                self.prev = None
                continue
            self.last_hand_time = now
            if self.prev is not None:
                dx, dy = hand[0] - self.prev[0], hand[1] - self.prev[1]
                log_size = self.prev[2] + SIZE_SMOOTHING * (hand[2] - self.prev[2])
                if math.hypot(dx, dy) < JUMP:
                    self.remaining[0] += self.depth_gain * (log_size - self.prev[2])
                    self.remaining[1] -= self.gain * dx
                    self.remaining[2] -= self.gain * dy
                    lag = math.hypot(*self.remaining)
                    if lag > self.max_lag:
                        self.remaining = [r * self.max_lag / lag for r in self.remaining]
                hand = (hand[0], hand[1], log_size)
            self.prev = hand

    def tick(self):
        self.read_packets()
        seen = self.last_hand_time is not None and time.monotonic() - self.last_hand_time < self.hand_timeout
        if seen != self.tracking:
            self.tracking = seen
            self.get_logger().info("손 추적 시작" if seen else "손을 놓침: 명령을 멈춘다")
        if not seen:
            # 손이 다시 보이면 그 자리에서 새로 시작한다.
            self.prev = None
            self.remaining = [0.0, 0.0, 0.0]
            return

        velocity = [self.kp * r for r in self.remaining]
        speed = math.hypot(*velocity)
        if speed > self.max_speed:
            velocity = [v * self.max_speed / speed for v in velocity]
        self.remaining = [r - v / RATE_HZ for r, v in zip(self.remaining, velocity)]

        msg = TwistStamped()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = self.frame_id
        msg.twist.linear.x, msg.twist.linear.y, msg.twist.linear.z = velocity
        self.pub.publish(msg)


def main():
    rclpy.init()
    try:
        rclpy.spin(HandTeleop())
    except (KeyboardInterrupt, ExternalShutdownException):
        pass


if __name__ == "__main__":
    main()

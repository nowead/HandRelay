#!/usr/bin/env python3
"""UDP 로 받은 손의 움직임을 MoveIt Servo 트위스트 명령과 집게 명령으로 바꿔 보낸다. 컨테이너 안에서 실행한다.

손이 움직인 만큼 손끝이 작업대와 나란한 평면에서 따라 움직인다(절대 위치가 아니라 이동량을 따른다).
로봇 뒤에 서서 로봇과 같은 방향을 보고 있다고 가정한 대응이다.
  손을 오른쪽으로      -> 손끝 -y (로봇의 오른쪽)
  손을 위로            -> 손끝 +x (로봇의 앞)
  W / S 키             -> 손끝 +z / -z. 누르고 있는 동안만 일정한 속도로.
                          블록을 집는 높이보다 아래로는 내려가지 않는다
  엄지와 검지를 모으면 -> 집게 닫기. 벌리면 열기

상태는 둘이다. 처음에는 대기다.
  대기 -> 조종  손이 보일 때 Space 를 누르면. 그때의 손 위치가 새 기준점이 된다
  조종 -> 대기  손이 hand_timeout 동안 안 보이거나(hand_lost) 한 프레임에 멀리 튀면(hand_jumped)
대기 중에는 명령을 보내지 않으므로 Servo 가 팔을 세운다. 집게는 그대로 둔다.
상태가 바뀔 때마다 /handrelay/events 에 "resume" 또는 "stop <이유>" 를 보내고, 추적기에는 패킷마다 지금 상태를 답한다.
"""
import json
import math
import socket
import sys
import time
from pathlib import Path

import rclpy
from control_msgs.action import GripperCommand
from geometry_msgs.msg import TwistStamped
from moveit_msgs.srv import ServoCommandType
from rclpy.action import ActionClient
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import String
from tf2_ros import Buffer, TransformException, TransformListener

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sim"))
from pick_place import CLOSED, GRASP_Z, GRIP_FORCE, OPEN  # noqa: E402

RATE_HZ = 50.0
# 한 프레임 사이에 손이 이보다 멀리(화면 너비 단위) 옮겨졌으면 다른 손을 잡은 것으로 보고 멈춘다.
JUMP = 0.15


class HandTeleop(Node):
    def __init__(self):
        super().__init__("hand_teleop")
        param = lambda name, default: self.declare_parameter(name, default).value
        self.frame_id = param("frame_id", "panda_link0")
        self.gain = param("gain", 0.6)  # 손이 화면 너비만큼 움직일 때 손끝이 가는 거리 (m)
        self.height_speed = param("height_speed", 0.08)  # W / S 키를 누르고 있을 때의 속도 (m/s)
        # 엄지와 검지 사이 (손 크기에 대한 비율). 두 값을 띄워서 경계에서 집게가 떨리지 않게 한다.
        self.pinch_close = param("pinch_close", 0.3)  # 이보다 모으면 닫는다
        self.pinch_open = param("pinch_open", 0.5)  # 이보다 벌리면 연다
        self.kp = param("kp", 4.0)  # 남은 거리를 따라잡는 빠르기 (1/s)
        self.max_speed = param("max_speed", 0.25)  # 평면 안에서의 손끝 속도 상한 (m/s)
        self.max_lag = param("max_lag", 0.10)  # 밀려 있을 수 있는 거리 상한 (m)
        self.hand_timeout = param("hand_timeout", 0.2)  # 이 시간 동안 손이 안 보이면 놓친 것으로 보고 멈춘다 (s)

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", param("port", 5005)))
        self.sock.setblocking(False)

        self.last_seq = 0
        self.last_packet_time = 0.0
        self.last_hand_time = None  # 마지막으로 손이 보인 시각
        self.prev = None  # 직전 (x, y)
        self.remaining = [0.0, 0.0]  # 손끝이 x, y 로 아직 가야 할 거리 (m)
        self.height = 0  # 높이 키. 1 위, -1 아래
        self.closed = None  # 재개한 뒤 집게에 마지막으로 보낸 명령. None 이면 아직 없다
        self.active = False  # 조종 중인가. 아니면 대기
        self.reason = None  # 마지막으로 멈춘 이유
        self.space = False  # 직전 패킷에서 Space 가 눌려 있었는가

        self.pub = self.create_publisher(TwistStamped, "/servo_node/delta_twist_cmds", 10)
        self.events = self.create_publisher(String, "/handrelay/events", 10)
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.gripper = ActionClient(self, GripperCommand, "/panda_hand_controller/gripper_cmd")
        self.switch_to_twist()
        self.create_timer(1.0 / RATE_HZ, self.tick)
        self.get_logger().info("대기: 손을 보이고 Space 를 누르면 시작한다")

    def switch_to_twist(self):
        client = self.create_client(ServoCommandType, "/servo_node/switch_command_type")
        while not client.wait_for_service(timeout_sec=1.0):
            self.get_logger().info("servo_node 를 기다리는 중 (시뮬레이터가 켜져 있어야 한다)")
        future = client.call_async(ServoCommandType.Request(command_type=ServoCommandType.Request.TWIST))
        rclpy.spin_until_future_complete(self, future)
        if not future.result().success:
            raise RuntimeError("Servo 를 트위스트 입력 모드로 바꾸지 못했다")

    def read_packets(self):
        """도착해 있는 패킷을 모두 처리하고, 보낸 쪽에 지금 상태를 답한다."""
        while True:
            try:
                data, sender = self.sock.recvfrom(1024)
            except BlockingIOError:
                return
            try:
                packet = json.loads(data)
                seq = int(packet["seq"])
                space = bool(packet["space"])
                hand = None
                if packet["hand"]:
                    hand = (float(packet["x"]), float(packet["y"]))
                    pinch, height = float(packet["pinch"]), int(packet["height"])
            except (ValueError, KeyError, TypeError):
                continue

            now = time.monotonic()
            # 순서가 뒤바뀐 패킷은 버린다. 한동안 조용했다면 추적기가 다시 시작한 것이므로 받아들인다.
            if seq <= self.last_seq and now - self.last_packet_time < 0.5:
                continue
            self.last_seq, self.last_packet_time = seq, now

            pressed = space and not self.space  # 누르고 있는 것은 치지 않는다
            self.space = space
            self.height = 0
            if hand is not None:
                self.last_hand_time = now
                if self.active:
                    self.follow(hand, pinch, height)
                elif pressed:
                    self.resume()
                self.prev = hand
            state = {"active": self.active, "reason": self.reason, "gripper": self.closed is not None}
            self.sock.sendto(json.dumps(state).encode(), sender)

    def resume(self):
        """지금 손 위치를 새 기준점으로 삼아 조종을 시작한다."""
        self.active = True
        self.remaining = [0.0, 0.0]
        self.closed = None
        self.publish_event("resume")

    def stop(self, reason):
        """명령을 끊고 재개 키를 기다린다. Servo 가 0.1초 뒤 팔을 세운다."""
        self.active = False
        self.reason = reason
        self.publish_event(f"stop {reason}")

    def publish_event(self, event):
        self.events.publish(String(data=event))
        self.get_logger().info(event)

    def follow(self, hand, pinch, height):
        dx, dy = hand[0] - self.prev[0], hand[1] - self.prev[1]
        if math.hypot(dx, dy) > JUMP:
            self.stop("hand_jumped")
            return
        self.height = height
        self.follow_pinch(pinch)
        self.remaining[0] -= self.gain * dy
        self.remaining[1] -= self.gain * dx
        lag = math.hypot(*self.remaining)
        if lag > self.max_lag:
            self.remaining = [r * self.max_lag / lag for r in self.remaining]

    def follow_pinch(self, pinch):
        """손가락을 모으면 집게를 닫고 벌리면 연다. 상태가 바뀔 때만 명령을 보낸다.

        재개한 뒤에는 손가락을 한 번 모아야 여는 명령이 나간다. 손을 벌린 채 재개해도 들고 있던 블록을 떨어뜨리지 않는다.
        """
        if pinch < self.pinch_close:
            closed = True
        elif pinch > self.pinch_open:
            closed = False
        else:
            return
        if closed == self.closed or (self.closed is None and not closed) or not self.gripper.server_is_ready():
            return
        self.closed = closed
        goal = GripperCommand.Goal()
        goal.command.position, goal.command.max_effort = (CLOSED if closed else OPEN), GRIP_FORCE
        self.gripper.send_goal_async(goal)
        self.get_logger().info("집게 닫기" if closed else "집게 열기")

    def vertical_speed(self):
        """높이 키에 따른 속도. 바닥을 누르면 팔이 휘어 옆으로 밀리므로, 집는 높이에 가까워지면 줄여서 거기서 멈춘다."""
        speed = self.height_speed * self.height
        if speed < 0:
            try:
                z = self.tf_buffer.lookup_transform("panda_link0", "panda_hand", Time()).transform.translation.z
            except TransformException:
                return 0.0
            speed = max(speed, min(0.0, self.kp * (GRASP_Z - z)))
        return speed

    def tick(self):
        self.read_packets()
        if self.active and time.monotonic() - self.last_hand_time > self.hand_timeout:
            self.stop("hand_lost")
        if not self.active:
            return

        velocity = [self.kp * r for r in self.remaining]
        speed = math.hypot(*velocity)
        if speed > self.max_speed:
            velocity = [v * self.max_speed / speed for v in velocity]
        self.remaining = [r - v / RATE_HZ for r, v in zip(self.remaining, velocity)]

        msg = TwistStamped()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = self.frame_id
        msg.twist.linear.x, msg.twist.linear.y = velocity
        msg.twist.linear.z = self.vertical_speed()
        self.pub.publish(msg)


def main():
    rclpy.init()
    try:
        rclpy.spin(HandTeleop())
    except (KeyboardInterrupt, ExternalShutdownException):
        pass


if __name__ == "__main__":
    main()

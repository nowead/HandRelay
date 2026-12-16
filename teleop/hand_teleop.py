#!/usr/bin/env python3
"""손 입력(/hand)을 MoveIt Servo 트위스트 명령과 집게 명령으로 바꿔 보낸다. 컨테이너 안에서 실행한다.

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
상태가 바뀌거나 집게 명령을 보낼 때마다 /handrelay/events 에 알린다.
"""
import math
import sys
from pathlib import Path

import rclpy
from control_msgs.action import GripperCommand
from geometry_msgs.msg import TwistStamped
from handrelay_msgs.msg import ControlEvent, HandInput
from moveit_msgs.srv import ServoCommandType
from rclpy.action import ActionClient
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sim"))
from pick_place import CLOSED, GRASP_Z, GRIP_FORCE, OPEN  # noqa: E402

RATE_HZ = 50.0
# 한 프레임 사이에 손이 이보다 멀리(화면 너비 단위) 옮겨졌으면 다른 손을 잡은 것으로 보고 멈춘다.
JUMP = 0.15
# 손가락을 벌린 것이 이만큼 이어져야 집게를 연다 (프레임). 모으고 있어도 인식이 한두 프레임 튀어서 벌린 것으로 보일 때가 있다.
OPEN_FRAMES = 3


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

        self.last_input = None  # 마지막으로 따라간 손 입력을 받은 시각
        self.prev = None  # 직전 (x, y)
        self.remaining = [0.0, 0.0]  # 손끝이 x, y 로 아직 가야 할 거리 (m)
        self.height = 0  # 높이 키. 1 위, -1 아래
        self.closed = None  # 재개한 뒤 집게에 마지막으로 보낸 명령. None 이면 아직 없다
        self.open_frames = 0  # 손가락을 벌린 것으로 보인 프레임이 이어진 수
        self.active = False  # 조종 중인가. 아니면 대기
        self.space = False  # 직전 입력에서 Space 가 눌려 있었는가

        self.pub = self.create_publisher(TwistStamped, "/servo_node/delta_twist_cmds", 10)
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.gripper = ActionClient(self, GripperCommand, "/panda_hand_controller/gripper_cmd")
        self.switch_to_twist()
        # 준비가 끝난 뒤에 만든다. 이 토픽이 보이면 손 제어가 켜진 것이다 (hand_bridge.py, console/server.py)
        self.events = self.create_publisher(ControlEvent, "/handrelay/events", 10)
        self.create_subscription(HandInput, "/hand", self.on_hand, 10)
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

    def on_hand(self, msg):
        pressed = msg.space and not self.space  # 누르고 있는 것은 치지 않는다
        self.space = msg.space
        self.height = 0
        if not msg.visible:
            return
        hand = (msg.x, msg.y)
        if self.active:
            self.follow(hand, msg.pinch, msg.height)
        elif pressed:
            self.resume()
        self.prev = hand
        if self.active:
            self.last_input = self.get_clock().now()

    def resume(self):
        """지금 손 위치를 새 기준점으로 삼아 조종을 시작한다."""
        self.active = True
        self.remaining = [0.0, 0.0]
        self.closed = None
        self.publish_event("resume")

    def stop(self, reason):
        """명령을 끊고 재개 키를 기다린다. Servo 가 0.1초 뒤 팔을 세운다."""
        self.active = False
        self.publish_event("stop", reason=reason, last_input=self.last_input.to_msg())

    def publish_event(self, kind, **detail):
        self.events.publish(ControlEvent(stamp=self.get_clock().now().to_msg(), type=kind, **detail))
        self.get_logger().info(f"{kind} {detail.get('reason', '')}")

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
        self.open_frames = self.open_frames + 1 if pinch > self.pinch_open else 0
        if pinch < self.pinch_close:
            closed = True
        elif self.open_frames >= OPEN_FRAMES:
            closed = False
        else:
            return
        if closed == self.closed or (self.closed is None and not closed) or not self.gripper.server_is_ready():
            return
        self.closed = closed
        goal = GripperCommand.Goal()
        goal.command.position, goal.command.max_effort = (CLOSED if closed else OPEN), GRIP_FORCE
        self.gripper.send_goal_async(goal)
        self.publish_event("close" if closed else "open")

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
        if self.active and (self.get_clock().now() - self.last_input).nanoseconds > self.hand_timeout * 1e9:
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

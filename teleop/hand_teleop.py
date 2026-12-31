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
import sys
from dataclasses import fields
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

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.workcell import CLOSED, GRIP_FORCE, OPEN  # noqa: E402
from teleop.control import RATE_HZ, ControlConfig, HandController  # noqa: E402
from teleop.recording_ready import serve_recording_status  # noqa: E402


class HandTeleop(Node):
    def __init__(self):
        super().__init__("hand_teleop")
        self.frame_id = self.declare_parameter("frame_id", "panda_link0").value
        params = {f.name: self.declare_parameter(f.name, f.default).value for f in fields(ControlConfig)}
        self.control = HandController(ControlConfig(**params))

        self.pub = self.create_publisher(TwistStamped, "/servo_node/delta_twist_cmds", 10)
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.gripper = ActionClient(self, GripperCommand, "/panda_hand_controller/gripper_cmd")
        self.switch_to_twist()
        # Servo를 발견해도 집게 액션 서버는 아직 연결 중일 수 있다.
        if not self.gripper.wait_for_server(timeout_sec=10.0):
            raise TimeoutError("집게 제어기를 찾지 못했습니다.")
        # 준비가 끝난 뒤에 만든다. 이 토픽이 보이면 손 제어가 켜진 것이다 (hand_bridge.py, console/ros_node.py)
        self.events = self.create_publisher(ControlEvent, "/handrelay/events", 10)
        self.create_subscription(HandInput, "/hand", self.on_hand, 10)
        serve_recording_status(self, self.events, self.pub)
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
        # rosbag을 다시 틀면 msg.stamp는 이전 시뮬레이션의 시각이다.
        now = self.get_clock().now()
        event = self.control.on_hand(msg, now.nanoseconds, gripper_ready=self.gripper.server_is_ready())
        if event:
            self.apply_event(event, now)

    def apply_event(self, event, now):
        if event.kind in ("close", "open"):
            goal = GripperCommand.Goal()
            goal.command.position = CLOSED if event.kind == "close" else OPEN
            goal.command.max_effort = GRIP_FORCE
            self.gripper.send_goal_async(goal)
        msg = ControlEvent(stamp=now.to_msg(), type=event.kind, reason=event.reason)
        if event.kind == "stop":
            msg.last_input = Time(nanoseconds=event.last_input_ns).to_msg()
        self.events.publish(msg)
        self.get_logger().info(f"{event.kind} {event.reason}".strip())

    def tick(self):
        z = None
        if self.control.height < 0:
            try:
                z = self.tf_buffer.lookup_transform("panda_link0", "panda_hand", Time()).transform.translation.z
            except TransformException:
                pass  # 높이를 모르면 제어기가 하강을 보류한다.

        now = self.get_clock().now()
        velocity, event = self.control.tick(now.nanoseconds, z)
        if event:
            self.apply_event(event, now)
        if velocity is not None:
            msg = TwistStamped()
            msg.header.stamp = now.to_msg()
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

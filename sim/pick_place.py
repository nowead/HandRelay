#!/usr/bin/env python3
"""블록을 집어 목표 구역에 놓는 정해진 순서를 실행하고, 블록의 마지막 위치로 성공을 판정한다. 컨테이너 안에서 실행한다.

  pick_place.py --ros-args -p use_sim_time:=true

팔은 손 조종과 같은 길(/servo_node/delta_twist_cmds)로 움직이고 집게는 panda_hand_controller 로 여닫는다.
시작할 때 블록을 처음 자리로 되돌린다. 팔은 초기 자세 근처에 있어야 한다.
성공: 블록 중심이 목표 구역 안에 있고 바닥에 놓여 있으며, 놓은 뒤 1초 동안 움직이지 않는다.
"""
import math
import sys

import rclpy
from control_msgs.action import GripperCommand
from geometry_msgs.msg import PoseStamped, TwistStamped
from moveit_msgs.srv import ServoCommandType
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from ros_gz_interfaces.msg import Entity
from ros_gz_interfaces.srv import SetEntityPose
from tf2_ros import Buffer, TransformException, TransformListener

RATE_HZ = 50.0
BLOCK = (0.5, 0.15, 0.025)  # 블록의 처음 자리 (m). cell.sdf 와 같다
GOAL = (0.5, -0.15)  # 목표 구역의 중심
GOAL_HALF = 0.06  # 목표 구역 한 변의 절반
PAD = 0.1037  # panda_hand 에서 손끝 가운데까지의 거리
GRASP_Z = BLOCK[2] + PAD
LIFT_Z = GRASP_Z + 0.15
OPEN, CLOSED = 0.038, 0.0  # 손가락 하나의 위치 (m)
GRIP_FORCE = 20.0  # N


def in_goal(block):
    """블록 중심이 목표 구역 안에 있고 바닥에 놓여 있는가."""
    return max(abs(block[0] - GOAL[0]), abs(block[1] - GOAL[1])) <= GOAL_HALF and abs(block[2] - BLOCK[2]) < 0.005


def block_request(x, y, z):
    """블록을 이 자리로 옮기는 요청."""
    request = SetEntityPose.Request(entity=Entity(name="block", type=Entity.MODEL))
    request.pose.position.x, request.pose.position.y, request.pose.position.z = x, y, z
    request.pose.orientation.w = 1.0
    return request


class PickPlace(Node):
    def __init__(self):
        super().__init__("pick_place")
        self.block = None
        self.tf = Buffer()
        self.listener = TransformListener(self.tf, self)
        self.create_subscription(PoseStamped, "/model/block/pose", self.on_block, 10)
        self.twist = self.create_publisher(TwistStamped, "/servo_node/delta_twist_cmds", 10)
        self.hand = ActionClient(self, GripperCommand, "/panda_hand_controller/gripper_cmd")
        self.hand.wait_for_server()
        self.call(ServoCommandType, "/servo_node/switch_command_type", ServoCommandType.Request(command_type=1))

    def on_block(self, msg):
        p = msg.pose.position
        self.block = (p.x, p.y, p.z)

    def call(self, kind, name, request):
        client = self.create_client(kind, name)
        client.wait_for_service()
        future = client.call_async(request)
        rclpy.spin_until_future_complete(self, future)
        if not future.result().success:
            raise RuntimeError(f"{name} 실패")

    def sleep(self, seconds):
        end = self.get_clock().now() + Duration(seconds=seconds)
        while self.get_clock().now() < end:
            rclpy.spin_once(self, timeout_sec=0.05)

    def position(self):
        while True:
            try:
                p = self.tf.lookup_transform("panda_link0", "panda_hand", Time()).transform.translation
                return (p.x, p.y, p.z)
            except TransformException:
                rclpy.spin_once(self, timeout_sec=0.05)

    def move(self, label, target, speed=0.15, tolerance=0.002, timeout=20.0):
        """집게(panda_hand)를 target 까지 직선으로 옮긴다. 남은 거리에 비례한 속도를 Servo 에 보낸다."""
        end = self.get_clock().now() + Duration(seconds=timeout)
        while True:
            error = [t - p for t, p in zip(target, self.position())]
            distance = math.hypot(*error)
            if distance < tolerance:
                break
            if self.get_clock().now() > end:
                raise RuntimeError(f"{label}: {timeout:.0f}초 안에 도착하지 못함 (남은 거리 {distance * 1000:.0f} mm)")
            scale = min(3.0, speed / distance)
            msg = TwistStamped()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = "panda_link0"
            msg.twist.linear.x, msg.twist.linear.y, msg.twist.linear.z = [e * scale for e in error]
            self.twist.publish(msg)
            self.sleep(1.0 / RATE_HZ)
        self.sleep(0.3)
        self.get_logger().info(f"{label}. 블록 {self.describe()}")

    def grip(self, label, position):
        goal = GripperCommand.Goal()
        goal.command.position, goal.command.max_effort = position, GRIP_FORCE
        sent = self.hand.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, sent)
        result = sent.result().get_result_async()
        rclpy.spin_until_future_complete(self, result)
        self.sleep(0.3)
        width = 2 * result.result().result.position
        self.get_logger().info(f"{label}: 손가락 사이 {width * 1000:.1f} mm. 블록 {self.describe()}")

    def describe(self):
        return "({:+.3f}, {:+.3f}, {:+.3f})".format(*self.block)

    def run(self):
        self.call(SetEntityPose, "/world/cell/set_pose", block_request(*BLOCK))
        self.grip("집게 열기", OPEN)
        x, y, _ = BLOCK
        self.move("블록 위", (x, y, LIFT_Z))
        self.move("내려가기", (x, y, GRASP_Z), speed=0.08)
        self.grip("집게 닫기", CLOSED)
        self.move("들기", (x, y, LIFT_Z), speed=0.08)
        if self.block[2] < BLOCK[2] + 0.10:
            return f"블록을 들지 못함 (높이 {self.block[2]:.3f} m)"
        self.move("목표 위로", (*GOAL, LIFT_Z))
        self.move("내려놓기", (*GOAL, GRASP_Z + 0.002), speed=0.08)
        self.grip("집게 열기", OPEN)
        self.move("물러나기", (*GOAL, LIFT_Z), speed=0.08)
        before = self.block
        self.sleep(1.0)
        if math.dist(before, self.block) > 0.001:
            return "블록이 놓인 뒤에도 움직임"
        if not in_goal(self.block):
            return f"목표 구역 밖 {self.describe()}"
        return None


def main():
    rclpy.init()
    node = PickPlace()
    try:
        failure = node.run()
    except RuntimeError as e:
        failure = str(e)
    if failure:
        node.get_logger().error(f"실패: {failure}")
        sys.exit(1)
    off = math.hypot(node.block[0] - GOAL[0], node.block[1] - GOAL[1])
    node.get_logger().info(f"성공: 블록 중심이 목표에서 {off * 1000:.1f} mm")


if __name__ == "__main__":
    main()

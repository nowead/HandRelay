#!/usr/bin/env python3
"""집게 끝을 한 축으로 일정 시간 움직이는 트위스트 명령을 보낸다. 컨테이너 안에서 실행한다.

  axis_move.py z 0.05              # panda_link0 의 +z 로 0.05 m/s, 2초
  axis_move.py z -0.05             # 속도의 부호를 바꾸면 반대 방향
  axis_move.py x 0.05 --frame panda_link8 --seconds 1

Gazebo 의 시계로 시각을 찍어야 하므로 끝에 --ros-args -p use_sim_time:=true 를 붙인다.

시간이 지나면 명령을 더 보내지 않는다. 그러면 Servo 가 incoming_command_timeout 뒤에 팔을 세운다.
"""
import argparse
import sys

import rclpy
from geometry_msgs.msg import TwistStamped
from moveit_msgs.srv import ServoCommandType
from rclpy.node import Node

RATE_HZ = 50.0


def main():
    parser = argparse.ArgumentParser(description="집게 끝을 한 축으로 움직인다")
    parser.add_argument("axis", choices=["x", "y", "z"])
    parser.add_argument("speed", type=float, help="m/s. 부호가 방향이다")
    parser.add_argument("--seconds", type=float, default=2.0)
    parser.add_argument("--frame", default="panda_link0", help="속도를 어느 좌표계의 축으로 해석할지")
    args = parser.parse_args(rclpy.utilities.remove_ros_args(sys.argv)[1:])

    rclpy.init()
    node = Node("axis_move")
    pub = node.create_publisher(TwistStamped, "/servo_node/delta_twist_cmds", 10)

    client = node.create_client(ServoCommandType, "/servo_node/switch_command_type")
    while not client.wait_for_service(timeout_sec=1.0):
        node.get_logger().info("servo_node 를 기다리는 중 (시뮬레이터가 켜져 있어야 한다)")
    future = client.call_async(ServoCommandType.Request(command_type=ServoCommandType.Request.TWIST))
    rclpy.spin_until_future_complete(node, future)
    if not future.result().success:
        raise RuntimeError("Servo 를 트위스트 입력 모드로 바꾸지 못했다")
    while pub.get_subscription_count() == 0:
        rclpy.spin_once(node, timeout_sec=0.1)

    count = round(args.seconds * RATE_HZ)
    node.get_logger().info(
        f"{args.frame} 의 {args.axis} 축으로 {args.speed:+.3f} m/s, {count}개 ({args.seconds:.1f}초)"
    )
    sent = 0

    def send():
        nonlocal sent
        msg = TwistStamped()
        msg.header.stamp = node.get_clock().now().to_msg()
        msg.header.frame_id = args.frame
        setattr(msg.twist.linear, args.axis, args.speed)
        pub.publish(msg)
        sent += 1

    node.create_timer(1.0 / RATE_HZ, send)
    while sent < count:
        rclpy.spin_once(node)
    node.get_logger().info("명령 끝")


if __name__ == "__main__":
    main()

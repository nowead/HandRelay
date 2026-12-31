"""콘솔에서 쓰는 ROS 구독, 좌표 조회, 명령 전송을 한 노드에 모은다."""

import time

from builtin_interfaces.msg import Duration
from control_msgs.action import GripperCommand
from geometry_msgs.msg import PoseStamped
from handrelay_msgs.msg import ControlEvent
from moveit_msgs.msg import ServoStatus
from moveit_msgs.srv import ServoCommandType
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.time import Time
from ros_gz_interfaces.srv import SetEntityPose
from sensor_msgs.msg import JointState
from tf2_ros import Buffer, TransformException, TransformListener
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

from sim.pick_place import block_request
from sim.workcell import GRIP_FORCE


class RobotNode(Node):
    def __init__(self):
        super().__init__("console")
        self.hand_event = None
        self.joints = {}
        self.joints_seen = 0.0
        self.servo = None
        self.block = None
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.create_subscription(JointState, "/joint_states", self.on_joints, 10)
        self.create_subscription(ServoStatus, "/servo_node/status", self.on_servo, 10)
        self.create_subscription(PoseStamped, "/model/block/pose", self.on_block, 10)
        self.create_subscription(ControlEvent, "/handrelay/events", self.on_hand_event, 10)
        self.trajectory = self.create_publisher(JointTrajectory, "/panda_arm_controller/joint_trajectory", 10)
        self.servo_client = self.create_client(ServoCommandType, "/servo_node/switch_command_type")
        self.gripper_client = ActionClient(self, GripperCommand, "/panda_hand_controller/gripper_cmd")
        self.block_client = self.create_client(SetEntityPose, "/world/cell/set_pose")

    def reset_state(self):
        self.joints = {}
        self.joints_seen = 0.0
        self.servo = None
        self.block = None
        self.hand_event = None
        self.tf_buffer.clear()  # 재시작한 Gazebo의 시계가 0에서 시작한다.

    def on_joints(self, msg):
        self.joints = dict(zip(msg.name, msg.position))
        self.joints_seen = time.monotonic()

    def on_servo(self, msg):
        self.servo = {"code": msg.code, "message": msg.message}

    def on_block(self, msg):
        p = msg.pose.position
        self.block = [p.x, p.y, p.z]

    def on_hand_event(self, msg):
        if msg.type in ("resume", "stop"):
            self.hand_event = f"{msg.type} {msg.reason}".strip()

    def ready(self):
        return (
            "panda_finger_joint1" in self.joints
            and time.monotonic() - self.joints_seen < 1.0
            and self.servo_client.service_is_ready()
            and self.gripper_client.server_is_ready()  # 제어기 가운데 마지막에 켜진다
        )

    def gripper(self):
        try:
            p = self.tf_buffer.lookup_transform("panda_link0", "panda_hand", Time()).transform.translation
        except TransformException:
            return None
        return [p.x, p.y, p.z]

    def hand_ready(self):
        return self.count_publishers("/handrelay/events") > 0

    def move_gripper(self, position):
        goal = GripperCommand.Goal()
        goal.command.position, goal.command.max_effort = position, GRIP_FORCE
        self.gripper_client.send_goal_async(goal)

    def place_block(self, position):
        self.block_client.call_async(block_request(*position))

    def move_joints(self, positions, seconds):
        msg = JointTrajectory(joint_names=list(positions))
        whole = int(seconds)
        msg.points = [
            JointTrajectoryPoint(
                positions=list(positions.values()),
                time_from_start=Duration(sec=whole, nanosec=int((seconds - whole) * 1e9)),
            )
        ]
        self.trajectory.publish(msg)

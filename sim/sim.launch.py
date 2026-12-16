"""Gazebo 안의 Panda, MoveIt Servo, RViz 를 켠다. moveit_servo 의 demo_ros_api.launch.py 를 바탕으로 했다.

  ros2 launch /workspace/sim/sim.launch.py                # 모두
  ros2 launch /workspace/sim/sim.launch.py gui:=false     # 화면 없이 물리와 Servo 만
모든 노드는 Gazebo 의 시계(/clock)를 쓴다.
"""
import os
import sys

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, SetEnvironmentVariable
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_param_builder import ParameterBuilder
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from model import panda_urdf  # noqa: E402


def generate_launch_description():
    robot_description = {"robot_description": panda_urdf(f"{HERE}/controllers.yaml")}
    moveit_config = (
        MoveItConfigsBuilder("moveit_resources_panda")
        .joint_limits(file_path="config/hard_joint_limits.yaml")
        .to_moveit_configs()
    )
    sim_time = {"use_sim_time": True}
    gui = IfCondition(LaunchConfiguration("gui"))
    share = get_package_share_directory("moveit_servo")

    return LaunchDescription(
        [
            DeclareLaunchArgument("gui", default_value="true"),
            SetEnvironmentVariable("GZ_SIM_RESOURCE_PATH", "/opt/ros/jazzy/share"),
            SetEnvironmentVariable("GZ_SIM_SYSTEM_PLUGIN_PATH", "/opt/ros/jazzy/lib"),
            ExecuteProcess(cmd=["gz", "sim", "-s", "-r", f"{HERE}/cell.sdf"], output="screen"),
            ExecuteProcess(cmd=["gz", "sim", "-g", "--gui-config", f"{HERE}/gui.config"], output="log", condition=gui),
            Node(
                package="ros_gz_bridge",
                executable="parameter_bridge",
                arguments=[
                    "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock",
                    "/model/block/pose@geometry_msgs/msg/PoseStamped[gz.msgs.Pose",
                    "/world/cell/set_pose@ros_gz_interfaces/srv/SetEntityPose",
                ],
            ),
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                parameters=[robot_description, sim_time],
            ),
            Node(
                package="ros_gz_sim",
                executable="create",
                arguments=["-world", "cell", "-topic", "robot_description", "-name", "panda"],
                parameters=[sim_time],
            ),
            Node(
                package="controller_manager",
                executable="spawner",
                arguments=[
                    "joint_state_broadcaster",
                    "panda_arm_controller",
                    "panda_hand_controller",
                    "--controller-manager-timeout",
                    "60",
                ],
                parameters=[sim_time],
            ),
            Node(
                package="moveit_servo",
                executable="servo_node",
                name="servo_node",
                parameters=[
                    {
                        "moveit_servo": ParameterBuilder("moveit_servo")
                        .yaml("config/panda_simulated_config.yaml")
                        .to_dict()
                    },
                    {"update_period": 0.01, "planning_group_name": "panda_arm"},
                    robot_description,
                    moveit_config.robot_description_semantic,
                    moveit_config.robot_description_kinematics,
                    moveit_config.joint_limits,
                    sim_time,
                ],
                output="screen",
            ),
            Node(
                package="rviz2",
                executable="rviz2",
                arguments=["-d", f"{share}/config/demo_rviz_config_ros.rviz"],
                parameters=[robot_description, moveit_config.robot_description_semantic, sim_time],
                output="log",
                condition=gui,
            ),
        ]
    )

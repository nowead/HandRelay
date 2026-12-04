#!/usr/bin/env bash
# 팔을 초기 자세로 되돌린다(3초). 특이점 근처에서 멈췄을 때 사용.
set -euo pipefail
exec docker exec -i handrelay /ros_entrypoint.sh \
  ros2 topic pub --once /panda_arm_controller/joint_trajectory \
  trajectory_msgs/msg/JointTrajectory \
  "{joint_names: [panda_joint1, panda_joint2, panda_joint3, panda_joint4, panda_joint5, panda_joint6, panda_joint7],
    points: [{positions: [0.0, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785], time_from_start: {sec: 3}}]}"

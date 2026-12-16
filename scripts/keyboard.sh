#!/usr/bin/env bash
# 공식 키보드 텔레옵 노드. 이 터미널에 포커스가 있어야 키 입력이 전달된다.
set -euo pipefail
exec docker exec -it handrelay /ros_entrypoint.sh \
  ros2 run moveit_servo servo_keyboard_input --ros-args -p use_sim_time:=true

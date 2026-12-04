#!/usr/bin/env bash
# 공식 MoveIt Servo 데모(Panda + mock ros2_control + RViz)를 실행한다.
# 실행할 때마다 컨테이너를 새로 만들어 로봇을 초기 자세로 되돌린다. 종료: Ctrl-C
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up -d --force-recreate
exec docker exec -it handrelay /ros_entrypoint.sh \
  ros2 launch moveit_servo demo_ros_api.launch.py

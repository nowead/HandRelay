#!/usr/bin/env bash
# ROS 환경이 잡힌 컨테이너 셸을 연다. 인자를 주면 그 명령만 실행한다.
#   ./scripts/shell.sh                      # 대화형 셸
#   ./scripts/shell.sh ros2 topic list      # 한 줄 실행
set -euo pipefail
if [ -t 0 ]; then tty=-it; else tty=-i; fi
if [ $# -eq 0 ]; then set -- bash; fi
exec docker exec "$tty" handrelay /ros_entrypoint.sh "$@"

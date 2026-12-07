#!/usr/bin/env bash
# 손 위치(UDP)를 Servo 트위스트 명령으로 바꾸는 노드. sim.sh 가 떠 있어야 한다.
# 값을 바꾸려면: ./scripts/hand.sh --ros-args -p gain:=0.8 -p depth_gain:=0.0
set -euo pipefail
if [ -t 0 ]; then tty=-it; else tty=-i; fi
exec docker exec "$tty" handrelay /ros_entrypoint.sh \
  python3 /workspace/teleop/hand_teleop.py "$@"

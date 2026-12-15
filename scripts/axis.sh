#!/usr/bin/env bash
# 집게 끝을 한 축으로 움직이는 명령을 보낸다. sim.sh 가 떠 있어야 한다.
#   ./scripts/axis.sh z 0.05                 # panda_link0 의 +z 로 0.05 m/s, 2초
#   ./scripts/axis.sh z -0.05                # 부호를 바꾸면 반대 방향
#   ./scripts/axis.sh x 0.05 --frame panda_link8 --seconds 1
set -euo pipefail
if [ -t 0 ]; then tty=-it; else tty=-i; fi
exec docker exec "$tty" handrelay /ros_entrypoint.sh \
  python3 /workspace/teleop/axis_move.py "$@"

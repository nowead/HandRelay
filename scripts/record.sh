#!/usr/bin/env bash
# 명령과 관절 상태·집게 위치를 records/<이름>/ 에 CSV 로 기록한다. sim.sh 가 떠 있어야 한다. 종료: Ctrl-C
#   ./scripts/record.sh z_plus     # records/z_plus/commands.csv, states.csv
#   ./scripts/record.sh            # 이름을 생략하면 현재 시각
set -euo pipefail
name="${1:-$(date +%Y%m%d-%H%M%S)}"
if [ -t 0 ]; then tty=-it; else tty=-i; fi
exec docker exec "$tty" handrelay /ros_entrypoint.sh \
  python3 /workspace/recorder/recorder.py "/workspace/records/$name" "${@:2}"

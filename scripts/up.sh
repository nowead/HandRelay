#!/usr/bin/env bash
# 콘솔, 시뮬레이터, 손 추적기(웹캠은 꺼 둔 채)를 켜고 브라우저에서 콘솔을 연다. 이미 켜져 있으면 그대로 둔다.
# docker/ 나 handrelay_msgs/ 가 바뀌었으면 이미지를 다시 만들고 컨테이너를 새로 켠다.
# 끄려면 ./scripts/down.sh
set -euo pipefail
cd "$(dirname "$0")/.."
url=http://localhost:8800
tracker_log=/tmp/handrelay-tracker.log

tracker_alive() { curl -s -m 2 "$url/api/state" | grep -q '"alive": true'; }
wait_for() { # 초, 명령...
  local end=$((SECONDS + $1)); shift
  until "$@"; do [ $SECONDS -lt $end ] || return 1; sleep 0.5; done
}

docker compose up -d --build
if ! wait_for 30 curl -sf -m 2 -o /dev/null "$url/api/state"; then
  echo "콘솔 서버가 켜지지 않았습니다. 확인: docker logs handrelay" >&2
  exit 1
fi

# 이미 도는 손 추적기는 0.5초마다 콘솔에 신호를 보낸다. 없을 때만 새로 켠다.
if ! wait_for 2 tracker_alive; then
  setsid nohup ./scripts/tracker.sh >"$tracker_log" 2>&1 </dev/null &
  wait_for 25 tracker_alive ||
    echo "손 추적기가 아직 안 떴습니다. 처음이면 설치하느라 몇 분 걸립니다. 확인: tail -f $tracker_log"
fi

echo "콘솔: $url   끄려면 ./scripts/down.sh"
(cd /mnt/c && powershell.exe -NoProfile -Command "Start-Process '$url'") || true

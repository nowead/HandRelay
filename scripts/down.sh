#!/usr/bin/env bash
# 모두 끈다. 손 추적기는 콘솔이 사라진 것을 알고 5초 뒤 스스로 끝난다.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose down

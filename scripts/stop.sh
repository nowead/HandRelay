#!/usr/bin/env bash
# 컨테이너를 내린다.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose down

#!/usr/bin/env bash
# 로컬 이미지에서 화면, 외부 통신, 웹캠 없이 실제 ROS 노드와 Gazebo 를 시험한다.
set -euo pipefail
cd "$(dirname "$0")/.."

docker run --rm --init --network none --pull=never \
  --mount "type=bind,src=$PWD,dst=/workspace,readonly" --workdir /workspace \
  --env PYTHONDONTWRITEBYTECODE=1 handrelay-sim \
  timeout -k 5s 210s python3 -u -m tests.sim_smoke

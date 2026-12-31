#!/usr/bin/env bash
# GitHub Actions와 로컬에서 같은 순서로 실행한다. ROS, Docker, 카메라는 사용하지 않는다.
set -euo pipefail
cd "$(dirname "$0")/.."

echo 'Git에 포함된 파일과 Unreal 설정 검사'
python3 scripts/check_index.py

echo 'Python, Bash, JavaScript 문법 검사'
python3 -m compileall -q console examples recorder scripts sim teleop tests tracker
for script in scripts/*.sh; do
  bash -n "$script"
done
node --check console/console.js

echo '단위 테스트 및 회귀 검사'
python3 -m unittest discover -v

echo '공개 예제 분석'
python3 recorder/report.py examples/trials.zip
python3 examples/compare_pinch.py

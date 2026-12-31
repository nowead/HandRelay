#!/usr/bin/env bash
# 실제 ROS 노드와 Gazebo를 외부 통신, 화면, 웹캠 없이 시험한다.
set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
  echo '사용법: ./scripts/check-sim.sh [--repeat 횟수] [--save-failures]'
}

runs=1
save=0
while (( $# )); do
  case "$1" in
    --repeat)
      if [[ ! ${2:-} =~ ^[1-9][0-9]{0,3}$ ]]; then
        echo '반복 횟수는 1~9999 사이의 정수여야 합니다.' >&2
        exit 2
      fi
      runs=$2
      shift 2 ;;
    --save-failures) save=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done

if (( save )); then
  mkdir -p log
  evidence=$(mktemp -d "$PWD/log/sim-XXXXXXXX")
  echo "실패 자료 저장 위치 $evidence"
fi

failures=0
for ((run=1; run<=runs; run++)); do
  echo "통합 검사 $run / $runs"
  options=()
  if (( save )); then
    # 작업 트리는 읽기 전용이다. 이번 검사 전용 디렉터리에만 결과를 쓸 수 있다.
    options=(--mount "type=bind,src=$evidence,dst=/evidence"
             --env "HANDRELAY_FAILURE_ZIP=/evidence/run-$run.zip")
  fi
  if docker run --rm --init --network none --pull=never \
    --mount "type=bind,src=$PWD,dst=/workspace,readonly" --workdir /workspace \
    --env PYTHONDONTWRITEBYTECODE=1 "${options[@]}" handrelay-sim \
    timeout -k 5s 210s python3 -u -m tests.sim_smoke; then
    continue
  else
    status=$?
    echo "통합 검사 $run 실패 (종료 코드 $status)" >&2
    failures=$((failures + 1))
    if (( save )) && [[ -f "$evidence/run-$run.zip" ]]; then
      echo "실패 자료 $evidence/run-$run.zip" >&2
    fi
    # 환경 오류 또는 사용자 중단은 다음 실행에서 반복하지 않는다.
    if (( status >= 125 || runs == 1 )); then exit "$status"; fi
  fi
done
echo "통합 검사 $runs회 중 $((runs - failures))회 통과, ${failures}회 실패"
(( failures == 0 ))

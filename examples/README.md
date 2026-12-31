# 실험 결과 재현하기

[프로젝트 소개](../README.md) · [직접 실험하기](../docs/experiments.md)

저장소 루트에서 실행한다. 오프라인 분석에는 Python 3.8 이상과 표준 라이브러리만 사용한다. Windows에서는 `python3` 대신 `py -3`을 사용할 수 있다.

## 기록 8개 분석

```bash
python3 recorder/report.py examples/trials.zip
```

압축을 풀지 않고 [보고서 코드](../recorder/report.py)가 매번 판정을 다시 계산한다. 5회의 운반 중 4회는 한 번에 성공했고 `carry2`에서는 세 번 들어 올렸다. 8개 기록 전체에서 정지 13건이 확인되며 중앙값은 0.678초다.

직접 수집한 실험은 `python3 recorder/report.py`로 분석한다. 다른 폴더를 인자로 줄 수도 있다. 분석 대상은 `carry*`, `occlusion*`으로 시작하는 하위 폴더이며 `_replay`가 포함된 폴더는 반복 시험 통계에서 제외한다.

## 집게 열림 판단 비교

```bash
python3 examples/compare_pinch.py
```

`carry2`의 첫 재개와 정지 사이에 수신한 손 입력에 [실제 제어 노드가 쓰는 판정기](../teleop/pinch.py)를 적용한다. 손을 모으면 닫고, 엄지와 검지 사이 거리를 손 크기로 나눈 값이 0.5보다 큰 프레임이 연속으로 들어오면 연다. 손이 보이지 않으면 연속 횟수가 끊긴다.

| 연속 프레임 | 열림 명령 | 열기로 판단한 구간의 첫 프레임부터 추가 대기 |
|---|---:|---|
| 1 | 8회 | 0ms |
| 2 | 4회 | 32~48ms |
| **3** | **3회** | **64~79ms** |
| 4 | 3회 | 95~112ms |
| 5 | 3회 | 127~144ms |

이 입력에서는 4~5프레임까지 기다려도 열림 횟수가 그대로여서 3프레임을 택했다. 시간은 `hand.csv`의 시뮬레이션 시각을 사용한다. 카메라 프레임 속도나 입력이 바뀌면 대기 시간도 달라진다. 이 비교에서 집게 제어기는 항상 요청을 받을 수 있다고 가정한다. 실제 파지 성공 여부는 [Gazebo 재시험](../docs/experiments.md#집게가-잘못-열리는-문제)에서 별도로 확인했다.

## 데이터 출처와 범위

[trials.zip](trials.zip)은 2026-12-16에 그리퍼 판정을 수정하기 전 수집한 CSV에서 아래 열을 추린 자료다. 원본의 샘플 간격과 상대 시각을 보존한다. 영상, 절대 시각, rosbag, 미리 계산한 `stops.csv`는 포함하지 않는다.

| 대상 | 파일 | 포함한 값 |
|---|---|---|
| 전체 | `events.csv` | 상대 시각, 이벤트 종류, 정지 이유, 마지막 입력 시각 |
| 전체 | `states.csv` | 상대 시각, 집게 위치, 팔 7개 관절의 속도 |
| 운반 5개 | `states.csv`, `block.csv` | 두 손가락의 관절 위치, 블록의 시각과 위치 |
| 가려짐 3개 | `hand.csv` | 상대 시각, 손 검출 여부, 정규화된 손바닥 위치 |
| `carry2` | `hand.csv` | 상대 시각, 손 검출 여부, 손가락 벌림 비율 |

원본 `records/carry1`~`carry5`, `records/occlusion1`~`occlusion3`이 있는 개발 환경에서만 `python3 examples/build.py`로 예제 ZIP을 다시 만들 수 있다. 실행하면 기존 예제 파일을 교체한다. 수집한 원본 기록은 Git에서 제외한다.

## Unreal 재생 예제

[replay.zip](replay.zip)은 `occlusion1`의 53.63초를 담았다. `states.csv`와 `links.csv`는 같은 5,364개 시각의 집게 위치와 부품 10개의 자세를 담는다. `block.csv`는 블록 위치와 회전, `events.csv`와 `stops.csv`는 사건과 정지 시각을 담는다. 모든 시각은 기록 시작 기준이다. 손 입력, 웹캠 영상, 절대 시각, rosbag은 제외했다.

[Unreal 실행 안내](../docs/unreal.md#공개-예제로-시작하기)에서 예제를 열 수 있다. [교차 검사](../tests/test_replay_example.py)는 이 기록의 집게 좌표와 이벤트가 분석용 ZIP과 같고, 관절 속도에서 계산한 정지 시각과 화면 표시가 일치하는지 확인한다. `build.py`는 두 ZIP을 함께 생성한다.

## 자동화 테스트

```bash
python3 -m unittest discover -v
```

관절 속도와 정지 관측 시간, 제어 상태 전이, UDP 패킷, 로컬 HTTP 서버의 응답, 작업 취소, 기록 목록, 집게 입력과 운반 결과를 검사한다. 프로세스 그룹에 대한 검사는 POSIX에서만 실행된다. [GitHub Actions](../.github/workflows/ci.yml)와 같은 검사를 모두 실행하려면 저장소를 복제한 환경에 Git, Bash, Python, Node.js가 필요하다.

```bash
./scripts/check.sh
```

[검사 스크립트](../scripts/check.sh)는 Git 인덱스와 Unreal 설정, 문법, 문서 링크, 회귀 테스트와 두 예제를 차례대로 검증한다. Git 인덱스 검사는 다음 커밋에 포함할 파일을 스테이징한 뒤 실행해야 해당 변경까지 확인할 수 있다. 테스트와 예제는 현재 작업 폴더의 파일을 읽는다.

실행 이력은 [GitHub Actions](https://github.com/nowead/HandRelay/actions/workflows/ci.yml)에서 브랜치와 커밋을 대조해 확인한다. 푸시에 해당하는 실행이 보이지 않으면 저장소 관리자는 같은 화면의 **Run workflow**에서 해당 브랜치를 지정해 수동으로 검사할 수 있다.

## ROS 통합 테스트

Docker와 Bash를 사용할 수 있는 환경에서 실행한다. 이미지가 이미 있다면 첫 번째 명령은 생략한다.

```bash
docker build -f docker/Dockerfile -t handrelay-sim .
./scripts/check-sim.sh
```

[검증 스크립트](../scripts/check-sim.sh)는 작업 폴더를 읽기 전용으로 연결하고 네트워크를 끈 별도 컨테이너에서 Gazebo와 MoveIt Servo를 실행한다. GUI와 웹캠은 사용하지 않는다.

1. 가상 Panda가 블록을 집고 놓은 뒤 목표 구역과 위치 변화를 검사한다.
2. [통합 테스트](../tests/sim_smoke.py)가 컨테이너 내부의 UDP 브리지에 정상 입력 35개, 형식이 잘못된 입력 1개, 중복 입력 1개를 보낸다. 짧은 손가락 인식 오류와 손 추적 유실을 포함한다.
3. 실제 rosbag을 CSV로 변환한다. 정상 입력 35개의 값과 순서가 전송 내용과 일치하는지, 재개 → 닫기 → 열기 → 정지 → 재개 순서가 맞는지, 재개 키를 뗀 뒤에만 다시 조종이 시작됐는지 확인한다.
4. 콘솔에서 손 입력만 다시 재생한다. [기록 비교기](../recorder/compare.py)로 입력 35개와 원본 이벤트 5개의 순서, 종류, 정지 사유가 일치하는지 검사한다. 재생이 끝난 뒤 입력 유실로 정지가 추가되면 따로 표시한다.
5. [비교 결과 JSON](../docs/experiments.md#원본과-재시험-비교)에서 `paired_stops`가 1인지 확인한다. `paired_median_ms`는 양쪽에서 확인한 공통 정지 한 건의 시간이다. 물리 시뮬레이션 실행마다 조금씩 달라진다.

기본 실행은 기록을 컨테이너의 임시 폴더에만 쓴다. 이 검사는 카메라 인식, Windows와의 UDP 통신, 브라우저 화면, Unreal 렌더링을 다루지 않는다.

### 간헐적인 실패 재현

같은 환경에서 여러 번 검사할 때는 아래 명령을 사용한다.

```bash
./scripts/check-sim.sh --repeat 3 --save-failures
```

실행마다 독립된 컨테이너를 만든다. 한 번이라도 실패하면 뒤의 검사가 통과해도 종료 코드는 0이 아니다. Docker 실행 오류나 강제 중단은 즉시 중지한다. 기본 명령은 한 번만 검사하고 파일을 저장하지 않는다.

`--save-failures`는 Git에서 제외한 `log/sim-*/` 안에 실패한 회차별로 `run-N.zip`을 만든다. `failure.txt`와 해당 시험에서 생성된 `trial`, `trial_replay`의 `events.csv`, `states.csv`, `hand.csv`, `joint_trace.csv`만 보관한다. 기록 이전에 실패하면 일부 CSV가 없을 수 있다. 컨테이너가 강제 종료되면 ZIP이 남지 않을 수 있다.

관절 기록에 공백이 있으면 `joint_trace.csv`의 시각과 `state_row`를 확인한다. 한 행은 rosbag에서 읽은 관절 메시지 한 건이다. `state_row`는 헤더를 제외한 `states.csv`의 대응 행이며, 좌표 변환(TF)을 찾을 수 없었던 메시지에는 빈칸이 남는다. 원본 시각에도 같은 공백이 있으면 변환 전부터 샘플이 비었던 것이다. 이 자료만으로 발행 단계와 기록 단계 중 어디에서 누락됐는지까지 구별할 수는 없다.

실패한 ZIP을 새 폴더에 푼 후 아래 명령에서 `case`를 그 폴더로 바꾼다. 첫 명령은 원본의 관절 상태와 이벤트만 있으면 실행할 수 있다. 두 번째 명령은 원본과 재시험 양쪽에 세 CSV가 모두 있을 때 실행한다.

```bash
python3 recorder/measure_stop.py case/trial
python3 -m recorder.compare case/trial case/trial_replay
```

[미확인 정지 진단](../docs/experiments.md#정지-시각이-비어-있을-때)에서 행 번호와 측정 구간의 의미를 확인할 수 있다.

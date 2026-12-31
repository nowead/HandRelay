# HandRelay

[English](README.en.md)

웹캠으로 가상 로봇팔을 조종하고, 제어 중 발생한 문제를 같은 손 입력으로 다시 시험하는 시스템입니다. 손이 가려지면 팔을 멈추고, 사용자가 재개할 때 새 손 위치를 기준으로 조종을 이어갑니다.

[설계와 구현 선택](docs/architecture.md) · [실행과 조작](docs/operation.md) · [실험 결과 재현](examples/README.md) · [기록과 재시험](docs/experiments.md) · [정지 미확인 진단](docs/experiments.md#정지-시각이-비어-있을-때) · [Unreal 재생](docs/unreal.md)

[![occlusion1에서 손을 놓쳐 팔이 멈춘 직후의 Unreal 재생 화면](docs/assets/occlusion1.png)](docs/assets/occlusion1.mp4)

[54초 시연 영상](docs/assets/occlusion1.mp4) · [재생용 데이터](examples/replay.zip) · [콘솔 화면](docs/assets/console.png)

웹캠으로 조종한 `occlusion1` 기록을 Unreal에서 재생했습니다. 19.682초에 마지막 유효 입력을 받았고, 19.901초에 명령을 중단했습니다. 관절이 정지 기준에 도달한 시각은 20.270초입니다. 28.672초에 다른 손 위치에서 재개한 뒤 48.236초에 집게를 열어 블록을 놓았습니다.

## 먼저 실행해 보기

저장소 루트에서 Python 3.8 이상으로 실행합니다. 필요한 데이터와 분석 코드가 저장소에 들어 있어 웹캠, ROS, Docker 없이 결과를 확인할 수 있습니다.

```bash
python3 recorder/report.py examples/trials.zip
python3 examples/compare_pinch.py
python3 -m unittest discover -v
```

[GitHub Actions 실행 결과](https://github.com/nowead/HandRelay/actions/workflows/ci.yml)에서 위 세 명령의 출력과 테스트별 결과를 확인할 수 있습니다. [자동 검사](.github/workflows/ci.yml)는 문서 링크, 공개 대상과 Python·셸·JavaScript 문법도 점검합니다. Git, Bash, Node.js가 있는 환경에서는 [같은 검사](examples/README.md#자동화-테스트)를 `./scripts/check.sh`로 실행할 수 있습니다. ROS·Gazebo 통합 검사와 Unreal 테스트는 로컬에서 실행합니다.

| 2026-12-16 시뮬레이션 기록 | 결과 |
|---|---|
| 손으로 블록을 집어 목표 구역에 놓기 | 5회 중 5회 성공, 그중 4회는 한 번에 운반 |
| 손 가려짐 후 다른 위치에서 조종 재개 | 3회 모두 재개 후 0.3초 동안 집게 변위 0.5mm 이하 |
| 8개 기록에서 관측한 정지 13건 | 마지막 유효 입력부터 정지까지 중앙값 **0.678초**, 범위 0.565~0.814초 |

집게 제어를 수정하기 전에 수집한 소규모 실험입니다. 시간은 Gazebo 시계를 기준으로 측정했고 웹캠 촬영부터 손 인식과 전송까지의 지연은 포함하지 않습니다. 실제 로봇에서의 정지 성능은 검증하지 않았습니다.

## 손을 모으고 있는데 집게가 열린 이유

두 번째 운반 실험인 `carry2`에서 블록을 두 번 떨어뜨렸습니다. 손가락을 모은 상태에서도 엄지와 검지 사이의 거리를 손 크기로 나눈 값(`pinch`)이 한두 프레임 동안 열림 기준인 0.5를 넘었습니다. 당시 제어기는 첫 프레임에 바로 열림 명령을 보냈습니다.

![carry2 실험에서 38.273초부터 두 프레임만 기준을 넘긴 신호는 무시하고, 39.279초부터 이어진 신호에는 39.345초에 열림 명령을 보내는 모습](docs/assets/carry2.svg)

같은 입력으로 [집게 판정기](teleop/pinch.py)를 다시 실행했습니다. 연속 프레임 수를 1, 2, 3으로 늘리면 열림 명령이 **8회 → 4회 → 3회**로 줄었습니다. 4~5프레임에서도 3회로 같아 가장 짧은 3프레임을 선택했습니다. 남은 세 번의 열림 판단에는 각각 66ms, 64ms, 79ms가 더 걸렸습니다.

[회귀 테스트](tests/test_pinch.py)는 기존 8개 명령의 시각과 변경 후 3개 명령의 시각을 검증합니다. 실제로 블록을 집었는지는 접촉 위치에 따라 달라져 [Gazebo 재시험 결과](docs/experiments.md#집게가-잘못-열리는-문제)를 따로 기록했습니다.

## 시스템 구성

```mermaid
flowchart LR
    A["웹캠 · MediaPipe"] -->|UDP| B["ROS 2 브리지"]
    B -->|/hand| C["손 제어 · 50 Hz"]
    C -->|속도 명령| D["MoveIt Servo"]
    D --> E["Gazebo · Panda"]
    C -->|집게 명령| E
    B --> F["rosbag · MCAP"]
    C -->|상태 전환| F
    E -->|관절 · TF · 블록| F
    F -.->|손 입력 재시험| C
    F --> G["CSV"]
    G --> H["Python 분석"]
    G --> I["Unreal Engine · C++"]
```

- **입력과 제어** — [Windows 추적기](tracker/hand_tracker.py)가 손 위치와 키 입력을 보내고 [브리지](teleop/hand_bridge.py)가 [입력 형식과 순번](teleop/protocol.py)을 검사합니다. [제어 상태 머신](teleop/control.py)은 손의 상대 이동량을 속도 명령으로 변환합니다.
- **정지와 재개** — 유효 입력이 0.2초 넘게 끊기거나 손 위치가 한 프레임에 화면 너비의 15%보다 크게 바뀌면 명령을 중단합니다. 다시 보이는 손을 기준점으로 쓰려면 `Space`를 새로 눌러야 합니다. [정지 판정](recorder/measure_stop.py)은 명령 중단과 실제 감속 완료를 구분합니다.
- **재시험과 재생** — [콘솔](console/service.py)은 저장한 손 입력만 현재 제어기에 다시 넣어 새 결과를 기록합니다. [원본과 재시험 비교](docs/experiments.md#원본과-재시험-비교)는 입력이 처음 달라진 행과 첫 이벤트 차이를 표시하고, 두 실행에서 짝이 맞는 정지만 골라 걸린 시간을 비교합니다. [Unreal 뷰어](unreal/HandRelayReplay/Source/HandRelayReplay)는 기록된 링크와 블록의 자세를 읽어 정지와 재개 시점을 보여줍니다.

입력이 늦게 도착해서 다음 타이머가 유실을 놓치는 경우와 조종을 재개할 때 로봇팔이 튀는 문제를 [설계 문서](docs/architecture.md#손-제어의-두-상태)와 [상태 전이 테스트](tests/test_control.py)에서 확인할 수 있습니다.

[기록 시작 조건을 바꾼 과정](docs/architecture.md#손-조종-기록의-시작-조건)도 같은 방식으로 검증했습니다. 처음에는 손 입력 35개 중 앞 4개가 빠졌고, 기록기 연결만 확인한 뒤에는 첫 두 이벤트가 빠지는 사례가 있었습니다. 발행자와 기록기 양쪽에서 연결을 확인한 버전은 독립된 통합 검사 5회에서 매번 입력 35개와 원본 이벤트 5개를 재현했습니다.

## 시뮬레이터 실행

| 목적 | 준비 환경 | 실행 방법 |
|---|---|---|
| 공개 기록 재생 | Windows, Unreal Engine 5.8, Visual Studio 2022 | [예제 압축 해제와 실행](docs/unreal.md#공개-예제로-시작하기) |
| 화면 없이 자동 운반·UDP 입력·기록·재시험 검증 | Docker, Bash, 로컬 시뮬레이션 이미지 | [이미지 빌드 후](examples/README.md#ros-통합-테스트) `./scripts/check-sim.sh` |
| 웹캠으로 조종하고 기록하기 | Windows, WSLg, Docker Compose, GPU, 웹캠 | [환경 준비 후](docs/operation.md#전체-시뮬레이션-환경) `./scripts/up.sh` |

예제에 사용한 원본 기록과 추출 방법은 [데이터 설명](examples/README.md#데이터-출처와-범위)에 정리했습니다.

자체 코드와 자료는 포트폴리오 검토용으로 제공합니다. [사용 범위와 외부 자료 출처](NOTICE.md)를 확인해 주세요. Panda 메시의 출처와 변환 내역은 [NOTICE](unreal/HandRelayReplay/Content/Panda/NOTICE.txt)와 [라이선스](unreal/HandRelayReplay/Content/Panda/LICENSE.txt)에 기록했습니다.

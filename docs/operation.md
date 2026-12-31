# 실행 환경과 조작법

[프로젝트 소개](../README.md) · [기록과 재시험](experiments.md) · [Unreal 재생](unreal.md)

아래 명령은 저장소 루트에서 실행한다. 실험 결과만 확인하려면 [Python 예제](../examples/README.md)를 사용한다.

## 전체 시뮬레이션 환경

Windows에서 손을 추적하고 WSL에서 Docker로 시뮬레이터를 실행하는 구성이다. Windows의 Python 3.10 이상과 `py.exe`, 웹캠, WSLg, Docker Compose가 필요하다. 현재 [Compose 설정](../compose.yaml)은 `/dev/dxg` 장치와 NVIDIA 어댑터를 지정한다. 화면 없이 물리 시뮬레이션을 시험하려면 [통합 테스트](../examples/README.md#ros-통합-테스트)를 사용한다.

손 조종, 키보드 이동, 자동 운반은 MoveIt Servo에 속도 명령을 보낸다. 홈 복귀는 관절 제어기에 목표 자세를 보내고, 집게는 별도의 액션 서버를 사용한다. 블록은 손가락과의 마찰로 집는다.

[Docker 빌드 대상](../.dockerignore)은 사용자 정의 ROS 메시지 패키지다. 실행할 때 저장소를 `/workspace`에 마운트한다. [Compose 설정](../compose.yaml)은 콘솔을 `127.0.0.1:8800`에 열고, Windows 추적기가 WSL 주소로 보내는 입력을 받기 위해 UDP 5005를 모든 인터페이스에 연다. 브리지는 패킷 형식과 순번을 검사하며 송신자를 인증하지 않는다. 신뢰할 수 있는 로컬 환경에서 실행한다.

| 항목 | 선택 | 이유 |
|---|---|---|
| 실행 방식 | Docker (`moveit/moveit2:jazzy-release` + Gazebo, `docker/Dockerfile`) | 호스트가 Ubuntu 20.04 라 최신 ROS 2 를 직접 설치할 수 없음 |
| ROS / MoveIt | ROS 2 Jazzy, moveit_servo 2.12.4 | 2029년까지 지원되는 LTS, 현행 Servo API |
| 물리 시뮬레이터 | Gazebo Harmonic + gz_ros2_control | 기존 제어기와 토픽을 그대로 쓴다 |
| 화면 | WSLg (X11 소켓 마운트), NVIDIA GPU | 별도 X 서버 없이 Gazebo 와 RViz 창이 Windows 에 뜸. GPU 없이 그리면 시뮬레이션이 느려짐 |
| 손 추적 | Windows 의 Python + MediaPipe, 결과는 UDP 로 전송 | WSL 에는 웹캠이 잡히지 않음 |

## 실행

WSL에서 `./scripts/up.sh`를 실행하면 Gazebo, RViz와 손 추적기 프로세스가 켜지고 브라우저에 콘솔이 열린다. 웹캠은 콘솔에서 손 제어 또는 웹캠을 켜야 작동한다.
그다음은 콘솔(http://localhost:8800)의 버튼으로 한다. 터미널은 닫아도 된다. 처음 한 번은 이미지를 만드느라 오래 걸린다.

```bash
./scripts/up.sh      # 켜기. 이미 켜져 있으면 그대로 둔다
./scripts/down.sh    # 모두 끄기
```

### 콘솔

![작업대 평면도와 재시험 비교를 표시한 콘솔 예시](assets/console.png)

화면 예시의 장치 상태는 모의 입력이며 비교 수치는 가상 손 입력으로 실행한 통합 테스트에서 가져왔다. 작업대는 로봇의 위에서 바라본 XY 평면이다. 한 칸은 10cm이고 파란 선은 최근 8초간 콘솔에서 관측한 집게 경로다. 높이는 Z 값을 확인한다. 기준 좌표계는 `panda_link0`이다.

기록이 많으면 목록에서 이름을 검색한다. 최근 재시험의 [입력 차이와 공통 정지 시간](experiments.md#원본과-재시험-비교)은 목록 위에서 비교한다. 프로그램 로그는 아래에서 펼칠 수 있다. 연결이 끊기면 상태를 다시 수신할 때까지 제어 버튼을 잠근다. 정지 요청은 계속 시도할 수 있으나 서버 연결이 끊기면 전달되지 않을 수 있다.

| 버튼 | 하는 일 |
|---|---|
| 시뮬레이터 다시 켜기 / 끄기 | 다시 켜면 로봇과 블록이 처음 상태에서 새로 시작한다. 둘 다 기록 중이면 기록을 끝내고, 끄면 손 제어도 꺼진다 |
| 손 제어 켜기 / 끄기 | 손 위치를 Servo 명령으로 바꾸는 노드와 웹캠을 함께 켜고 끈다 |
| 웹캠 켜기 / 끄기 | 웹캠만 켜고 끈다. 영상 창에서 `q` 를 눌러도 꺼진다 |
| 처음 자세로 | 팔을 초기 자세로 되돌린다. 특이점이나 관절 한계에서 멈췄을 때 쓴다. 켜져 있던 손 제어는 도착한 뒤 대기 상태로 다시 켜진다 |
| 집게 열기 / 닫기 | 손 제어 중에도 쓸 수 있다 |
| 블록 처음 자리로 | 블록을 처음 자리에 되돌린다. 블록이 목표 구역 안에 놓여 있으면 초록 점이 켜진다 |
| 집고 놓기 실행 | [집고 놓기](#집고-놓기) 참고 |
| 기록 시작 / 끝 | [기록](experiments.md#기록) 참고 |
| 재시험 | 기록 목록에 있다. [재시험](experiments.md#재시험) 참고 |
| 실험 실행 | 처음 자세 → 기록 시작 → 한 축 이동 → 기록 끝을 한 번에 한다 |
| 팔 멈추기 | 손 제어, 한 축 이동, 집고 놓기, 처음 자세로 가는 동작을 끈다. 집게는 그대로 둔다. 기록 중이면 1초 뒤 기록도 끝낸다. 시뮬레이터는 켜 둔다 |

- 손 제어, 한 축 실험, 집고 놓기는 같은 토픽으로 명령을 보내므로 동시에 켜지지 않는다.
- `teleop/`의 손 제어·브리지 코드(`hand_teleop.py`, `control.py`, `pinch.py`, `hand_bridge.py`, `protocol.py`, `recording_ready.py`)를 저장하면 켜져 있던 손 제어가 새 코드로 다시 켜지고 대기 상태가 된다. 기록 중이면 기록이 끝난 뒤에 켜진다.
- 콘솔 화면은 [마크업](../console/index.html), [스타일](../console/console.css), [브라우저 동작](../console/console.js)을 고친 뒤 새로 고침으로 반영한다.
- 손 추적기(`tracker/`), 공통 모듈(`sim/workcell.py`), 콘솔 서버(`console/`의 Python 파일)를 고쳤을 때는 `down.sh` 뒤에 `up.sh` 를 실행한다. `docker/` 나 `handrelay_msgs/` 를 고쳤을 때는 `up.sh` 만 실행하면 이미지를 다시 만든다.
- `curl -X POST localhost:8800/api/home`처럼 버튼과 같은 일을 터미널에서도 할 수 있다. 주소 목록은 [HTTP 요청 처리 코드](../console/web.py)에 있다.

터미널이 필요한 일은 다음과 같다.

```bash
./scripts/shell.sh      # ROS 명령을 칠 셸
./scripts/keyboard.sh   # 키보드로 조종. 콘솔의 손 제어를 끄고 쓴다
./scripts/tracker.sh    # 손 추적기만 직접 켜기 (--camera 1 로 다른 웹캠). 먼저 떠 있는 추적기가 없어야 한다
```

콘솔은 컨테이너의 주 프로세스인 `console/server.py` 와 화면 `console/index.html` 로 되어 있다.
[콘솔의 작업 관리 코드](../console/service.py)가 시뮬레이터, 손 제어, 기록 노드를 자식 프로세스로 켜고 끈다. Windows 에서 도는 손 추적기는
0.5초마다 콘솔에 상태를 알리면서 웹캠을 켤지 묻고, 콘솔이 5초 동안 답하지 않으면 스스로 끝난다.

### 손 조작

손이 움직인 만큼 손끝이 작업대와 나란한 평면에서 따라 움직인다. 로봇 뒤에 서서 로봇과 같은 방향을 본다고 생각하면 된다.

| 입력 | 로봇 (`panda_link0` 기준) |
|---|---|
| 손을 오른쪽 / 왼쪽으로 | 손끝 −y / +y (로봇의 오른쪽 / 왼쪽) |
| 손을 위 / 아래로 | 손끝 +x / −x (로봇의 앞 / 뒤) |
| `W` / `S` 를 누르고 있기 | 손끝 +z / −z (위 / 아래) |
| 엄지와 검지를 모으기 / 벌리기 | 집게 닫기 / 열기 |
| `Space` | 조종 시작, 멈춘 뒤 재개 |

블록을 옮기려면 손을 보이고 `Space` 를 누른다 → 집게를 블록 위로 옮긴다 → `S` 를 집게가 멈출 때까지 누른다 → 손가락을 모은다 → `W` 로 든다 →
목표 구역 위로 옮긴다 → `S` 를 멈출 때까지 누른다 → 손가락을 벌린다. 놓인 블록이 구역 안이면 콘솔에 초록 점이 켜진다.

- 키는 **웹캠 영상 창을 한 번 클릭해서** 앞에 둔 상태에서, 손이 보이는 동안만 듣는다. 한글 입력 상태여도 된다.
- `S` 를 계속 눌러도 블록을 집는 높이에서 멈춘다. 바닥을 누르면 팔이 휘면서 옆으로 밀리기 때문이다.
- 영상 창의 `pinch` 는 엄지 끝과 검지 끝 사이의 거리를 손 크기로 나눈 값이다. 0.3 보다 작아지면 닫고, 0.5 보다 큰 것이 3프레임 이어지면 연다. 그 밖에는 그대로 둔다.

#### 대기와 조종

손 제어는 **대기** 상태로 켜진다. 대기 중에는 손을 움직여도 팔이 움직이지 않고, 손이 보일 때 `Space` 를 눌러야 **조종** 상태가 된다.
그때의 손 위치가 새 기준점이므로 팔이 튀지 않는다. 다음 경우에는 스스로 대기로 돌아간다.

| 이유 | 조건 |
|---|---|
| `hand_lost` | 손이 `hand_timeout`(0.2초) 동안 보이지 않음 |
| `hand_jumped` | 손이 한 프레임 사이에 화면 너비의 15% 보다 멀리 옮겨짐. 다른 손을 잡은 것으로 본다 |

- [실험 기록](experiments.md#결과)에서 마지막으로 받아들인 손 입력부터 팔이 멈출 때까지 0.565~0.814초가 걸렸다. 손실 감지 이후에도 팔이 감속하는 시간이 포함된다.
- 손이 다시 보여도, `Space` 를 누르고 있던 채로 손이 나타나도 재개되지 않는다. 손이 보이는 상태에서 새로 눌러야 한다.
- 멈춰도 집게는 그대로 있다. 재개한 뒤에는 손가락을 한 번 모아야 집게가 다시 손가락을 따르므로, 손을 벌린 채 재개해도 블록을 떨어뜨리지 않는다.
- 손을 빼서 멈춘 뒤 다른 위치에서 재개하면 마우스를 들어 옮기듯 작업 범위를 옮길 수 있다.
- 상태는 영상 창 위쪽과 콘솔에 나온다. 바뀔 때마다 `/handrelay/events` 토픽에 시각과 이유가 나간다.

손 입력은 세 프로그램을 차례로 거친다. 메시지 형식은 `handrelay_msgs/msg/` 에 있다.

| 프로그램 | 하는 일 |
|---|---|
| `tracker/hand_tracker.py` (Windows) | 웹캠에서 손바닥 위치와 손가락 벌림을 읽어, 누른 키와 함께 UDP 5005 로 보낸다 |
| `teleop/hand_bridge.py` (컨테이너) | UDP 를 `/hand` 토픽으로 옮긴다. 추적기에는 손 제어의 상태를 답한다 |
| `teleop/hand_teleop.py` (컨테이너) | `/hand` 를 `/servo_node/delta_twist_cmds` 와 `/panda_hand_controller/gripper_cmd` 로 바꾼다 |

`tracker.sh` 는 처음 실행할 때 Windows 쪽에 가상환경(`%LOCALAPPDATA%\HandRelay\venv`)을 만들고 MediaPipe 를 설치한다.

손 제어의 ROS 파라미터는 `teleop/hand_teleop.py`에서 선언한다. 제어 기본값은 [ControlConfig](../teleop/control.py), 집게 임계값은 [PinchFilter](../teleop/pinch.py)에서 확인한다. [상태 전이와 시간 기준](architecture.md#손-제어의-두-상태)도 참고한다.

| 파라미터 | 기본값 | 뜻 |
|---|---|---|
| `gain` | 0.6 | 손이 화면 너비만큼 움직일 때 손끝이 가는 거리 (m) |
| `height_speed` | 0.08 | `W` / `S` 를 누르고 있을 때의 속도 (m/s) |
| `pinch_close` / `pinch_open` | 0.3 / 0.5 | `pinch` 가 이보다 작으면 닫고 / 큰 것이 이어지면 연다 |
| `kp` | 4.0 | 손을 따라잡는 빠르기 (1/s). 낮추면 부드럽고 느리다 |
| `max_speed` | 0.25 | 평면 안에서의 손끝 속도 상한 (m/s) |
| `hand_timeout` | 0.2 | 손이 이 시간 동안 안 보이면 멈춘다 (s). 줄이면 추적이 잠깐만 빠져도 멈춘다 |

### 키보드 조작

키 입력은 `keyboard.sh` 를 실행한 터미널에 포커스가 있어야 전달된다.
**먼저 `t` 또는 `j` 를 눌러 명령 종류를 골라야 움직인다.**

| 키 | 동작 |
|---|---|
| `t` | 트위스트(손끝 직선 이동) 모드 |
| `↑` `↓` | x 축 + / − |
| `→` `←` | y 축 + / − |
| `;` `.` | z 축 + / − |
| `w` / `e` | 명령 기준 좌표계를 바닥(`panda_link0`) / 손끝(`panda_link8`) 으로 전환 |
| `j` | 관절 조그 모드 |
| `1`~`7` | 해당 관절 회전, `r` 은 회전 방향 반전 |
| `Q` | 종료 (대문자) |

키를 누르고 있는 동안만 움직인다. 0.1초 넘게 명령이 끊기면 Servo가 정지 처리를 시작한다.

## 집고 놓기

콘솔의 "집고 놓기 실행" 은 팔을 처음 자세로 보낸 뒤 `sim/pick_place.py` 를 실행한다.
블록을 처음 자리에 놓고, 위에서 내려가 집고, 15 cm 들어, 목표 구역에 내려놓고 물러난다.
Gazebo가 알려 주는 블록 중심이 목표 구역(한 변 12cm) 안에 있고 바닥에 놓여 있으며, 물러난 시점과 1초 뒤 위치 차이가 1mm 이하면 성공으로 판정한다.

| 파일 | 내용 |
|---|---|
| `sim/cell.sdf` | 작업대: 바닥, 블록(5 cm, 0.1 kg), 목표 구역 |
| `sim/model.py` | MoveIt 의 Panda 모델에 질량, 관성, 손가락 충돌 모양을 더한다 |
| `sim/controllers.yaml` | 팔과 집게 제어기 |
| `sim/sim.launch.py` | Gazebo, Servo, RViz 를 함께 켠다 |
| `sim/gui.config` | Gazebo 화면 구성과 카메라 위치 |
| `sim/workcell.py` | 작업대 치수와 목표 구역 판정 기준 |
| `sim/pick_place.py` | 집고 놓는 순서와 판정 |

위치는 `panda_link0` 기준이다. 블록은 (0.50, +0.15), 목표 구역은 (0.50, −0.15) 에 있다.
블록의 마찰 계수는 `sim/cell.sdf` 의 `<mu>` 와 `<mu2>` 다. 고친 뒤 시뮬레이터를 다시 켠다.

### 시계

모든 노드는 Gazebo 의 시계(`/clock`)를 쓴다. 노드를 직접 실행할 때는 `--ros-args -p use_sim_time:=true` 를 붙인다.
빠뜨리면 명령에 컴퓨터 시각이 찍혀, Servo 가 명령이 끊긴 것을 알아채지 못하고 **팔이 계속 움직인다.**

## 터미널에서 확인하기

아래 명령은 모두 `./scripts/shell.sh` 로 연 셸 안에서 실행한다.

### 1. 입력 명령

```bash
ros2 topic echo /servo_node/delta_twist_cmds   # 트위스트 모드 입력
ros2 topic echo /servo_node/delta_joint_cmds   # 관절 조그 모드 입력
```

키를 누르는 동안에만 메시지가 흐른다. `twist.linear` 는 m/s, `twist.angular` 는 rad/s 다.
Servo 가 이 입력을 관절 명령으로 바꿔 내보내는 결과는
`ros2 topic echo /panda_arm_controller/joint_trajectory`, 감속·정지 사유는
`ros2 topic echo /servo_node/status` 로 본다.

### 2. 기준 좌표계

명령이 어느 좌표계 기준인지는 입력 메시지의 `header.frame_id` 에 적혀 있다.
그 좌표계가 실제로 어디를 향하는지는 TF 로 확인한다.

```bash
ros2 run tf2_ros tf2_echo panda_link0 panda_link8
```

`Translation` 은 바닥 좌표계에서 본 손끝 위치(m), `Rotation` 은 손끝 좌표계가 바닥 좌표계에 대해
얼마나 돌아가 있는지다. 행렬 출력의 각 **열** 이 손끝 x, y, z 축이 바닥 좌표계에서 가리키는 방향이다.

- `panda_link0` : 로봇 바닥. 움직이지 않는다.
- `panda_link8` : 손끝 플랜지. 키보드 `e` 모드의 기준.
- `panda_hand` : 집게 몸체. 위치는 `panda_link8` 과 같고 z 축으로 45° 돌아가 있다.

### 3. 관절 상태

```bash
ros2 topic echo /joint_states --once
```

`name` 과 `position` 의 순서가 대응한다. 손가락 관절 2개가 먼저 나오고 `panda_joint1`~`7` 이 뒤따른다.
단위는 rad (손가락은 m).

## 한 축 이동 실험

콘솔의 "한 축 실험" 에서 축, 기준 좌표계, 속도, 시간을 고르고 "실험 실행" 을 누른다. 손 제어와 `keyboard.sh` 는 꺼 둔다.
기록은 `records/y_plus` 처럼 축과 방향으로 이름이 붙고, 같은 이름이 있으면 번호가 붙는다.
기록 없이 명령만 보내려면 다음과 같이 한다.

```bash
./scripts/shell.sh python3 teleop/axis_move.py z 0.1 --ros-args -p use_sim_time:=true   # panda_link0 의 +z 로 0.1 m/s, 2초
./scripts/shell.sh python3 teleop/axis_move.py z -0.1 --ros-args -p use_sim_time:=true  # 속도의 부호를 바꾸면 반대 방향
./scripts/shell.sh python3 teleop/axis_move.py x 0.1 --frame panda_link8 --seconds 1 --ros-args -p use_sim_time:=true
```

`teleop/axis_move.py` 가 Servo 를 트위스트 입력 모드로 바꾼 뒤 `TwistStamped` 를 50 Hz 로 보내고,
시간이 지나면 보내기를 멈춘다. 같은 일을 ROS 명령만으로 하려면 셸 안에서 다음을 실행한다.

```bash
# Servo 를 트위스트 입력 모드로 전환 (0=관절 조그, 1=트위스트, 2=자세)
ros2 service call /servo_node/switch_command_type moveit_msgs/srv/ServoCommandType "{command_type: 1}"

ros2 topic pub --use-sim-time -r 50 -t 100 /servo_node/delta_twist_cmds geometry_msgs/msg/TwistStamped \
  "{header: {stamp: now, frame_id: panda_link0}, twist: {linear: {z: 0.1}}}"
```

- `stamp: now` 와 `--use-sim-time` 은 필수다. 0.1초보다 오래된 명령은 Servo 가 버린다.
- 속도 단위는 m/s 다 (`command_in_type: speed_units`).

실행하기 전에 집게가 어느 방향으로 얼마나 갈지 적어 두고, 실행한 뒤 기록 목록의 "집게 변화" 와 비교한다.
실험은 항상 초기 자세에서 시작한다.

| 실험 | 축, 속도, 기준 | 예측 |
|---|---|---|
| A | z, 0.1 m/s, 바닥 | |
| B | z, 0.1 m/s, 손끝 | |
| C | x, 0.1 m/s, 손끝 | |

<details>
<summary>초기 자세에서 실측한 결과 (예측한 뒤에 열어 보기)</summary>

초기 집게 위치는 (0.307, 0.000, 0.590).

- A: z 가 0.590 → 0.796. 위로 약 0.2 m.
- B: z 가 0.590 → 0.383. 아래로 약 0.2 m. 초기 자세에서 손끝 z 축은 아래를 향하므로 같은 `+z` 가 반대로 움직인다.
- C: (x, y) 가 (+0.147, −0.147) 변화. 손끝 x 축이 바닥 좌표계에서 대각선 방향이기 때문이다.

</details>

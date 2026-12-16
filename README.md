# HandRelay

웹캠 손 추적으로 가상 로봇팔을 조종해 블록을 옮기고, 손 추적이 끊기는 상황을 재현하는 프로젝트.

## 현재 단계: 손으로 블록을 집어 옮기기

Gazebo 안의 Panda 로봇팔을 손, 키보드, 정해진 명령으로 움직인다. 입력은 모두 MoveIt Servo 를 거친다.
블록은 집게 손가락의 마찰로 집는다. 정해진 순서로 집어 놓을 수도 있고, 웹캠 앞의 손으로 집어 놓을 수도 있다.

| 항목 | 선택 | 이유 |
|---|---|---|
| 실행 방식 | Docker (`moveit/moveit2:jazzy-release` + Gazebo, `docker/Dockerfile`) | 호스트가 Ubuntu 20.04 라 최신 ROS 2 를 직접 설치할 수 없음 |
| ROS / MoveIt | ROS 2 Jazzy, moveit_servo 2.12.4 | 2029년까지 지원되는 LTS, 현행 Servo API |
| 물리 시뮬레이터 | Gazebo Harmonic + gz_ros2_control | 기존 제어기와 토픽을 그대로 쓴다 |
| 화면 | WSLg (X11 소켓 마운트), NVIDIA GPU | 별도 X 서버 없이 Gazebo 와 RViz 창이 Windows 에 뜸. GPU 없이 그리면 시뮬레이션이 느려짐 |
| 손 추적 | Windows 의 Python + MediaPipe, 결과는 UDP 로 전송 | WSL 에는 웹캠이 잡히지 않음 |

## 실행

저장소 루트(WSL)에서 한 번 실행하면 시뮬레이터(Gazebo 와 RViz 창)와 손 추적기가 켜지고 브라우저에 콘솔이 열린다.
그다음은 콘솔(http://localhost:8800)의 버튼으로 한다. 터미널은 닫아도 된다. 처음 한 번은 이미지를 만드느라 오래 걸린다.

```bash
./scripts/up.sh      # 켜기. 이미 켜져 있으면 그대로 둔다
./scripts/down.sh    # 모두 끄기
```

### 콘솔

| 버튼 | 하는 일 |
|---|---|
| 시뮬레이터 다시 켜기 / 끄기 | 다시 켜면 로봇과 블록이 처음 상태에서 새로 시작한다. 둘 다 기록 중이면 기록을 끝내고, 끄면 손 제어도 꺼진다 |
| 손 제어 켜기 / 끄기 | 손 위치를 Servo 명령으로 바꾸는 노드와 웹캠을 함께 켜고 끈다 |
| 웹캠 켜기 / 끄기 | 웹캠만 켜고 끈다. 영상 창에서 `q` 를 눌러도 꺼진다 |
| 처음 자세로 | 팔을 초기 자세로 되돌린다. 특이점이나 관절 한계에서 멈췄을 때 쓴다. 켜져 있던 손 제어는 도착한 뒤 대기 상태로 다시 켜진다 |
| 집게 열기 / 닫기 | 손 제어 중에도 쓸 수 있다 |
| 블록 처음 자리로 | 블록을 처음 자리에 되돌린다. 블록이 목표 구역 안에 놓여 있으면 초록 점이 켜진다 |
| 집고 놓기 실행 | [집고 놓기](#집고-놓기) 참고 |
| 기록 시작 / 끝 | [기록](#기록) 참고 |
| 재시험 | 기록 목록에 있다. [재시험](#재시험) 참고 |
| 실험 실행 | 처음 자세 → 기록 시작 → 한 축 이동 → 기록 끝을 한 번에 한다 |
| 팔 멈추기 | 손 제어, 한 축 이동, 집고 놓기, 처음 자세로 가는 동작을 끈다. 집게는 그대로 둔다. 기록 중이면 1초 뒤 기록도 끝낸다. 시뮬레이터는 켜 둔다 |

- 손 제어, 한 축 실험, 집고 놓기는 같은 토픽으로 명령을 보내므로 동시에 켜지지 않는다.
- `teleop/hand_teleop.py` 를 저장하면 켜져 있던 손 제어가 새 코드로 다시 켜지고 대기 상태가 된다. 기록 중이면 기록이 끝난 뒤에 켜진다.
- 손 추적기(`tracker/`)나 콘솔 서버(`console/server.py`)를 고쳤을 때는 `down.sh` 뒤에 `up.sh` 를 실행한다. `docker/` 나 `handrelay_msgs/` 를 고쳤을 때는 `up.sh` 만 실행하면 이미지를 다시 만든다.
- 버튼과 같은 일을 터미널에서도 할 수 있다: `curl -X POST localhost:8800/api/home`. 주소 목록은 `console/server.py` 맨 위에 있다.

터미널이 필요한 일은 다음과 같다.

```bash
./scripts/shell.sh      # ROS 명령을 칠 셸
./scripts/keyboard.sh   # 키보드로 조종. 콘솔의 손 제어를 끄고 쓴다
./scripts/tracker.sh    # 손 추적기만 직접 켜기 (--camera 1 로 다른 웹캠). 먼저 떠 있는 추적기가 없어야 한다
```

콘솔은 컨테이너의 주 프로세스인 `console/server.py` 와 화면 `console/index.html` 로 되어 있다.
서버가 시뮬레이터, 손 제어, 기록 노드를 자식 프로세스로 켜고 끈다. Windows 에서 도는 손 추적기는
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

블록 옮기기: 손을 보이고 `Space` 를 누른다 → 집게를 블록 위로 옮긴다 → `S` 를 집게가 멈출 때까지 누른다 → 손가락을 모은다 → `W` 로 든다 →
목표 구역 위로 옮긴다 → `S` 를 멈출 때까지 누른다 → 손가락을 벌린다. 놓인 블록이 구역 안이면 콘솔에 초록 점이 켜진다.

- 키는 **웹캠 영상 창을 한 번 클릭해서** 앞에 둔 상태에서, 손이 보이는 동안만 듣는다. 한글 입력 상태여도 된다.
- `S` 를 계속 눌러도 블록을 집는 높이에서 멈춘다. 바닥을 누르면 팔이 휘면서 옆으로 밀리기 때문이다.
- 영상 창의 `pinch` 는 엄지 끝과 검지 끝 사이의 거리를 손 크기로 나눈 값이다. 0.3 보다 작아지면 닫고 0.5 보다 커지면 연다. 그 사이에서는 그대로 둔다.

#### 대기와 조종

손 제어는 **대기** 상태로 켜진다. 대기 중에는 손을 움직여도 팔이 움직이지 않고, 손이 보일 때 `Space` 를 눌러야 **조종** 상태가 된다.
그때의 손 위치가 새 기준점이므로 팔이 튀지 않는다. 다음 경우에는 스스로 대기로 돌아간다.

| 이유 | 조건 |
|---|---|
| `hand_lost` | 손이 `hand_timeout`(0.2초) 동안 보이지 않음 |
| `hand_jumped` | 손이 한 프레임 사이에 화면 너비의 15% 보다 멀리 옮겨짐. 다른 손을 잡은 것으로 본다 |

- 손을 놓친 뒤 완전히 멈출 때까지 0.6 ~ 0.8초 걸린다: 손을 놓쳤다고 판단하기까지 0.2초, 명령이 끊긴 뒤 팔이 서기까지 0.4 ~ 0.6초.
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

감도는 `teleop/hand_teleop.py` 의 파라미터 기본값을 고쳐 저장하면 바로 바뀐다.

| 파라미터 | 기본값 | 뜻 |
|---|---|---|
| `gain` | 0.6 | 손이 화면 너비만큼 움직일 때 손끝이 가는 거리 (m) |
| `height_speed` | 0.08 | `W` / `S` 를 누르고 있을 때의 속도 (m/s) |
| `pinch_close` / `pinch_open` | 0.3 / 0.5 | `pinch` 가 이보다 작으면 닫고 / 크면 연다 |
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

키를 누르고 있는 동안만 움직인다. 0.1초 넘게 명령이 끊기면 Servo 가 팔을 세운다.

## 집고 놓기

콘솔의 "집고 놓기 실행" 은 팔을 처음 자세로 보낸 뒤 `sim/pick_place.py` 를 실행한다.
블록을 처음 자리에 놓고, 위에서 내려가 집고, 15 cm 들어, 목표 구역에 내려놓고 물러난다.
Gazebo 가 알려 주는 블록 위치로 판정한다: 블록 중심이 목표 구역(한 변 12 cm) 안에 있고 1초 동안 움직이지 않으면 성공이다.

| 파일 | 내용 |
|---|---|
| `sim/cell.sdf` | 작업대: 바닥, 블록(5 cm, 0.1 kg), 목표 구역 |
| `sim/model.py` | MoveIt 의 Panda 모델에 질량, 관성, 손가락 충돌 모양을 더한다 |
| `sim/controllers.yaml` | 팔과 집게 제어기 |
| `sim/sim.launch.py` | Gazebo, Servo, RViz 를 함께 켠다 |
| `sim/gui.config` | Gazebo 화면 구성과 카메라 위치 |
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

## 실습: 집게를 한 축으로 직접 움직이기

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

**순서**: 실행하기 전에 집게가 어느 방향으로 얼마나 갈지 적어 두고, 실행한 뒤 기록 목록의 "집게 변화" 와 비교한다.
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

## 기록

콘솔에서 이름을 적고 "기록 시작" 을 누른다. "● 기록 중" 이 나온 뒤에 움직이고 "기록 끝" 을 누르면 `records/<이름>/` 에 남는다.
이름을 비우면 현재 시각이 폴더 이름이 된다. 이미 있는 이름에는 덮어쓰지 않는다. `records/` 는 git 에 올리지 않는다.

원본은 `bag/` 안의 rosbag (mcap) 이다. 기록을 끝낼 때 콘솔이 `recorder/export.py` 로 CSV 를 뽑는다.

| 파일 | 한 줄 | 열 (`stamp, t` 다음) |
|---|---|---|
| `states.csv` | 관절 상태 하나 (`/joint_states`, 100 Hz) 와 같은 시각의 집게 자세 (TF) | `x, y, z, qx, qy, qz, qw, <관절 위치>, <관절 속도 _vel>` |
| `commands.csv` | Servo 가 받은 트위스트 명령 (`/servo_node/delta_twist_cmds`) | `frame_id, vx, vy, vz, wx, wy, wz` |
| `hand.csv` | 손 입력 (`/hand`) | `visible, x, y, pinch, height, space` |
| `events.csv` | 손 제어의 사건 (`/handrelay/events`) | `type, reason, last_input_t` |
| `block.csv` | 블록 자세 (`/model/block/pose`) | `x, y, z, qx, qy, qz, qw` |
| `links.csv` | 팔의 움직이는 부품 10개의 자세 (TF). `states.csv` 와 줄이 하나씩 짝을 이룬다 | `<부품>_x, …, <부품>_qw` |
| `stops.csv` | 정지 하나. [정지 시각 재기](#정지-시각-재기) 의 세 시각이고 `t` 가 정지 요청이다 | `reason, last_input_t, stopped_t` |

- `stamp` 는 Gazebo 가 켜진 뒤 흐른 시간(초)이고 `t` 는 첫 관절 상태부터 흐른 시간(초)이다. 모든 파일의 시간 기준이 같아서 손 입력, 명령, 움직임의 시점을 바로 비교할 수 있다.
- 손 입력의 시각은 손 다리 노드에 **도착한 순간**이다. 웹캠이 찍은 뒤 도착할 때까지의 지연은 들어 있지 않다.
- 사건은 `resume`, `stop`(이유: `hand_lost`, `hand_jumped`), `close`, `open` 이다.
- 집게 자세는 `panda_link0` 에서 본 `panda_hand` 다. 위치는 m, 자세는 쿼터니언. 오른손 좌표계이고 x 앞, y 왼쪽, z 위.
- 관절은 rad 와 rad/s (손가락은 m 와 m/s), 속도 명령은 m/s 와 rad/s.
- 다른 좌표계의 위치를 뽑으려면 `./scripts/shell.sh python3 recorder/export.py records/이름 --frame panda_link8`
- CSV 는 `bag/` 에서 언제든 다시 만들 수 있다: `./scripts/shell.sh python3 recorder/export.py records/이름`

## 정지 시각 재기

```bash
python3 recorder/measure_stop.py records/run1
```

정지마다 세 시각을 첫 재개부터 흐른 시간(초)으로 보여 준다. 콘솔의 기록 목록에도 정지 요청 시각과 걸린 시간이 나온다.

| 시각 | 읽는 곳 |
|---|---|
| 마지막 입력: 손 제어가 마지막으로 따라간 손 입력을 받은 순간 | `events.csv` |
| 정지 요청: 손 제어가 명령을 끊은 순간 | `events.csv` |
| 실제 정지: 모든 관절의 속도가 `STOP_SPEED` 아래로 내려가 0.5초 동안 그대로인 첫 순간 | `states.csv` |

`STOP_SPEED` 는 `recorder/measure_stop.py` 에 있고 지금은 0.01 rad/s 다. 작게 잡을수록 정지가 늦은 것으로 나온다.

## 재시험

기록 목록에서 정지가 들어 있는 기록의 "재시험" 을 누르면, 팔과 블록을 그 기록이 시작될 때의 자리로 돌려놓고 저장된 `/hand` 만 다시 튼다.
명령과 움직임은 지금의 `teleop/hand_teleop.py` 와 시뮬레이터가 새로 만들고, 그 결과가 `<이름>_replay` 로 기록된다.
제어 코드나 `hand_timeout` 같은 값을 바꾼 뒤 같은 손 입력에 어떻게 반응하는지 비교할 때 쓴다.

```bash
python3 recorder/measure_stop.py records/run1 records/run1_replay
```

- 기록하는 동안 "처음 자세로" 를 누르지 않는다. 재시험은 손 입력만 다시 틀기 때문에, 그 뒤로는 집게가 원래와 다른 자리에서 움직인다.
- 대기 상태에서, 블록을 들지 않은 채 기록을 시작해야 한다. 재개(Space)부터 들어 있어야 다시 틀 수 있다.
- 손 제어를 꺼야 실행할 수 있다. 웹캠 입력과 섞이지 않게 하기 위해서다.
- 조종하던 중에 기록이 끝났으면, 다시 틀 때 입력이 끊기면서 정지가 하나 더 생긴다.
- 입력은 실제 시간에 맞춰 다시 튼다. 시뮬레이션이 실제보다 느려지면 정지 시각이 그만큼 어긋난다.

## 반복 시험

손으로 블록을 5번 옮기고 손을 3번 가린 기록에서, 성공 횟수와 정지에 걸린 시간을 뽑는다.

1. 손 제어를 켠다. 시도마다 먼저 "집게 열기", "처음 자세로", "블록 처음 자리로" 를 차례로 누르고, 손 제어가 대기로 돌아올 때까지 기다린다.
2. 이름을 적고 "기록 시작" 을 누른다. "● 기록 중" 이 나오면 영상 창을 클릭하고 `Space` 로 조종을 시작한다.
   - `carry1` ~ `carry5`: 블록을 목표 구역에 놓고 집게를 위로 뺀 뒤, 2초쯤 기다렸다가 "기록 끝" 을 누른다. 실패해도 지우지 않는다.
   - `occlusion1` ~ `occlusion3`: 손을 움직이던 중에 가린다. 화면의 다른 쪽에 손을 다시 보이고 2초쯤 기다린 뒤 `Space` 로 재개해 조금 더 움직이고, "기록 끝" 을 누른다.
3. 기록하는 동안에는 "처음 자세로" 와 "블록 처음 자리로" 를 누르지 않는다. 그 이동까지 결과에 들어간다.

```bash
./scripts/shell.sh python3 recorder/report.py
```

| 항목 | 뜻 |
|---|---|
| 성공 | [집고 놓기](#집고-놓기) 와 같은 기준. 놓은 뒤 블록 중심이 목표 구역 안에 있고 마지막 1초 동안 움직이지 않는다 |
| 한 번에 옮긴 것 | 성공 가운데, 도중에 떨어뜨려 다시 집은 일이 없는 것 |
| 0.22 + 0.46 = 0.68초 | 마지막 입력 → 정지 요청, 정지 요청 → 실제 정지, 합 |
| 대기 중 | 멈춘 뒤 재개할 때까지 집게가 벗어난 가장 먼 거리. 정지 판정이 0.01 rad/s 이므로 마저 멈추는 1 mm 미만이 남는다 |
| 손이 42% 옮겨져 재개, 집게 1.1 mm | 사라진 곳과 재개한 곳의 거리(화면 너비의 %)와, 재개 직후 0.3초 동안 집게가 움직인 거리. 손이 멀리 옮겨졌는데 집게가 거의 그대로면 새 기준점을 잡은 것이다 |

### 결과

2026-12-16 에 웹캠 앞의 손으로 기록했다.

| 블록 운반 | 결과 | 목표 중심과의 거리 | 들어 올린 횟수 |
|---|---|---|---|
| `carry1` | 성공 | 2.3 cm | 1 |
| `carry2` | 성공 | 2.5 cm | 3 (도중에 떨어뜨려 다시 집음) |
| `carry3` | 성공 | 0.6 cm | 1 |
| `carry4` | 성공 | 2.3 cm | 1 |
| `carry5` | 성공 | 2.2 cm | 1 |

5번 모두 목표 구역에 놓았고, 그중 4번은 한 번에 옮겼다.
`carry2` 에서는 손가락을 모으고 있는데도 `pinch` 가 한두 프레임 동안 `pinch_open`(0.5) 위로 튀어 집게가 열렸다.

| 손 가려짐 | 정지 이유 | 마지막 입력 → 정지 요청 | 정지 요청 → 실제 정지 | 합 | 대기 중 이동 | 손이 옮겨진 거리 | 재개 직후 이동 |
|---|---|---|---|---|---|---|---|
| `occlusion1` | `hand_lost` | 0.22초 | 0.37초 | 0.59초 | 0.4 mm | 화면 너비의 14% | 0.0 mm |
| `occlusion2` | `hand_jumped` | 0.18초 | 0.38초 | 0.57초 | 0.5 mm | 26% | 0.5 mm |
| `occlusion3` | `hand_lost` | 0.20초 | 0.42초 | 0.62초 | 0.5 mm | 28% | 0.3 mm |

- 세 번 모두 블록을 집고 들어 올리기 전에 손을 가렸고, 재개한 뒤 이어서 목표 구역에 놓았다.
- 손이 멀리 옮겨진 곳에서 재개해도 집게는 1 mm 미만으로 움직였다. 새 손 위치가 기준점이 된 것이다.
- 8개 기록에 있는 정지 13번을 모두 재면, 마지막 입력부터 완전히 멈출 때까지 0.57 ~ 0.81초(중앙값 0.68초)다.

## Unreal 재생

`unreal/HandRelayReplay` 는 기록의 CSV 를 읽어 팔과 블록의 움직임을 같은 빠르기로 다시 보여 주고, 정지·재개·집기·놓기를 시간축에 표시한다.
Windows 에 Unreal Engine 5.8 과 Visual Studio 2022 (C++ 게임 개발) 가 있어야 한다.

1. Windows 쪽 폴더에 저장소를 받는다. 빌드 결과가 수 GB 이므로 OneDrive 로 동기화되는 폴더는 피한다.
2. 기록이 WSL 에 있으면 `unreal/HandRelayReplay/Config/UserGame.ini` 를 만들어 위치를 적는다. 이 파일은 git 에 올리지 않는다.
   경로를 따옴표로 감싸야 한다. 없으면 `//` 뒤가 주석으로 처리된다. 파일이 없으면 저장소의 `records/` 를 읽는다.

   ```ini
   [/Script/HandRelayReplay.ReplayArm]
   RecordsDir="//wsl.localhost/<배포판>/home/<사용자>/HandRelay/records"
   ```

3. `HandRelayReplay.uproject` 를 열고(처음에는 빌드할지 물으면 예) Play 를 누른다. 가장 최근 기록부터 재생한다.

| 조작 | 동작 |
|---|---|
| `Space` | 재생 / 멈춤 |
| `←` `→` | 앞 / 뒤 사건의 시각으로 가서 멈춤 |
| 시간축을 누르거나 끌기 | 그 시각으로 가서 멈춤. 표시 가까이를 누르면 그 사건의 시각에 맞춘다 |
| `N` | 다음 기록 |
| `R` | 처음부터 다시 |
| 오른쪽 단추로 끌기, `W` `A` `S` `D` `Q` `E` | 카메라 이동 |

- 시간축의 초록은 조종, 회색은 대기다. 위쪽 표시는 재개와 정지의 세 시각, 아래쪽은 집기와 놓기다.
- 왼쪽 위에는 지금 보여 주는 `states.csv` 의 줄 번호와 집게 위치가 나온다. 그 줄의 `x, y, z` 와 바로 비교할 수 있다.
- 주황 선은 기록 전체에서 집게(`panda_hand`)가 지나간 길이다.
- `links.csv` 가 없는 기록은 집게 위치만 점으로 보여 준다. `bag/` 이 있으면 위의 `export.py` 로 만들 수 있다.

팔은 Unreal 에서 관절 각도로 계산하지 않고 `links.csv` 의 자세대로 부품을 놓는다. ROS 가 계산한 값을 그대로 쓰므로 어긋날 수 있는 곳이 좌표 변환뿐이다.
변환은 `ReplayTypes.h` 의 `RosToUnreal` 두 함수에서만 한다. 기록 파일의 값은 ROS 그대로다.

| | ROS (`panda_link0`) | Unreal |
|---|---|---|
| 단위 | m | cm |
| 축 | 오른손 좌표계. x 앞, y 왼쪽, z 위 | 왼손 좌표계. X 앞, Y 오른쪽, Z 위 |
| 위치 | (x, y, z) | (100x, −100y, 100z) |
| 자세 (쿼터니언) | (x, y, z, w) | (−x, y, −z, w) |

끊지 않고 끝까지 재생하면 기록의 길이와 실제로 걸린 시간을 로그(`LogReplay`)에 남긴다.

팔 메시(`Content/Panda`)는 Franka 의 [franka_ros](https://github.com/frankaemika/franka_ros) 에서 온 것이고 Apache License 2.0 을 따른다.

## 다음 단계

- 실제 손으로 감도(`gain`, `kp`)와 집는 기준(`pinch_close`, `pinch_open`) 맞추기

# HandRelay

웹캠 손 추적으로 가상 로봇팔을 조종해 블록을 옮기고, 손 추적이 끊기는 상황을 재현하는 프로젝트.

## 현재 단계: 손 또는 키보드로 로봇팔 움직이기

공식 MoveIt Servo 예제 `demo_ros_api.launch.py` 를 그대로 실행하고, 그 입력 토픽에 손 추적 결과를 보낸다.
Panda 로봇팔 + mock ros2_control 하드웨어 + RViz 구성이고, 물리 시뮬레이터는 아직 없다.

| 항목 | 선택 | 이유 |
|---|---|---|
| 실행 방식 | Docker (`moveit/moveit2:jazzy-release`) | 호스트가 Ubuntu 20.04 라 최신 ROS 2 를 직접 설치할 수 없음 |
| ROS / MoveIt | ROS 2 Jazzy, moveit_servo 2.12.4 | 2029년까지 지원되는 LTS, 현행 Servo API |
| 화면 | WSLg (X11 소켓 마운트) | 별도 X 서버 없이 RViz 창이 Windows 에 뜸 |
| 손 추적 | Windows 의 Python + MediaPipe, 결과는 UDP 로 전송 | WSL 에는 웹캠이 잡히지 않음 |

## 실행

터미널 여러 개를 쓴다. 모두 저장소 루트(WSL)에서 실행한다.

```bash
./scripts/sim.sh        # 터미널 1: 데모 실행 (RViz 창이 뜬다). 종료는 Ctrl-C
./scripts/shell.sh      # ROS 명령을 칠 셸

# 손으로 조종
./scripts/hand.sh       # 터미널 2: 손 위치를 Servo 명령으로 바꾸는 노드
./scripts/tracker.sh    # 터미널 3: 웹캠 손 추적기 (영상 창이 뜬다). 종료는 영상 창에서 q

# 키보드로 조종 (손 조종과 동시에 쓰지 않는다)
./scripts/keyboard.sh
```

- `./scripts/axis.sh` : 집게를 한 축으로 움직이는 명령을 보낸다. [실습](#실습-집게를-한-축으로-직접-움직이기) 참고.
- `./scripts/record.sh` : 명령과 관절 상태·집게 위치를 CSV 로 기록한다. [기록](#기록) 참고.
- `./scripts/home.sh` : 팔을 초기 자세로 되돌린다. 특이점이나 관절 한계에서 멈췄을 때 쓴다.
- `./scripts/stop.sh` : 컨테이너를 내린다.
- `sim.sh` 는 실행할 때마다 컨테이너를 새로 만들므로 다시 실행하면 항상 초기 자세에서 시작한다.

### 손 조작

손이 움직인 만큼 손끝이 따라 움직인다. 로봇 뒤에 서서 로봇과 같은 방향을 본다고 생각하면 된다.

| 손 | 손끝 (`panda_link0` 기준) |
|---|---|
| 오른쪽 / 왼쪽 | −y / +y |
| 위 / 아래 | +z / −z |
| 카메라 쪽으로 / 멀리 | +x / −x |

- 손이 화면에서 사라지면 노드가 명령을 멈추고, 0.1초 뒤 Servo 가 팔을 세운다. 손이 다시 보이면 그 자리에서 이어진다.
- 그래서 손을 화면 밖으로 뺐다가 다른 위치에서 다시 넣으면 마우스를 들어 옮기듯 작업 범위를 옮길 수 있다.
- 앞뒤 이동은 화면에 보이는 손 크기로 추정하므로 좌우·상하보다 부정확하다.

구성은 `tracker/hand_tracker.py` (Windows, 웹캠 → 손바닥 위치 → UDP 5005) 와
`teleop/hand_teleop.py` (컨테이너, UDP → `/servo_node/delta_twist_cmds`) 두 개다.
`tracker.sh` 는 처음 실행할 때 Windows 쪽에 가상환경(`%LOCALAPPDATA%\HandRelay\venv`)을 만들고 MediaPipe 를 설치한다.

감도는 노드 파라미터로 바꾼다.

```bash
./scripts/hand.sh --ros-args -p gain:=0.8 -p depth_gain:=0.0
```

| 파라미터 | 기본값 | 뜻 |
|---|---|---|
| `gain` | 0.6 | 손이 화면 너비만큼 움직일 때 손끝이 가는 거리 (m) |
| `depth_gain` | 0.3 | 손이 e 배 커 보일 때 손끝이 앞으로 가는 거리 (m). 0 이면 앞뒤 이동을 끈다 |
| `kp` | 4.0 | 손을 따라잡는 빠르기 (1/s). 낮추면 부드럽고 느리다 |
| `max_speed` | 0.25 | 손끝 속도 상한 (m/s) |
| `hand_timeout` | 0.2 | 이 시간 동안 손 소식이 없으면 놓친 것으로 본다 (s) |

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

키보드 노드 없이 명령을 직접 보낸다. `keyboard.sh` 와 `hand.sh` 는 꺼 둔다.

```bash
./scripts/axis.sh z 0.1                    # panda_link0 의 +z 로 0.1 m/s, 2초
./scripts/axis.sh z -0.1                   # 속도의 부호를 바꾸면 반대 방향
./scripts/axis.sh x 0.1 --frame panda_link8 --seconds 1
```

`teleop/axis_move.py` 가 Servo 를 트위스트 입력 모드로 바꾼 뒤 `TwistStamped` 를 50 Hz 로 보내고,
시간이 지나면 보내기를 멈춘다. 같은 일을 ROS 명령만으로 하려면 셸 안에서 다음을 실행한다.

```bash
# Servo 를 트위스트 입력 모드로 전환 (0=관절 조그, 1=트위스트, 2=자세)
ros2 service call /servo_node/switch_command_type moveit_msgs/srv/ServoCommandType "{command_type: 1}"

ros2 topic pub -r 50 -t 100 /servo_node/delta_twist_cmds geometry_msgs/msg/TwistStamped \
  "{header: {stamp: now, frame_id: panda_link0}, twist: {linear: {z: 0.1}}}"
```

- `stamp: now` 는 필수다. 0.1초보다 오래된 명령은 Servo 가 버린다.
- 속도 단위는 m/s 다 (`command_in_type: speed_units`).

**순서**: 보내기 전에 집게가 어느 방향으로 얼마나 갈지 적어 두고, `record.sh` 로 기록하면서 보낸 뒤
기록의 위치 변화와 비교한다. 실험 사이에는 `./scripts/home.sh` 로 초기 자세로 되돌린다.

| 실험 | 명령 | 예측 |
|---|---|---|
| A | `axis.sh z 0.1` | |
| B | `axis.sh z 0.1 --frame panda_link8` | |
| C | `axis.sh x 0.1 --frame panda_link8` | |

<details>
<summary>초기 자세에서 실측한 결과 (예측한 뒤에 열어 보기)</summary>

초기 집게 위치는 (0.307, 0.000, 0.590).

- A: z 가 0.590 → 0.796. 위로 약 0.2 m.
- B: z 가 0.590 → 0.383. 아래로 약 0.2 m. 초기 자세에서 손끝 z 축은 아래를 향하므로 같은 `+z` 가 반대로 움직인다.
- C: (x, y) 가 (+0.147, −0.147) 변화. 손끝 x 축이 바닥 좌표계에서 대각선 방향이기 때문이다.

</details>

## 기록

```bash
./scripts/record.sh z_plus     # records/z_plus/ 에 기록. 종료는 Ctrl-C
```

기록 노드(`recorder/recorder.py`)를 먼저 켜고 팔을 움직인 뒤 Ctrl-C 로 끝낸다. 끝낼 때 명령 수와 집게 위치의 변화를 출력한다.
이름을 생략하면 현재 시각이 폴더 이름이 된다. `records/` 는 git 에 올리지 않는다.

| 파일 | 한 줄 | 열 |
|---|---|---|
| `commands.csv` | Servo 가 받은 트위스트 명령 하나 (`/servo_node/delta_twist_cmds`) | `stamp, t, frame_id, vx, vy, vz, wx, wy, wz` |
| `states.csv` | 관절 상태 하나 (`/joint_states`, 100 Hz) 와 같은 시각의 집게 자세 (TF) | `stamp, t, x, y, z, qx, qy, qz, qw, <관절 이름들>` |

- `stamp` 는 메시지에 찍힌 시각(초, 1970년 기준)이고 `t` 는 기록을 시작한 뒤 흐른 시간(초)이다. 두 파일의 시간 기준이 같아서 명령과 움직임의 시점을 바로 비교할 수 있다.
- 집게 자세는 `panda_link0` 에서 본 `panda_hand` 다. 위치는 m, 자세는 쿼터니언. 오른손 좌표계이고 x 앞, y 왼쪽, z 위.
- 관절은 rad (손가락은 m), 속도는 m/s 와 rad/s.
- 다른 좌표계를 기록하려면 `./scripts/record.sh 이름 --ros-args -p ee_frame:=panda_link8`

## 다음 단계

- 실제 손으로 감도(`gain`, `depth_gain`, `kp`) 맞추기
- 집게 개폐: 이 데모는 `panda_hand_controller` 를 띄우지 않아 손가락이 움직이지 않는다
- 블록을 집으려면 물리 시뮬레이터가 필요하다
- 손 추적 끊김 재현: 입력이 끊겼을 때의 Servo 동작(`incoming_command_timeout`) 관찰

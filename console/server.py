#!/usr/bin/env python3
"""시뮬레이터, 손 제어, 기록을 켜고 끄고 지켜보는 콘솔 서버. 컨테이너의 주 프로세스로 돈다.

화면은 http://localhost:8800 (console/index.html). 화면의 버튼은 아래 주소로 POST 를 보낸다.
터미널에서도 같은 일을 할 수 있다: curl -X POST localhost:8800/api/home

  /api/sim/restart   시뮬레이터를 (다시) 켠다         /api/sim/stop     시뮬레이터를 끈다
  /api/hand/start    손 제어와 웹캠을 켠다            /api/hand/stop    둘 다 끈다
  /api/camera/start  웹캠만 켠다                      /api/camera/stop  웹캠만 끈다
  /api/record/start  기록 시작 {"name": "z_plus"}     /api/record/stop  기록 끝
  /api/replay        기록의 손 입력만 다시 틀어 손 제어를 다시 시험하고, 그 결과를 새로 기록한다 {"name": "run1"}
  /api/experiment    처음 자세 -> 기록 -> 한 축 이동 -> 기록 끝
                     {"axis": "y", "speed": 0.05, "seconds": 2, "frame": "panda_link0"}
  /api/pick          처음 자세 -> 블록을 집어 목표 구역에 놓고 성공을 판정한다 (sim/pick_place.py)
  /api/gripper/open  집게 열기                        /api/gripper/close  집게 닫기
  /api/block/reset   블록을 처음 자리로
  /api/home          처음 자세로                      /api/stop         팔을 멈추고 기록을 끝낸다
  /api/tracker       손 추적기(Windows)가 상태를 알리고 웹캠을 켤지 묻는다
GET /api/state 는 지금 상태, /api/events 는 상태의 연속(SSE), /api/log?name=hand 는 로그의 끝부분이다.
"""
import csv
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import rclpy
from builtin_interfaces.msg import Duration
from control_msgs.action import GripperCommand
from geometry_msgs.msg import PoseStamped
from handrelay_msgs.msg import ControlEvent
from moveit_msgs.msg import ServoStatus
from moveit_msgs.srv import ServoCommandType
from rclpy.action import ActionClient
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from ros_gz_interfaces.srv import SetEntityPose
from sensor_msgs.msg import JointState
from tf2_ros import Buffer, TransformException, TransformListener
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "sim"), str(ROOT / "recorder")]
from export import export  # noqa: E402
from measure_stop import measure  # noqa: E402
from pick_place import BLOCK, CLOSED, GRIP_FORCE, OPEN, block_request, in_goal  # noqa: E402

RECORDS = ROOT / "records"
HAND_FILE = ROOT / "teleop" / "hand_teleop.py"
PORT = 8800
SETTLE = 1.0  # 명령이 끊긴 뒤 이만큼 더 기록해서 팔이 멈추는 모습까지 남긴다 (s)

HOME = dict(zip([f"panda_joint{i}" for i in range(1, 8)], [0.0, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785]))
HOME_SECONDS = 3
# 명령에 찍는 시각은 Gazebo 의 시계를 따라야 한다. 컴퓨터 시계로 찍으면 Servo 가 명령이 끊긴 것을 알아채지 못한다.
SIM_TIME = ["--ros-args", "-p", "use_sim_time:=true"]
CHILD_ENV = {
    **os.environ,
    "PYTHONUNBUFFERED": "1",
    "RCUTILS_COLORIZED_OUTPUT": "0",
    "RCUTILS_CONSOLE_OUTPUT_FORMAT": "{time} [{severity}] {message}",
}


class Refused(Exception):
    """지금은 할 수 없는 요청. 이유를 화면에 보여 준다."""


class Cancelled(Exception):
    """'팔 멈추기' 로 중단됨."""


class Program:
    """켜고 끌 수 있는 프로그램 하나. 자식 프로세스까지 한 묶음으로 다룬다."""

    def __init__(self, name, command, long_running, ros_args=()):
        self.command = command
        self.ros_args = ros_args
        self.long_running = long_running  # 스스로 끝나면 안 되는 프로그램인가
        self.log = Path(f"/tmp/{name}.log")
        self.log.touch()
        self.proc = None
        self.since = None  # 켜진 시각 또는 스스로 끝난 시각

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, *args):
        self.stop()
        with open(self.log, "w") as log:
            self.proc = subprocess.Popen(
                [*self.command, *args, *self.ros_args], stdout=log, stderr=log, env=CHILD_ENV, start_new_session=True
            )
        self.since = time.time()

    def stop(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        # SIGINT 로 안 끝나거나 자식이 남아 있으면 강제로 끝낸다.
        for sig in (signal.SIGINT, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
                proc.wait(timeout=15)
            except ProcessLookupError:
                return
            except subprocess.TimeoutExpired:
                pass

    def state(self):
        if self.proc is None:
            return {"status": "off"}
        code = self.proc.poll()
        if code is None:
            return {"status": "on", "since": self.since}
        if code == 0 and not self.long_running:
            return {"status": "off"}
        return {"status": "failed", "code": code}

    def tail(self):
        with open(self.log, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 8000))
            return "\n".join(f.read().decode(errors="replace").splitlines()[-40:])


class Console(Node):
    def __init__(self):
        super().__init__("console")
        self.sim = Program("sim", ["ros2", "launch", str(ROOT / "sim" / "sim.launch.py")], True)
        self.bridge = Program("bridge", ["python3", str(ROOT / "teleop" / "hand_bridge.py")], True, SIM_TIME)
        self.hand = Program("hand", ["python3", str(HAND_FILE)], True, SIM_TIME)
        self.recorder = Program("record", ["python3", str(ROOT / "recorder" / "recorder.py")], False, SIM_TIME)
        self.player = Program("player", ["ros2", "bag", "play", "--disable-keyboard-controls", "--delay", "3"], False)
        self.axis = Program("axis", ["python3", str(ROOT / "teleop" / "axis_move.py")], False, SIM_TIME)
        self.pick = Program("pick", ["python3", str(ROOT / "sim" / "pick_place.py")], False, SIM_TIME)
        self.programs = {
            "sim": self.sim, "bridge": self.bridge, "hand": self.hand, "record": self.recorder,
            "player": self.player, "axis": self.axis, "pick": self.pick,
        }

        self.lock = threading.Lock()  # 버튼 요청은 한 번에 하나씩 처리한다
        self.task = None  # 진행 중인 긴 작업의 이름
        self.task_thread = None
        self.cancel = threading.Event()
        self.error = None
        self.hand_wanted = False  # 사용자가 손 제어를 켜 두었는가. 오류로 죽어도 유지된다
        self.hand_event = None  # 손 제어의 마지막 상태 변화: resume 또는 stop <이유>. 켜면 대기에서 시작한다
        self.hand_mtime = HAND_FILE.stat().st_mtime
        self.record_name = None
        self.record_cache = {}

        self.camera = False
        self.tracker = {}
        self.tracker_seen = 0.0

        self.joints = {}
        self.joints_seen = 0.0
        self.servo = None
        self.block = None
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.create_subscription(JointState, "/joint_states", self.on_joints, 10)
        self.create_subscription(ServoStatus, "/servo_node/status", self.on_servo, 10)
        self.create_subscription(PoseStamped, "/model/block/pose", self.on_block, 10)
        self.create_subscription(ControlEvent, "/handrelay/events", self.on_hand_event, 10)
        self.trajectory = self.create_publisher(JointTrajectory, "/panda_arm_controller/joint_trajectory", 10)
        self.servo_client = self.create_client(ServoCommandType, "/servo_node/switch_command_type")
        self.gripper_client = ActionClient(self, GripperCommand, "/panda_hand_controller/gripper_cmd")
        self.block_client = self.create_client(SetEntityPose, "/world/cell/set_pose")
        self.create_timer(1.0, self.watch_hand_file)
        self.sim.start()

    # ── ROS 에서 받는 것 ──────────────────────────────

    def on_joints(self, msg):
        self.joints = dict(zip(msg.name, msg.position))
        self.joints_seen = time.monotonic()

    def on_servo(self, msg):
        self.servo = {"code": msg.code, "message": msg.message}

    def on_block(self, msg):
        p = msg.pose.position
        self.block = [p.x, p.y, p.z]

    def on_hand_event(self, msg):
        if msg.type in ("resume", "stop"):
            self.hand_event = f"{msg.type} {msg.reason}".strip()

    def sim_ready(self):
        return (
            self.sim.running
            and time.monotonic() - self.joints_seen < 1.0
            and self.servo_client.service_is_ready()
            and self.gripper_client.server_is_ready()  # 제어기 가운데 마지막에 켜진다
        )

    def gripper(self):
        try:
            p = self.tf_buffer.lookup_transform("panda_link0", "panda_hand", Time()).transform.translation
        except TransformException:
            return None
        return [p.x, p.y, p.z]

    def watch_hand_file(self):
        """손 제어 코드가 저장되면 다시 켠다. 기록 중이거나 다른 작업 중이면 끝날 때까지 미룬다."""
        if not self.hand_changed() or self.recorder.running:
            return
        with self.lock:
            if not self.task:
                self.run_task("손 제어 다시 켜기", self.start_hand)

    def hand_changed(self):
        try:
            return self.hand_wanted and HAND_FILE.stat().st_mtime != self.hand_mtime
        except FileNotFoundError:  # 편집기가 파일을 바꿔 끼우는 순간
            return False

    # ── 긴 작업 ───────────────────────────────────────

    def run_task(self, name, work):
        """시간이 걸리는 일을 따로 돌린다. 한 번에 하나만 돈다."""
        if self.task:
            raise Refused(f"'{self.task}' 작업이 끝난 뒤에 할 수 있습니다.")

        def run():
            try:
                work()
            except Cancelled:
                pass
            except Exception as e:
                self.error = f"{name}: {e}"
                self.get_logger().error(self.error)
            finally:
                self.task = None

        self.cancel.clear()
        self.task = name
        self.task_thread = threading.Thread(target=run, daemon=True)
        self.task_thread.start()

    def wait(self, done, timeout, what):
        deadline = time.monotonic() + timeout
        while not done():
            if self.cancel.wait(0.05):
                raise Cancelled
            if time.monotonic() > deadline:
                raise TimeoutError(what)

    def start_hand(self):
        self.hand_mtime = HAND_FILE.stat().st_mtime
        self.hand_event = None
        self.bridge.start()
        self.hand.start()

    def stop_hand(self):
        self.hand.stop()
        self.bridge.stop()

    def move_joints(self, positions, seconds):
        msg = JointTrajectory(joint_names=list(positions))
        whole = int(seconds)
        msg.points = [
            JointTrajectoryPoint(
                positions=list(positions.values()),
                time_from_start=Duration(sec=whole, nanosec=int((seconds - whole) * 1e9)),
            )
        ]
        self.trajectory.publish(msg)

    def go_home(self):
        self.go_to(HOME)

    def go_to(self, target):
        self.move_joints(target, HOME_SECONDS)
        try:
            self.wait(
                lambda: all(abs(self.joints[name] - value) < 0.002 for name, value in target.items()),
                HOME_SECONDS + 3,
                "팔이 시작 자세에 도착하지 않았습니다.",
            )
        except Cancelled:
            self.move_joints({name: self.joints[name] for name in HOME}, 0.1)  # 지금 자세에서 선다
            raise

    def home_task(self):
        # 손 제어가 켜져 있으면 잠깐 껐다가 도착한 뒤 다시 켠다.
        self.stop_hand()
        self.go_home()
        if self.hand_wanted:
            self.start_hand()

    def restart_sim_task(self):
        self.stop_hand()
        self.stop_recorder()
        self.sim.stop()
        self.servo = None
        self.block = None
        self.tf_buffer.clear()  # 시뮬레이션 시계가 0 으로 돌아가므로, 남겨 두면 예전 자세가 더 새것으로 보인다
        self.sim.start()
        if self.hand_wanted:
            self.start_hand()  # Servo 가 뜰 때까지 스스로 기다린다

    def stop_sim_task(self):
        self.hand_off()
        self.stop_recorder()
        self.sim.stop()

    def experiment_task(self, name, args):
        try:
            self.go_home()
            self.start_recorder(name)
            self.wait(self.recorder_ready, 15, "기록이 시작되지 않았습니다.")
            self.axis.start(*args)
            self.wait(lambda: not self.axis.running, 30, "한 축 이동이 끝나지 않았습니다.")
            if self.axis.state()["status"] == "failed":
                raise RuntimeError("한 축 이동이 실패했습니다. 로그를 확인하세요.")
        finally:
            self.axis.stop()
            if self.recorder.running:
                time.sleep(SETTLE)
                self.stop_recorder()

    def replay_task(self, source, name):
        """기록이 시작될 때의 자세로 돌아가, 기록된 /hand 만 다시 튼다. 나머지는 지금의 코드와 시뮬레이터가 새로 만든다."""
        try:
            with open(source / "states.csv") as f:
                first = {key: float(value) for key, value in next(csv.DictReader(f)).items()}
            with open(source / "block.csv") as f:
                block = next(csv.DictReader(f))
            self.gripper_client.send_goal_async(gripper_goal(OPEN if first["panda_finger_joint1"] > 0.02 else CLOSED))
            self.go_home()
            self.block_client.call_async(block_request(*[float(block[axis]) for axis in "xyz"]))
            self.go_to({joint: first[joint] for joint in HOME})
            self.hand_event = None
            self.hand.start()
            self.wait(lambda: self.count_publishers("/handrelay/events"), 15, "손 제어가 켜지지 않았습니다.")
            self.start_recorder(name)
            self.wait(self.recorder_ready, 15, "기록이 시작되지 않았습니다.")
            self.player.start(str(source / "bag"), "--topics", "/hand")
            self.wait(lambda: not self.player.running, 600, "다시 틀기가 끝나지 않았습니다.")
            if self.player.state()["status"] == "failed":
                raise RuntimeError("기록을 다시 틀지 못했습니다. 로그를 확인하세요.")
            self.cancel.wait(SETTLE)
        finally:
            self.player.stop()
            self.hand.stop()
            self.stop_recorder()

    def pick_task(self):
        try:
            self.go_home()
            self.pick.start()
            self.wait(lambda: not self.pick.running, 60, "집고 놓기가 끝나지 않았습니다.")
            if self.pick.state()["status"] == "failed":
                raise RuntimeError(self.pick.tail().splitlines()[-1].split("실패: ", 1)[-1])
        finally:
            self.pick.stop()

    def start_recorder(self, name):
        self.record_name = name
        (RECORDS / name).mkdir(parents=True)
        self.recorder.start(str(RECORDS / name))

    def stop_recorder(self):
        if not self.recorder.running:
            return
        self.recorder.stop()
        folder = RECORDS / self.record_name
        if (folder / "bag").exists():
            export(folder)
        else:
            folder.rmdir()  # 쓰기 시작하기 전에 끝냈다

    def recorder_ready(self):
        """기록 노드는 모든 토픽이 들어온 다음에야 bag 폴더를 만들고 쓰기 시작한다."""
        return self.recorder.running and (RECORDS / self.record_name / "bag").exists()

    # ── 버튼 ──────────────────────────────────────────

    def need_sim(self):
        if not self.sim_ready():
            raise Refused("시뮬레이터가 아직 준비되지 않았습니다.")

    def need_hand_off(self):
        if self.hand_wanted:
            raise Refused("손 제어를 끈 뒤에 실행할 수 있습니다.")

    def need_idle(self):
        if self.task:
            raise Refused(f"'{self.task}' 작업이 끝난 뒤에 할 수 있습니다.")

    def api_sim_restart(self, body):
        self.run_task("시뮬레이터 다시 켜기", self.restart_sim_task)

    def api_sim_stop(self, body):
        self.run_task("시뮬레이터 끄기", self.stop_sim_task)

    def api_hand_start(self, body):
        self.need_idle()
        self.hand_wanted = True
        self.camera = True
        self.start_hand()

    def api_hand_stop(self, body):
        self.need_idle()
        self.hand_off()

    def hand_off(self):
        self.hand_wanted = False
        self.camera = False
        self.stop_hand()

    def api_camera_start(self, body):
        self.camera = True

    def api_camera_stop(self, body):
        self.camera = False

    def api_record_start(self, body):
        self.need_idle()
        self.need_sim()
        if self.recorder.running:
            raise Refused("이미 기록하고 있습니다.")
        name = str(body.get("name", "")).strip()
        if not re.fullmatch(r"[\w-]+", name):
            raise Refused("기록 이름에는 글자, 숫자, _, - 만 쓸 수 있습니다.")
        if (RECORDS / name).exists():
            raise Refused(f"'{name}' 기록이 이미 있습니다. 다른 이름을 쓰세요.")
        self.start_recorder(name)

    def api_record_stop(self, body):
        self.need_idle()
        self.stop_recorder()

    def api_experiment(self, body):
        self.need_idle()
        self.need_sim()
        self.need_hand_off()
        if self.recorder.running:
            raise Refused("기록을 끝낸 뒤에 실행할 수 있습니다.")
        axis, frame = body.get("axis"), body.get("frame", "panda_link0")
        try:
            speed, seconds = float(body.get("speed")), float(body.get("seconds"))
        except (TypeError, ValueError):
            raise Refused("속도와 시간은 숫자여야 합니다.")
        if axis not in ("x", "y", "z") or frame not in ("panda_link0", "panda_link8"):
            raise Refused("축이나 기준 좌표계가 잘못됐습니다.")
        if not (0 < abs(speed) <= 0.5 and 0 < seconds <= 10):
            raise Refused("속도는 0.5 m/s, 시간은 10초까지입니다.")
        base = f"{axis}_{'plus' if speed > 0 else 'minus'}" + ("_link8" if frame == "panda_link8" else "")
        name = unused_name(base)
        args = [axis, f"{speed:.4f}", "--seconds", f"{seconds:.3f}", "--frame", frame]
        self.run_task(f"한 축 실험 {name}", lambda: self.experiment_task(name, args))

    def api_replay(self, body):
        self.need_idle()
        self.need_sim()
        self.need_hand_off()
        if self.recorder.running:
            raise Refused("기록을 끝낸 뒤에 실행할 수 있습니다.")
        source = next((row["name"] for row in self.records() if row["name"] == body.get("name") and row["stops"]), None)
        if source is None:
            raise Refused("정지가 들어 있는 기록만 다시 시험할 수 있습니다.")
        name = unused_name(f"{source}_replay")
        self.run_task(f"재시험 {name}", lambda: self.replay_task(RECORDS / source, name))

    def api_pick(self, body):
        self.need_idle()
        self.need_sim()
        self.need_hand_off()
        self.run_task("집고 놓기", self.pick_task)

    def api_gripper_open(self, body):
        self.move_gripper(OPEN)

    def api_gripper_close(self, body):
        self.move_gripper(CLOSED)

    def move_gripper(self, position):
        self.need_idle()
        self.need_sim()
        self.gripper_client.send_goal_async(gripper_goal(position))

    def api_block_reset(self, body):
        self.need_idle()
        self.need_sim()
        self.block_client.call_async(block_request(*BLOCK))

    def api_home(self, body):
        self.need_sim()
        self.run_task("처음 자세로", self.home_task)

    def api_stop(self, body):
        self.cancel.set()
        self.hand_off()
        self.axis.stop()
        self.pick.stop()
        self.player.stop()
        if self.task:
            self.task_thread.join(timeout=20)
            self.hand_off()  # 중단되기 직전에 작업이 손 제어를 다시 켰을 수 있다
        if self.recorder.running:
            time.sleep(SETTLE)
            self.stop_recorder()

    def on_tracker(self, body):
        self.tracker = body
        self.tracker_seen = time.monotonic()
        if body.get("closed"):  # 영상 창을 닫았거나 웹캠을 열지 못했다
            self.camera = False
        return {"camera": self.camera}

    # ── 화면에 보낼 상태 ──────────────────────────────

    def state(self):
        ready = self.sim_ready()
        programs = {name: program.state() for name, program in self.programs.items()}
        if programs["sim"]["status"] == "on" and not ready:
            programs["sim"]["status"] = "starting"
        if programs["record"]["status"] == "on" and not self.recorder_ready():
            programs["record"]["status"] = "starting"
        return {
            "programs": programs,
            "task": self.task,
            "error": self.error,
            "hand_wanted": self.hand_wanted,
            "hand_event": self.hand_event,
            "hand_changed": self.hand_changed(),
            "camera": {
                "wanted": self.camera,
                "alive": time.monotonic() - self.tracker_seen < 2.0,
                **{key: self.tracker.get(key) for key in ("open", "hand", "fps", "error")},
            },
            "gripper": self.gripper() if ready else None,
            "fingers": 2 * self.joints["panda_finger_joint1"] if ready else None,
            "block": self.block if ready else None,
            "in_goal": bool(ready and self.block and in_goal(self.block)),
            "servo": self.servo if ready else None,
            "recording": self.record_name if self.recorder.running else None,
            "records": self.records(),
        }

    def records(self):
        """기록 폴더마다 길이, 명령 수, 집게 위치의 변화. 바뀌지 않은 파일은 다시 읽지 않는다."""
        rows = []
        for states in RECORDS.glob("*/states.csv"):
            name = states.parent.name
            if self.recorder.running and name == self.record_name:
                continue
            mtime = states.stat().st_mtime
            if self.record_cache.get(name, {}).get("time") != mtime:
                self.record_cache[name] = {"name": name, "time": mtime, **summarize(states.parent)}
            rows.append(self.record_cache[name])
        return sorted(rows, key=lambda row: -row["time"])


def gripper_goal(position):
    goal = GripperCommand.Goal()
    goal.command.position, goal.command.max_effort = position, GRIP_FORCE
    return goal


def unused_name(base):
    name, n = base, 2
    while (RECORDS / name).exists():
        name, n = f"{base}_{n}", n + 1
    return name


def summarize(folder):
    with open(folder / "commands.csv") as f:
        commands = sum(1 for _ in f) - 1
    with open(folder / "states.csv") as f:
        f.readline()
        first = last = f.readline()
        for last in f:
            pass
    if not first:
        return {"commands": commands, "seconds": 0.0, "change": None, "stops": None}
    a, b = ([float(value) for value in line.split(",")[1:5]] for line in (first, last))
    return {"commands": commands, "seconds": b[0] - a[0], "change": [q - p for p, q in zip(a[1:], b[1:])], "stops": measure(folder)}


class Handler(BaseHTTPRequestHandler):
    console = None

    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            self.reply(200, (ROOT / "console" / "index.html").read_bytes(), "text/html")
        elif url.path == "/api/state":
            self.reply(200, self.console.state())
        elif url.path == "/api/events":
            self.stream()
        elif url.path == "/api/log":
            program = self.console.programs.get(parse_qs(url.query).get("name", [""])[0])
            self.reply(200, program.tail().encode(), "text/plain") if program else self.reply(404, {})
        else:
            self.reply(404, {"error": "없는 주소"})

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            while True:
                self.wfile.write(f"data: {json.dumps(self.console.state(), ensure_ascii=False)}\n\n".encode())
                time.sleep(0.2)
        except OSError:  # 화면을 닫았다
            pass

    def do_POST(self):
        # 다른 웹사이트가 이 주소로 몰래 보내는 요청은 받지 않는다.
        if self.headers.get("Origin") not in (None, f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"):
            return self.reply(403, {"error": "다른 사이트에서 온 요청"})
        console = self.console
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.reply(400, {"error": "JSON 이 아닙니다."})
        if self.path == "/api/tracker":
            return self.reply(200, console.on_tracker(body))
        action = {
            "/api/sim/restart": console.api_sim_restart,
            "/api/sim/stop": console.api_sim_stop,
            "/api/hand/start": console.api_hand_start,
            "/api/hand/stop": console.api_hand_stop,
            "/api/camera/start": console.api_camera_start,
            "/api/camera/stop": console.api_camera_stop,
            "/api/record/start": console.api_record_start,
            "/api/record/stop": console.api_record_stop,
            "/api/experiment": console.api_experiment,
            "/api/pick": console.api_pick,
            "/api/replay": console.api_replay,
            "/api/gripper/open": console.api_gripper_open,
            "/api/gripper/close": console.api_gripper_close,
            "/api/block/reset": console.api_block_reset,
            "/api/home": console.api_home,
            "/api/stop": console.api_stop,
        }.get(self.path)
        if action is None:
            return self.reply(404, {"error": "없는 주소"})
        try:
            with console.lock:
                console.error = None
                action(body)
        except Refused as e:
            return self.reply(409, {"error": str(e)})
        self.reply(200, {"ok": True})


def main():
    rclpy.init()
    Handler.console = Console()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        rclpy.spin(Handler.console)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        Handler.console.stop_recorder()  # 기록 중에 콘솔이 꺼져도 기록은 남긴다


if __name__ == "__main__":
    main()

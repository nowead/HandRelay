"""콘솔 명령의 선행 조건과 실행 순서. HTTP, ROS 런타임 없이도 시험할 수 있다."""

import csv
import logging
import re
import threading
import time

from console.processes import HAND_FILE
from console.recordings import initial_pose
from recorder.compare import compare
from sim.workcell import BLOCK, CLOSED, GOAL, GOAL_HALF, HOME, OPEN, in_goal

HAND_SOURCES = (HAND_FILE, HAND_FILE.with_name("control.py"), HAND_FILE.with_name("pinch.py"),
                HAND_FILE.with_name("hand_bridge.py"), HAND_FILE.with_name("protocol.py"),
                HAND_FILE.with_name("recording_ready.py"))
SETTLE = 1.0  # 명령이 끊긴 뒤 이만큼 더 기록해서 팔이 멈추는 모습까지 남긴다 (s)

HOME_SECONDS = 3


class Refused(Exception):
    """지금은 할 수 없는 요청. 이유를 화면에 보여 준다."""


class Cancelled(Exception):
    """'팔 멈추기' 로 중단됨."""


class Console:
    def __init__(self, robot, programs, recordings):
        self.robot = robot
        self.programs = programs
        self.recordings = recordings
        self.sim = programs["sim"]
        self.hand = programs["hand"]
        self.bridge = programs["bridge"]
        self.axis = programs["axis"]
        self.pick = programs["pick"]
        self.player = programs["player"]

        self.lock = threading.Lock()  # 버튼 요청은 한 번에 하나씩 처리한다
        self.task = None  # 진행 중인 긴 작업의 이름
        self.task_thread = None
        self.cancel = threading.Event()
        self.error = None
        self.comparison = None
        self.hand_wanted = False  # 사용자가 손 제어를 켜 두었는가. 오류로 죽어도 유지된다
        self.hand_version = self.source_version()
        self.camera = False
        self.tracker = {}
        self.tracker_seen = 0.0

    def sim_ready(self):
        return self.sim.running and self.robot.ready()

    @staticmethod
    def source_version():
        return tuple(path.stat().st_mtime_ns for path in HAND_SOURCES)

    def watch_hand_file(self):
        # ROS 타이머가 긴 HTTP 작업의 잠금을 기다리면 관절 상태까지 갱신되지 않는다.
        if not self.lock.acquire(blocking=False):
            return
        try:
            if self.hand_changed() and not self.recordings.running and not self.task:
                self.run_task("손 제어 다시 켜기", self.start_hand)
        finally:
            self.lock.release()

    def hand_changed(self):
        try:
            return self.hand_wanted and self.source_version() != self.hand_version
        except FileNotFoundError:
            return False

    def run_task(self, name, work):
        """시간이 걸리는 일을 따로 돌린다. 한 번에 하나만 돈다."""
        self.need_idle()

        def run():
            try:
                work()
            except Cancelled:
                pass
            except Exception as e:
                self.error = f"{name}: {e}"
                logging.exception("콘솔 작업 실패 %s", name)
            finally:
                self.task = None

        self.cancel.clear()
        self.task = name
        self.task_thread = threading.Thread(target=run, daemon=True)
        self.task_thread.start()

    def wait(self, done, timeout, what):
        deadline = time.monotonic() + timeout
        while True:
            if self.cancel.is_set():
                raise Cancelled
            if done():
                return
            if self.cancel.wait(0.05):
                raise Cancelled
            if time.monotonic() > deadline:
                raise TimeoutError(what)

    def start_hand(self):
        self.hand_version = self.source_version()
        self.robot.hand_event = None
        self.bridge.start()
        try:
            self.hand.start()
        except OSError:
            self.bridge.stop()
            raise

    def stop_hand(self):
        self.hand.stop()
        self.bridge.stop()

    def go_home(self):
        self.go_to(HOME)

    def go_to(self, target):
        if self.cancel.is_set():
            raise Cancelled
        self.robot.move_joints(target, HOME_SECONDS)
        try:
            self.wait(
                lambda: all(abs(self.robot.joints[name] - value) < 0.002 for name, value in target.items()),
                HOME_SECONDS + 3,
                "팔이 시작 자세에 도착하지 않았습니다.",
            )
        except Cancelled:
            self.robot.move_joints({name: self.robot.joints[name] for name in HOME}, 0.1)  # 지금 자세에서 선다
            raise

    def home_task(self):
        # 손 제어가 켜져 있으면 잠깐 껐다가 도착한 뒤 다시 켠다.
        self.stop_hand()
        self.go_home()
        if self.hand_wanted:
            self.start_hand()

    def restart_sim_task(self):
        self.stop_hand()
        self.recordings.stop()
        self.sim.stop()
        self.robot.reset_state()
        self.sim.start()
        if self.hand_wanted:
            self.start_hand()  # Servo 가 뜰 때까지 스스로 기다린다

    def stop_sim_task(self):
        self.hand_off()
        self.recordings.stop()
        self.sim.stop()

    def experiment_task(self, name, args):
        try:
            self.go_home()
            self.recordings.start(name)
            self.wait(self.recordings.ready, 15, "기록이 시작되지 않았습니다.")
            self.axis.start(*args)
            self.wait(lambda: not self.axis.running, 30, "한 축 이동이 끝나지 않았습니다.")
            if self.axis.state()["status"] == "failed":
                raise RuntimeError("한 축 이동이 실패했습니다. 로그를 확인하세요.")
        finally:
            self.axis.stop()
            if self.recordings.running:
                time.sleep(SETTLE)
                self.recordings.stop()

    def replay_task(self, source, name):
        """기록이 시작될 때의 자세로 돌아가, 기록된 /hand 만 다시 튼다. 나머지는 지금의 코드와 시뮬레이터가 새로 만든다."""
        try:
            first, block = initial_pose(source)
            self.robot.move_gripper(OPEN if first["panda_finger_joint1"] > 0.02 else CLOSED)
            self.go_home()
            self.robot.place_block(block)
            self.go_to({joint: first[joint] for joint in HOME})
            self.robot.hand_event = None
            self.hand.start()
            self.wait(self.robot.hand_ready, 15, "손 제어가 켜지지 않았습니다.")
            self.recordings.start(name)
            self.wait(self.recordings.ready, 15, "기록이 시작되지 않았습니다.")
            self.player.start(str(source / "bag"), "--topics", "/hand")
            self.wait(lambda: not self.player.running, 600, "다시 틀기가 끝나지 않았습니다.")
            if self.player.state()["status"] == "failed":
                raise RuntimeError("기록을 다시 틀지 못했습니다. 로그를 확인하세요.")
            self.cancel.wait(SETTLE)
        finally:
            self.player.stop()
            self.hand.stop()
            self.recordings.stop()

        # 두 기록이 완전히 닫힌 뒤 한 번만 계산한다. 중단한 재시험은 결과로 표시하지 않는다.
        if not self.cancel.is_set():
            try:
                result = compare(source, self.recordings.root / name)
            except (OSError, csv.Error, KeyError, TypeError, ValueError) as error:
                self.error = f"재시험 {name} 비교 실패. 두 기록의 CSV를 확인하세요. {error}"
            else:
                if not self.cancel.is_set():
                    self.comparison = result

    def pick_task(self):
        try:
            self.go_home()
            self.pick.start()
            self.wait(lambda: not self.pick.running, 60, "집고 놓기가 끝나지 않았습니다.")
            if self.pick.state()["status"] == "failed":
                raise RuntimeError(self.pick.tail().splitlines()[-1].split("실패: ", 1)[-1])
        finally:
            self.pick.stop()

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
        if self.recordings.running:
            raise Refused("이미 기록하고 있습니다.")
        name = body.get("name", "")
        if not isinstance(name, str):
            raise Refused("기록 이름은 문자열이어야 합니다.")
        name = name.strip()
        if not re.fullmatch(r"[\w-]+", name):
            raise Refused("기록 이름에는 글자, 숫자, _, - 만 쓸 수 있습니다.")
        if (self.recordings.root / name).exists():
            raise Refused(f"'{name}' 기록이 이미 있습니다. 다른 이름을 쓰세요.")
        # 재시험에서는 기록이 시작된 뒤에야 /hand 재생기가 켜진다.
        # 손 조종을 직접 기록할 때만 해당 발행자의 연결을 기다린다.
        self.recordings.start(name, wait_for_hand=self.hand_wanted)

    def api_record_stop(self, body):
        self.need_idle()
        self.recordings.stop()

    def api_experiment(self, body):
        self.need_idle()
        self.need_sim()
        self.need_hand_off()
        if self.recordings.running:
            raise Refused("기록을 끝낸 뒤에 실행할 수 있습니다.")
        axis, frame = body.get("axis"), body.get("frame", "panda_link0")
        if any(isinstance(body.get(key), bool) for key in ("speed", "seconds")):
            raise Refused("속도와 시간은 숫자여야 합니다.")
        try:
            speed, seconds = float(body.get("speed")), float(body.get("seconds"))
        except (TypeError, ValueError, OverflowError):
            raise Refused("속도와 시간은 숫자여야 합니다.")
        if axis not in ("x", "y", "z") or frame not in ("panda_link0", "panda_link8"):
            raise Refused("축이나 기준 좌표계가 잘못됐습니다.")
        if not (0 < abs(speed) <= 0.5 and 0 < seconds <= 10):
            raise Refused("속도는 0.5 m/s, 시간은 10초까지입니다.")
        base = f"{axis}_{'plus' if speed > 0 else 'minus'}" + ("_link8" if frame == "panda_link8" else "")
        name = self.recordings.unused_name(base)
        args = [axis, f"{speed:.4f}", "--seconds", f"{seconds:.3f}", "--frame", frame]
        self.run_task(f"한 축 실험 {name}", lambda: self.experiment_task(name, args))

    def api_replay(self, body):
        self.need_idle()
        self.need_sim()
        self.need_hand_off()
        if self.recordings.running:
            raise Refused("기록을 끝낸 뒤에 실행할 수 있습니다.")
        source = body.get("name")
        if not any(row["name"] == source and row["can_replay"] for row in self.recordings.rows()):
            raise Refused("첫 재개부터 정지까지 입력이 기록된 rosbag이 필요합니다.")
        name = self.recordings.unused_name(f"{source}_replay")
        self.comparison = None
        self.run_task(f"재시험 {name}", lambda: self.replay_task(self.recordings.root / source, name))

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
        self.robot.move_gripper(position)

    def api_block_reset(self, body):
        self.need_idle()
        self.need_sim()
        self.robot.place_block(BLOCK)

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
            if self.task_thread.is_alive():
                raise Refused("작업 중단을 기다리고 있습니다.")
        if self.recordings.running:
            time.sleep(SETTLE)
            self.recordings.stop()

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
        if programs["record"]["status"] == "on" and not self.recordings.ready():
            programs["record"]["status"] = "starting"
        block = self.robot.block if ready else None
        width = self.robot.joints.get("panda_finger_joint1") if ready else None
        return {
            "programs": programs,
            "task": self.task,
            "error": self.error,
            "hand_wanted": self.hand_wanted,
            "hand_event": self.robot.hand_event,
            "hand_changed": self.hand_changed(),
            "camera": {
                "wanted": self.camera,
                "alive": time.monotonic() - self.tracker_seen < 2.0,
                **{key: self.tracker.get(key) for key in ("open", "hand", "fps", "error")},
            },
            "gripper": self.robot.gripper() if ready else None,
            "fingers": 2 * width if width is not None else None,
            "block": block,
            "in_goal": bool(block and in_goal(block)),
            "workcell": {"goal": GOAL, "goal_half": GOAL_HALF},
            "servo": self.robot.servo if ready else None,
            "recording": self.recordings.name if self.recordings.running else None,
            "records": self.recordings.rows(),
            "comparison": self.comparison,
        }

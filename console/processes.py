"""콘솔이 시작한 자식 프로세스와 프로세스 그룹의 수명을 관리한다."""

import os
import signal
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HAND_FILE = ROOT / "teleop" / "hand_teleop.py"
# 명령에 찍는 시각은 Gazebo 의 시계를 따라야 한다. 컴퓨터 시계로 찍으면 Servo 가 명령이 끊긴 것을 알아채지 못한다.
SIM_TIME = ["--ros-args", "-p", "use_sim_time:=true"]
CHILD_ENV = {
    **os.environ,
    "PYTHONUNBUFFERED": "1",
    "RCUTILS_COLORIZED_OUTPUT": "0",
    "RCUTILS_CONSOLE_OUTPUT_FORMAT": "{time} [{severity}] {message}",
}


class Program:
    """한 프로그램의 시작과 종료를 직렬화한다. 상태 조회는 종료 대기를 막지 않는다."""

    def __init__(self, name, command, long_running, ros_args=(), log_dir=Path("/tmp")):
        self.command = command
        self.ros_args = ros_args
        self.long_running = long_running
        self.log = log_dir / f"{name}.log"
        self.log.touch()
        self.proc = None
        self.since = None
        self._lock = threading.Lock()

    @property
    def running(self):
        proc = self.proc
        return proc is not None and proc.poll() is None

    def start(self, *args):
        with self._lock:
            self._stop()
            with self.log.open("w") as log:
                self.proc = subprocess.Popen(
                    [*self.command, *args, *self.ros_args],
                    stdout=log, stderr=log, env=CHILD_ENV, start_new_session=True,
                )
            self.since = time.time()

    def stop(self):
        with self._lock:
            self._stop()

    def _stop(self):
        proc = self.proc
        if proc is None:
            return
        # rosbag이 파일을 닫을 시간을 준다. 부모가 먼저 끝나도 남은 자식은 같은 그룹에 있다.
        try:
            os.killpg(proc.pid, signal.SIGINT)
            proc.wait(timeout=15)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5)
        self.proc = None

    def state(self):
        proc = self.proc
        if proc is None:
            return {"status": "off"}
        code = proc.poll()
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


def create_programs():
    return {
        "sim": Program("sim", ["ros2", "launch", str(ROOT / "sim" / "sim.launch.py")], True),
        "bridge": Program("bridge", ["python3", str(ROOT / "teleop" / "hand_bridge.py")], True, SIM_TIME),
        "hand": Program("hand", ["python3", str(HAND_FILE)], True, SIM_TIME),
        "record": Program("record", ["python3", str(ROOT / "recorder" / "recorder.py")], True, SIM_TIME),
        "player": Program("player", ["ros2", "bag", "play", "--disable-keyboard-controls", "--delay", "3"], False),
        "axis": Program("axis", ["python3", str(ROOT / "teleop" / "axis_move.py")], False, SIM_TIME),
        "pick": Program("pick", ["python3", str(ROOT / "sim" / "pick_place.py")], False, SIM_TIME),
    }

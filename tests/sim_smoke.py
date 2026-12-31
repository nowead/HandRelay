"""scripts/check-sim.sh 전용. 실제 콘솔과 ROS 노드로 가상 블록을 옮기고 UDP부터 기록까지 시험한다."""

import json
import socket
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import rclpy

from console.processes import SIM_TIME, create_programs
from console.recordings import Recordings
from console.ros_node import RobotNode
from console.service import Console
from recorder.export import export
from recorder.measure_stop import load


def wait_for(node, done, seconds):
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() >= deadline:
            raise TimeoutError(f"{seconds}초 안에 준비되지 않았습니다.")
        rclpy.spin_once(node, timeout_sec=0.05)


def send_frames(node, sock):
    """브리지가 실제로 받아들여야 할 패킷 수를 반환한다."""
    def wait_sim(seconds):
        end = node.get_clock().now().nanoseconds + round(seconds * 1e9)
        wait_for(node, lambda: node.get_clock().now().nanoseconds >= end, 10)

    seq = 0

    def send(*, space=False, visible=True, pinch=0.4, x=0.5):
        nonlocal seq
        seq += 1
        packet = {"seq": seq, "space": space, "hand": visible}
        if visible:
            packet.update(x=x, y=0.4, height=0, pinch=pinch)
        sock.send(json.dumps(packet).encode())
        wait_sim(0.035)

    # 잘못된 입력이나 순번 중복으로 조종이 시작되면 안 된다.
    sock.send(b'{"seq":100,"hand":true,"space":"false","x":0.5,"y":0.4,"pinch":0.4,"height":0}')
    send()
    sock.send(b'{"seq":1,"hand":true,"space":true,"x":0.5,"y":0.4,"pinch":0.4,"height":0}')
    send(space=True)
    for value in [0.1, 0.1, 0.8, 0.8, None, 0.8, 0.1, 0.8, 0.8, 0.8]:
        send(visible=value is not None, pinch=value if value is not None else 0.0)
    for i in range(15):
        send(x=0.5 + 0.004 * i)
    send(visible=False, space=True)
    wait_sim(2)
    for _ in range(4):
        send(space=True, x=0.2)
    send(x=0.2)
    send(space=True, x=0.2)
    send(x=0.2)
    return seq


def check(console):
    node = console.robot
    console.sim.start("gui:=false")
    wait_for(node, console.sim_ready, 60)
    console.api_pick({})
    wait_for(node, lambda: not console.task, 70)
    if console.error or not console.state()["in_goal"]:
        raise AssertionError(console.error or console.pick.tail())
    print(console.pick.tail().splitlines()[-1])

    console.api_hand_start({})
    console.api_record_start({"name": "trial"})
    wait_for(node, lambda: console.recordings.ready() and node.count_subscribers("/hand") >= 2
             and node.count_publishers("/hand") > 0 and node.hand_ready(), 20)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(("127.0.0.1", 5005))
        sent = send_frames(node, sock)
    processes = {name: console.programs[name].proc for name in ("record", "hand", "bridge")}
    console.api_record_stop({})
    console.api_hand_stop({})
    for name, process in processes.items():
        if process.returncode != 0:
            raise AssertionError(f"{name} 종료 코드 {process.returncode}")

    folder = console.recordings.root / "trial"
    events = load(folder / "events.csv")
    kinds = [e["type"] for e in events]
    if kinds != ["resume", "close", "open", "stop", "resume"] or events[3]["reason"] != "hand_lost":
        raise AssertionError(f"예상과 다른 제어 이벤트 {events}")
    hands = load(folder / "hand.csv")
    if len(hands) != sent:
        raise AssertionError(f"유효 패킷 {sent}개, 기록 {len(hands)}개")
    released = next(h for h in hands if float(h["x"]) == 0.2 and h["space"] == "0")
    if float(events[4]["t"]) < float(released["t"]):
        raise AssertionError("Space를 계속 누르고 있는데 조종이 재개됐습니다.")
    summary, = console.state()["records"]
    stop, = summary["stops"]
    if not summary["can_replay"] or stop["stopped"] is None or not summary["commands"]:
        times = [float(row["t"]) for row in load(folder / "states.csv")]
        intervals = [b - a for a, b in zip(times, times[1:])]
        raise AssertionError(
            f"정지 측정 또는 재시험 준비 실패 {summary}\n"
            f"관절 상태 {len(times)}건, 샘플 간격 {min(intervals, default=None)} ~ {max(intervals, default=None)}초"
        )
    print(f"UDP {sent}개 → ROS → rosbag → CSV 검증 통과  {kinds}  정지 {stop['stopped'] - stop['last_input']:.3f}초")

    # 같은 입력을 현재 제어기에 다시 통과시킨다. 재생 종료로 생긴 추가 정지는 따로 표시한다.
    console.api_replay({"name": "trial"})
    wait_for(node, lambda: not console.task, 55)
    if console.error:
        raise AssertionError(console.error)
    result = console.state()["comparison"]
    if result is None or result["first_input_difference"] is not None:
        raise AssertionError(f"재시험 입력 불일치 {result}")
    if result["first_event_difference"] and not result["extra_stop_after_input"]:
        raise AssertionError(f"재시험 이벤트 불일치 {result}")
    if result["source"]["frames"] != sent or result["paired_stops"] != 1:
        raise AssertionError(f"정지 비교 실패 {result}")
    if console.player.running or console.bridge.running or console.hand.running or console.recordings.running:
        raise AssertionError("재시험 프로세스가 남았습니다.")
    print(f"손 입력 재시험 검증 통과  입력 {sent}개, 원본 이벤트 {len(events)}개 일치")
    print(json.dumps(result, ensure_ascii=False))


def main():
    rclpy.init(args=SIM_TIME)
    node = RobotNode()
    programs = create_programs()
    with TemporaryDirectory() as temp:
        recordings = Recordings(Path(temp), programs["record"], export)
        console = Console(node, programs, recordings)
        try:
            check(console)
        except Exception:
            for program in programs.values():
                if program.since:
                    print(program.log, program.tail())
            raise
        finally:
            console.api_stop({})
            console.sim.stop()
            node.destroy_node()
            rclpy.try_shutdown()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""콘솔 진입점. HTTP 주소는 console/web.py, 작업 흐름은 console/service.py에 있다."""

import sys
import threading
from pathlib import Path

import rclpy
from rclpy.executors import ExternalShutdownException

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from console.processes import ROOT, create_programs  # noqa: E402
from console.recordings import Recordings  # noqa: E402
from console.ros_node import RobotNode  # noqa: E402
from console.service import Console  # noqa: E402
from console.web import ConsoleServer  # noqa: E402
from recorder.export import export  # noqa: E402


def main():
    rclpy.init()
    robot = RobotNode()
    programs = create_programs()
    recordings = Recordings(ROOT / "records", programs["record"], export)
    console = Console(robot, programs, recordings)
    robot.create_timer(1.0, console.watch_hand_file)
    try:
        with ConsoleServer(("0.0.0.0", 8800), console) as server:
            console.sim.start()
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                rclpy.spin(robot)
            finally:
                server.shutdown()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            with console.lock:
                console.api_stop({})  # 작업을 중단하고 열려 있던 rosbag을 마무리한다.
        finally:
            console.sim.stop()
            robot.destroy_node()
            rclpy.try_shutdown()


if __name__ == "__main__":
    main()

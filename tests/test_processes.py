import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from console.processes import Program


@unittest.skipUnless(os.name == "posix", "ROS 컨테이너의 POSIX 프로세스 그룹 검사")
class ProgramTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Program("worker", [sys.executable, "-c"], False, log_dir=Path(folder.name))

    def test_one_shot_and_long_running_exit_statuses_differ(self):
        self.job.start("print(42)")
        self.job.proc.wait(timeout=5)
        self.assertEqual(self.job.state(), {"status": "off"})
        self.assertEqual(self.job.tail(), "42")
        self.job.long_running = True
        self.assertEqual(self.job.state(), {"status": "failed", "code": 0})

    def test_stop_escalates_after_timeout_and_is_idempotent(self):
        child = Mock(pid=1234)
        child.wait.side_effect = [subprocess.TimeoutExpired("worker", 15), 0]
        self.job.proc = child
        with patch("console.processes.os.killpg") as kill:
            self.job.stop()
            self.job.stop()
            self.assertEqual(kill.call_args_list, [call(1234, signal.SIGINT), call(1234, signal.SIGKILL)])
        self.assertEqual(self.job.state(), {"status": "off"})

    def test_unexpected_child_exit_surfaces_in_state(self):
        self.job.start("raise SystemExit(3)")
        self.job.proc.wait(timeout=5)
        self.assertEqual(self.job.state(), {"status": "failed", "code": 3})

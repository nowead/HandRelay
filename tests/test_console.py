import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from console.recordings import Recordings
from console.service import HOME, Cancelled, Console, Refused
from console.web import ConsoleServer


class FakeProcess:
    def __init__(self):
        self.running = False

    def start(self, *args):
        self.running = True

    def stop(self):
        self.running = False

    def state(self):
        return {"status": "on" if self.running else "off"}

    def tail(self):
        return "test log"


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        robot = Mock(joints={**HOME, "panda_finger_joint1": 0.035}, servo=None, block=None, hand_event=None)
        robot.ready.return_value = True
        robot.gripper.return_value = [0.3, 0.0, 0.5]
        programs = {key: FakeProcess() for key in ("sim", "hand", "bridge", "pick", "axis", "record", "player")}
        self.console = Console(robot, programs, Recordings(self.root, programs["record"], Mock()))
        self.console.sim.start()

    def start_http(self):
        server = ConsoleServer(("127.0.0.1", 0), self.console)
        self.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            if path == "/api/events":
                data = json.loads(response.readline()[len(b"data: "):])
            elif response.getheader("Content-Type").startswith("application/json"):
                data = json.loads(response.read())
            else:
                data = response.read()
            return response.status, data
        finally:
            connection.close()

    def test_http_state_events_and_log(self):
        self.start_http()
        self.assertEqual(self.request("GET", "/")[0], 200)
        status, state = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["programs"]["sim"]["status"], "on")
        self.assertEqual(self.request("GET", "/api/events"), (200, state))
        self.assertEqual(self.request("GET", "/api/log?name=hand"), (200, b"test log"))
        self.assertEqual(self.request("GET", "/api/log?name=unknown")[0], 404)

    def test_console_assets_are_explicit_and_goal_matches_simulation(self):
        from sim.workcell import GOAL, GOAL_HALF
        self.start_http()
        for asset in ("/console.css", "/console.js"):
            self.assertEqual(self.request("GET", asset)[0], 200)
        for path in ("/service.py", "/../README.md"):
            self.assertEqual(self.request("GET", path)[0], 404)
        _, state = self.request("GET", "/api/state")
        self.assertEqual(state["workcell"], {"goal": list(GOAL), "goal_half": GOAL_HALF})

    def test_http_rejects_invalid_requests_before_side_effects(self):
        self.start_http()
        for body in (b"[1]", b"null", b"{", b'{"value":NaN}', b'{"value":1e999}'):
            self.assertEqual(self.request("POST", "/api/hand/start", body)[0], 400)
        self.assertEqual(self.request("POST", "/api/hand/start", b" " * 65537)[0], 413)
        external = {"Origin": "https://example.invalid"}
        self.assertEqual(self.request("POST", "/api/hand/start", headers=external)[0], 403)
        self.assertEqual(self.request("POST", "/api/unknown")[0], 404)
        self.assertFalse(self.console.hand.running)

    def test_manual_control_excludes_axis_replay_and_pick(self):
        self.start_http()
        self.assertEqual(self.request("POST", "/api/hand/start")[0], 200)
        for path in ("/api/experiment", "/api/replay", "/api/pick"):
            status, data = self.request("POST", path)
            self.assertEqual(status, 409)
            self.assertIn("손 제어", data["error"])
        self.assertEqual(self.request("POST", "/api/stop")[0], 200)
        self.assertFalse(self.console.hand.running)
        self.assertFalse(self.console.bridge.running)
        self.assertTrue(self.console.sim.running)

    def test_tracker_heartbeat_does_not_wait_for_command_lock(self):
        self.start_http()
        self.console.api_camera_start({})
        with self.console.lock:
            self.assertEqual(self.request("POST", "/api/tracker", b'{"open":true}'), (200, {"camera": True}))
            self.assertEqual(self.request("POST", "/api/tracker", b'{"closed":true}'), (200, {"camera": False}))

    def test_record_start_validates_name_and_requires_ready_sim(self):
        console = self.console
        console.robot.ready.return_value = False
        self.assertRaises(Refused, console.api_record_start, {"name": "first"})
        console.robot.ready.return_value = True
        for name in ("../trial", "", True, "a/b"):
            self.assertRaises(Refused, console.api_record_start, {"name": name})
        console.api_record_start({"name": "first"})
        self.assertEqual(console.state()["programs"]["record"]["status"], "starting")
        (self.root / "first" / "bag").mkdir()
        self.assertEqual(console.state()["programs"]["record"]["status"], "on")
        console.api_record_stop({})
        console.recordings.export.assert_called_once_with(self.root / "first")
        self.assertRaises(Refused, console.api_record_start, {"name": "first"})

    def test_manual_recording_requires_hand_connections_only_when_controlling(self):
        c = self.console
        with patch.object(c.recordings.recorder, "start") as launch:
            c.api_record_start({"name": "passive"})
            launch.assert_called_once_with(str(self.root / "passive"))
            c.api_hand_start({})
            c.api_record_start({"name": "active"})
            launch.assert_called_with(str(self.root / "active"), "--wait-for-hand")

    def test_hot_reload_waits_for_recording_to_finish(self):
        c = self.console
        c.api_hand_start({})
        c.api_record_start({"name": "trial"})
        with patch.object(c, "source_version", return_value=(2,)):
            c.watch_hand_file()
            self.assertTrue(c.hand_changed())
            self.assertIsNone(c.task)
            c.api_record_stop({})
            c.watch_hand_file()
            c.task_thread.join(1)
            self.assertFalse(c.hand_changed())
            self.assertTrue(c.hand.running)

    def test_stop_during_home_cancels_motion_without_restarting_hand(self):
        c = self.console
        c.api_hand_start({})
        c.robot.joints["panda_joint1"] = 0.6
        started = threading.Event()
        c.robot.move_joints.side_effect = lambda *args: started.set()
        c.api_home({})
        self.assertTrue(started.wait(1))
        self.assertRaises(Refused, c.api_hand_start, {})
        c.api_stop({})
        self.assertFalse(c.task_thread.is_alive())
        self.assertIsNone(c.task)
        self.assertIsNone(c.error)
        self.assertFalse(c.hand.running or c.bridge.running or c.hand_wanted)
        c.robot.move_joints.assert_called_with({key: c.robot.joints[key] for key in HOME}, 0.1)

    def test_cancel_takes_priority_over_completed_wait(self):
        self.console.cancel.set()
        with self.assertRaises(Cancelled):
            self.console.wait(lambda: True, 1, "already done")

    def test_error_releases_task_slot(self):
        c = self.console
        with self.assertLogs(level="ERROR"):
            c.run_task("test", Mock(side_effect=RuntimeError("failure")))
            c.task_thread.join(1)
        self.assertIn("failure", c.error)
        self.assertIsNone(c.task)
        c.api_hand_start({})
        self.assertTrue(c.hand.running)

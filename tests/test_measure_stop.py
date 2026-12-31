import csv
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from recorder.measure_stop import find_stops


ROOT = Path(__file__).resolve().parents[1]
RESUME = (0.2, "resume", "", "")
STOP = (1.0, "stop", "hand_lost", 0.8)


def samples(start, count, speed=0.0, x=0.4):
    """100 Hz 관절 상태. 마지막 축만 움직여도 정지로 판정하면 안 된다."""
    return [(round(start + i / 100, 6), x, 0, 0, *([0] * 6), speed, 0.1) for i in range(count)]


class StopTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def record(self, rows, events=(RESUME, STOP)):
        with (self.folder / "events.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["t", "type", "reason", "last_input_t"])
            writer.writerows(events)
        with (self.folder / "states.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            joints = [f"panda_joint{i}_vel" for i in range(1, 8)]
            writer.writerow(["t", "x", "y", "z", *joints, "panda_finger_joint1_vel"])
            writer.writerows(rows)

    def test_requires_full_half_second_before_end_of_recording(self):
        for count in (0, 1, 50):
            with self.subTest(count=count):
                self.record(samples(1.0, count))
                stop, = find_stops(self.folder)
                self.assertIsNone(stop["stopped"])
                self.assertIsNone(stop["position"])
                self.assertIsNone(stop["drift"])

    def test_half_second_is_measured_from_first_still_sample(self):
        self.record(samples(1, 10, -0.01) + samples(1.1, 51, 0.0099))
        stop, = find_stops(self.folder)
        self.assertAlmostEqual(stop["stopped"], 1.1)
        self.assertEqual(stop["position"], (0.4, 0, 0))

    def test_movement_restarts_window_and_drift_ends_at_resume(self):
        rows = samples(1, 40) + samples(1.4, 1, 0.2) + samples(1.41, 51)
        rows += samples(1.92, 1, x=0.403) + samples(1.93, 2, x=0.8)
        self.record(rows, [RESUME, STOP, (1.93, "resume", "", "")])
        stop, = find_stops(self.folder)
        self.assertAlmostEqual(stop["stopped"], 1.41)
        self.assertAlmostEqual(stop["drift"], 0.003)

    def test_resume_does_not_supply_missing_observation_time(self):
        self.record(samples(1, 120), [RESUME, STOP, (1.5, "resume", "", "")])
        self.assertIsNone(find_stops(self.folder)[0]["stopped"])

    def test_missing_samples_do_not_count_as_still_time(self):
        self.record(samples(1, 30) + samples(1.8, 51))
        self.assertEqual(find_stops(self.folder)[0]["stopped"], 1.8)

    def test_nonfinite_velocity_cannot_confirm_stop(self):
        self.record(samples(1, 30) + samples(1.3, 1, float("nan")) + samples(1.31, 30))
        self.assertIsNone(find_stops(self.folder)[0]["stopped"])

    def test_missing_joint_data_or_reversed_clock_cannot_confirm_stop(self):
        rows = samples(1.0, 61)
        for invalid in ([row[:-2] for row in rows], rows + samples(0.9, 3)):
            with self.subTest(last=invalid[-1]):
                self.record(invalid)
                self.assertIsNone(find_stops(self.folder)[0]["stopped"])

    def test_last_input_cannot_follow_the_stop_request(self):
        self.record(samples(1, 51), [RESUME, (1.0, "stop", "hand_lost", 1.5)])
        self.assertIsNone(find_stops(self.folder)[0]["stopped"])

    def test_gripper_events_do_not_cut_the_stop_window_short(self):
        self.record(samples(1.0, 51), [RESUME, STOP, (1.1, "open", "", "")])
        self.assertEqual(find_stops(self.folder)[0]["stopped"], 1.0)

    def test_cli_shows_stops_even_when_recording_starts_mid_control(self):
        self.record(samples(1, 51), [STOP])
        output = subprocess.check_output(
            [sys.executable, "-X", "utf8", str(ROOT / "recorder/measure_stop.py"), str(self.folder)],
            text=True, encoding="utf-8",
        )
        self.assertIn("hand_lost", output)
        self.assertIn("1.00", output)
        self.assertIn("0.20초", output)

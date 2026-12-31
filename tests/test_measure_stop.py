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

    def test_early_resume_and_recording_end_report_the_observation_limit(self):
        for rows, events, boundary in [
            (samples(1, 50), [RESUME, STOP], "recording_end"),
            (samples(1, 80), [RESUME, STOP, (1.5, "resume", "", "")], "resume"),
        ]:
            with self.subTest(boundary=boundary):
                self.record(rows, events)
                stop, = find_stops(self.folder)
                d = stop["diagnostic"]
                self.assertIsNone(stop["stopped"])
                self.assertEqual(d["code"], "short_observation")
                self.assertEqual(d["boundary"], boundary)
                self.assertEqual(d["samples"], 50)
                self.assertEqual(d["longest_still_ms"], 490)
                self.assertEqual(d["max_gap_ms"], 10)

    def test_gap_uses_only_the_stop_window_and_csv_row_numbers(self):
        rows = samples(0, 1) + samples(1, 21) + samples(1.26, 25) + samples(2, 3)
        self.record(rows, [RESUME, STOP, (1.51, "resume", "", "")])
        stop, = find_stops(self.folder)
        d = stop["diagnostic"]
        self.assertEqual(d["code"], "sample_gap")
        self.assertEqual(d["gap_row"], 23)
        self.assertEqual(d["max_gap_ms"], 60)
        self.assertEqual(d["longest_still_ms"], 240)
        self.assertEqual(d["boundary"], "resume")
        self.assertIn("60ms", d["message"])

    def test_exactly_fifty_ms_does_not_break_the_observation(self):
        self.record(samples(1, 21) + samples(1.25, 26))
        stop, = find_stops(self.folder)
        self.assertEqual(stop["stopped"], 1)
        self.assertIsNone(stop["diagnostic"])

    def test_no_samples_and_movement_have_different_explanations(self):
        for rows, code in [(samples(0, 2), "no_samples"), (samples(1, 61, -0.01), "moving")]:
            with self.subTest(code=code):
                self.record(rows)
                stop, = find_stops(self.folder)
                self.assertIsNone(stop["stopped"])
                self.assertEqual(stop["diagnostic"]["code"], code)
                self.assertEqual(stop["diagnostic"]["longest_still_ms"], 0)

    def test_bad_velocity_and_gap_are_both_retained_until_recovery(self):
        for value in ("", "bad", "NaN", "-inf"):
            with self.subTest(value=value):
                rows = samples(1, 20) + samples(1.2, 1, value) + samples(1.30, 30)
                self.record(rows)
                d = find_stops(self.folder)[0]["diagnostic"]
                self.assertEqual(d["code"], "invalid_velocity")
                self.assertEqual(d["invalid_velocity_row"], 21)
                self.assertEqual(d["gap_row"], 22)
                self.assertEqual(d["max_gap_ms"], 100)
                self.record(rows + samples(1.60, 21))
                stop, = find_stops(self.folder)
                self.assertEqual(stop["stopped"], 1.30)
                self.assertIsNone(stop["diagnostic"])

    def test_clock_fault_anywhere_in_the_record_invalidates_the_time_axis(self):
        for time, code in [(1.5, "duplicate_timestamp"), (0.9, "reversed_timestamp"),
                           ("bad", "invalid_timestamp"), ("nan", "invalid_timestamp")]:
            with self.subTest(time=time):
                self.record(samples(1, 51) + [(time, *samples(2, 1)[0][1:])])
                stop, = find_stops(self.folder)
                self.assertIsNone(stop["stopped"])
                self.assertEqual(stop["diagnostic"]["code"], code)
                self.assertEqual(stop["diagnostic"]["row"], 52)

    def test_cli_reports_where_a_missing_interval_begins(self):
        self.record(samples(1, 21) + samples(1.26, 25))
        output = subprocess.check_output(
            [sys.executable, "-X", "utf8", str(ROOT / "recorder/measure_stop.py"), str(self.folder)],
            text=True, encoding="utf-8",
        )
        self.assertIn("60ms", output)
        self.assertIn("240ms", output)
        self.assertIn("22행", output)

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
        stop, = find_stops(self.folder)
        self.assertIsNone(stop["stopped"])
        self.assertEqual(stop["diagnostic"]["code"], "invalid_event_time")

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

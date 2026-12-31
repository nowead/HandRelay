import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from recorder.compare import compare
from recorder.measure_stop import ARM_VELOCITIES


HAND = "t,visible,x,y,pinch,height,space\n0,1,0.5,0.4,0.1,0,1\n0.8,1,0.6,0.4,0.6,0,0\n"
EVENTS = "t,type,reason,last_input_t\n0,resume,,\n0.7,open,,\n1,stop,hand_lost,0.8\n"


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "trial"
        self.replay = Path(temp.name) / "trial_replay"
        for folder in (self.source, self.replay):
            folder.mkdir()
            (folder / "hand.csv").write_text(HAND)
            (folder / "events.csv").write_text(EVENTS)
            with (folder / "states.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["t", "x", "y", "z", *ARM_VELOCITIES])
                for i in range(61):
                    speed = 0.2 if folder == self.replay and i < 10 else 0
                    writer.writerow([1 + i / 100, 0, 0, 0, *([speed] * 7)])

    def test_input_times_do_not_mask_or_create_event_differences(self):
        (self.replay / "hand.csv").write_text(HAND.replace("0.8,1", "0.81,1"))
        (self.replay / "events.csv").write_text(EVENTS.replace("0.7,open", "0.71,open"))
        result = compare(self.source, self.replay)
        self.assertIsNone(result["first_input_difference"])
        self.assertIsNone(result["first_event_difference"])
        self.assertEqual(result["source"]["paired_median_ms"], 200)
        self.assertEqual(result["replay"]["paired_median_ms"], 300)
        self.assertEqual(result["replay"]["confirmed"], 1)
        self.assertEqual(result["source"]["opens"], 1)
        self.assertEqual(result["paired_stops"], 1)

    def test_changed_value_and_truncation_are_not_hidden_by_matching_events(self):
        for data in (HAND.replace("0.6,0,0", "0.6,1,0"), HAND.split("0.8,1")[0]):
            (self.replay / "hand.csv").write_text(data)
            result = compare(self.source, self.replay)
            self.assertEqual(result["first_input_difference"], 2)
            self.assertEqual(result["paired_stops"], 0)
            self.assertIsNone(result["first_event_difference"])

    def test_same_event_with_different_stop_reason(self):
        (self.replay / "events.csv").write_text(EVENTS.replace("hand_lost", "hand_jumped"))
        diff = compare(self.source, self.replay)["first_event_difference"]
        self.assertEqual(diff["index"], 3)
        self.assertEqual(diff["source"]["reason"], "hand_lost")
        self.assertEqual(diff["replay"], {"type": "stop", "reason": "hand_jumped", "t": 1.0})

    def test_no_event_is_a_difference_and_no_stop_time_is_not_zero(self):
        (self.replay / "events.csv").write_text(EVENTS.splitlines()[0] + "\n")
        result = compare(self.source, self.replay)
        self.assertEqual(result["first_event_difference"]["index"], 1)
        self.assertIsNone(result["first_event_difference"]["replay"])
        self.assertIsNone(result["replay"]["paired_median_ms"])

    def test_extra_stop_after_input_is_reported_only_for_matching_inputs(self):
        (self.source / "events.csv").write_text(EVENTS.split("1,stop")[0])
        result = compare(self.source, self.replay)
        self.assertTrue(result["extra_stop_after_input"])
        self.assertIsNone(result["first_event_difference"]["source"])
        self.assertEqual(result["replay"]["stops"], 1)
        for changed in (HAND.replace("0.8,1", "1.1,1"), HAND.replace("0.5,0.4", "0.4,0.4")):
            (self.replay / "hand.csv").write_text(changed)
            self.assertFalse(compare(self.source, self.replay)["extra_stop_after_input"])

    def test_additional_stop_does_not_change_the_paired_median(self):
        source = EVENTS + "1.65,resume,,\n"
        (self.source / "events.csv").write_text(source)
        (self.replay / "events.csv").write_text(source + "1.9,stop,hand_lost,1.7\n")
        for folder in (self.source, self.replay):
            with (folder / "states.csv").open("a", newline="") as stream:
                writer = csv.writer(stream)
                for i in range(61, 141):
                    writer.writerow([1 + i / 100, 0, 0, 0, *([0] * 7)])
        result = compare(self.source, self.replay)
        self.assertTrue(result["extra_stop_after_input"])
        self.assertEqual(result["replay"]["confirmed"], 2)
        self.assertEqual(result["paired_stops"], 1)
        self.assertEqual(result["replay"]["paired_median_ms"], 300)

    def test_unconfirmed_stops_do_not_shift_the_other_pairs(self):
        # 첫 정지는 원본에서만, 두 번째는 재시험에서만 0.5초간 확인된다.
        for folder in (self.source, self.replay):
            (folder / "events.csv").write_text(EVENTS + "1.55,resume,,\n1.8,stop,hand_lost,1.6\n")
        with (self.replay / "states.csv").open("a", newline="") as stream:
            writer = csv.writer(stream)
            for i in range(61, 141):
                writer.writerow([1 + i / 100, 0, 0, 0, *([0] * 7)])
        result = compare(self.source, self.replay)
        self.assertEqual(result["source"]["confirmed"], 1)
        self.assertEqual(result["replay"]["confirmed"], 1)
        self.assertEqual(result["paired_stops"], 0)
        self.assertIsNone(result["source"]["paired_median_ms"])

        self.assertEqual(result["source"]["unconfirmed"][0]["index"], 2)
        self.assertEqual(result["replay"]["unconfirmed"][0]["index"], 1)
        self.assertEqual(result["replay"]["unconfirmed"][0]["boundary"], "resume")

    def test_missing_interval_explains_why_median_is_null(self):
        path = self.replay / "states.csv"
        lines = path.read_text().splitlines(keepends=True)
        path.write_text("".join(lines[:31] + lines[36:]))
        result = compare(self.source, self.replay)
        self.assertEqual(result["paired_stops"], 0)
        self.assertIsNone(result["source"]["paired_median_ms"])
        self.assertEqual(result["source"]["unconfirmed"], [])
        issue, = result["replay"]["unconfirmed"]
        self.assertEqual(issue["index"], 1)
        self.assertEqual(issue["code"], "sample_gap")
        self.assertEqual(issue["max_gap_ms"], 60)
        self.assertEqual(issue["gap_row"], 31)
        json.dumps(result, allow_nan=False)

    def test_invalid_or_empty_source_cannot_be_reported_as_equal(self):
        for contents in (HAND.splitlines()[0] + "\n", HAND.replace("0.5", "nan")):
            (self.source / "hand.csv").write_text(contents)
            self.assertRaises(ValueError, compare, self.source, self.replay)

    def test_cli_emits_same_json_as_console(self):
        command = [sys.executable, "-m", "recorder.compare", str(self.source), str(self.replay)]
        self.assertEqual(json.loads(subprocess.check_output(command)), compare(self.source, self.replay))

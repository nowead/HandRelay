import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from console.recordings import Recordings


class RecordingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.records = Recordings(self.root, Mock(running=False), Mock())
        self.trial = self.root / "trial"
        self.trial.mkdir()
        (self.trial / "commands.csv").write_text("t,vx\n0.1,0.2\n")
        (self.trial / "block.csv").write_text("t,x,y,z\n0,0.5,0.15,0.025\n")
        self.states = self.trial / "states.csv"
        joints = ",".join(f"panda_joint{i}" for i in range(1, 8))
        self.states.write_text(
            f"stamp,t,x,y,z,panda_finger_joint1,{joints}\n"
            "10,0,0,0,0,0.035,0,-0.8,0,-2.3,0,1.5,0.8\n"
            "11,1,0.3,0,0,0.035,0,-0.8,0,-2.3,0,1.5,0.8\n"
        )
        self.events = self.trial / "events.csv"
        self.events.write_text("t,type,reason,last_input_t\n0,resume,,\n0.8,stop,hand_lost,0.6\n")

    def add_bag_files(self):
        bag = self.trial / "bag"
        bag.mkdir()
        (bag / "metadata.yaml").write_text("rosbag2_bagfile_information: {}")
        (bag / "bag_0.mcap").write_bytes(b"mock bag")

    def test_replay_requires_original_bag_even_with_cached_summary(self):
        self.assertFalse(self.records.rows()[0]["can_replay"])
        self.add_bag_files()
        row, = self.records.rows()
        self.assertTrue(row["can_replay"])
        self.assertEqual(row["change"], [0.3, 0.0, 0.0])
        self.assertEqual(row["commands"], 1)
        (self.trial / "bag" / "bag_0.mcap").unlink()
        self.assertFalse(self.records.rows()[0]["can_replay"])

    def test_partial_recordings_can_be_measured_but_not_replayed(self):
        self.add_bag_files()
        self.assertTrue(self.records.rows()[0]["can_replay"])
        self.events.write_text("t,type,reason,last_input_t\n0.8,stop,hand_lost,0.6\n")
        row, = self.records.rows()
        self.assertFalse(row["from_resume"])
        self.assertFalse(row["can_replay"])
        self.assertEqual(len(row["stops"]), 1)
        self.assertIsNone(row["stops"][0]["stopped"])

    def test_replay_rechecks_block_and_joint_values_before_motion(self):
        self.add_bag_files()
        self.assertTrue(self.records.rows()[0]["can_replay"])
        block = self.trial / "block.csv"
        original = block.read_text()
        for contents in ("t,x,y,z\n", "t,x,y,z\n0,nan,0,0\n"):
            block.write_text(contents)
            self.assertFalse(self.records.rows()[0]["can_replay"])
        block.write_text(original)
        self.assertTrue(self.records.rows()[0]["can_replay"])
        self.states.write_text(self.states.read_text().replace("panda_joint7", "missing"))
        row, = self.records.rows()
        self.assertFalse(row["can_replay"])
        self.assertEqual(len(row["stops"]), 1)

    def test_empty_state_table_still_explains_unconfirmed_stop(self):
        self.states.write_text("t,x,y,z\n")
        self.add_bag_files()
        row, = self.records.rows()
        self.assertFalse(row["can_replay"])
        self.assertIsNone(row["seconds"])
        self.assertEqual(row["stops"][0]["diagnostic"]["code"], "no_samples")

    def test_invalid_state_time_is_reported_instead_of_hiding_the_row(self):
        original = self.states.read_text()
        self.states.write_text(original.replace("11,1,", "11,nan,"))
        row, = self.records.rows()
        self.assertIsNone(row["seconds"])
        self.assertEqual(row["stops"][0]["diagnostic"]["code"], "invalid_timestamp")
        self.states.write_text(original)
        corrected, = self.records.rows()
        self.assertEqual(corrected["seconds"], 1.0)
        self.assertEqual(corrected["stops"][0]["diagnostic"]["code"], "invalid_velocity")

    def test_broken_event_time_is_safe_for_json_and_not_counted(self):
        self.events.write_text("t,type,reason,last_input_t\n0,resume,,\ninf,stop,hand_lost,nan\n")
        row, = self.records.rows()
        stop, = row["stops"]
        self.assertIsNone(stop["requested"])
        self.assertIsNone(stop["last_input"])
        self.assertIsNone(stop["stopped"])
        self.assertEqual(stop["diagnostic"]["code"], "invalid_event_time")

    def test_empty_bag_is_not_ready(self):
        self.add_bag_files()
        (self.trial / "bag" / "bag_0.mcap").write_bytes(b"")
        self.assertFalse(self.records.rows()[0]["can_replay"])

    def test_nonfinite_csv_cannot_break_json_for_other_records(self):
        invalid = self.root / "invalid"
        invalid.mkdir()
        (invalid / "states.csv").write_text("stamp,t,x,y,z\n10,0,nan,0,0\n")
        (invalid / "commands.csv").write_text("t,vx\n")
        self.assertEqual([row["name"] for row in self.records.rows()], ["trial"])

    def test_interrupted_export_does_not_break_other_records(self):
        half = self.root / "partial"
        half.mkdir()
        (half / "states.csv").write_text("stamp,t,x,y,z\n")
        self.assertEqual([row["name"] for row in self.records.rows()], ["trial"])
        self.assertEqual(self.records.unused_name("trial"), "trial_2")

import csv
import io
import math
import unittest
import zipfile
from pathlib import Path

from examples.build import replay_files
from recorder.measure_stop import detect_stops, load


ROOT = Path(__file__).resolve().parents[1]


class ReplayExampleTests(unittest.TestCase):
    def test_shared_timeline_and_demo_columns(self):
        with zipfile.ZipFile(ROOT / "examples/replay.zip") as archive:
            files = {f"occlusion1/{name}": fields for name, fields in replay_files()}
            self.assertCountEqual(archive.namelist(), files)
            times = {}
            for name, fields in files.items():
                reader = csv.DictReader(io.StringIO(archive.read(name).decode("utf-8")))
                self.assertEqual(reader.fieldnames, fields)
                self.assertNotIn("stamp", fields)
                times[name] = []
                for row in reader:
                    self.assertNotIn(None, row)
                    self.assertNotIn(None, row.values())
                    for field, value in row.items():
                        if field in ("type", "reason"):
                            self.assertIn(value, {"resume", "stop", "open", "close", "hand_lost", "hand_jumped", ""})
                        elif field in ("last_input_t", "stopped_t") and not value:
                            continue
                        else:
                            self.assertTrue(math.isfinite(float(value)))
                    times[name].append(float(row["t"]))
                self.assertTrue(all(a < b for a, b in zip(times[name], times[name][1:])))
            states = times["occlusion1/states.csv"]
            self.assertEqual(states, times["occlusion1/links.csv"])
            self.assertEqual(len(states), 5364)
            self.assertAlmostEqual(states[-1], 53.63)

    def test_timeline_matches_statistics_archive(self):
        with zipfile.ZipFile(ROOT / "examples/replay.zip") as demo, zipfile.ZipFile(ROOT / "examples/trials.zip") as stats:
            replay = zipfile.Path(demo, "occlusion1/")
            trial = zipfile.Path(stats, "occlusion1/")
            events = load(replay / "events.csv")
            self.assertEqual(events, load(trial / "events.csv"))
            states = load(trial / "states.csv")
            self.assertEqual(load(replay / "states.csv"), [{k: row[k] for k in ("t", "x", "y", "z")} for row in states])
            measured = detect_stops(events, states)
            shown = load(replay / "stops.csv")
            self.assertEqual(len(shown), len(measured))
            for stop, row in zip(measured, shown):
                self.assertEqual(stop["reason"], row["reason"])
                self.assertAlmostEqual(stop["last_input"], float(row["last_input_t"]))
                self.assertAlmostEqual(stop["requested"], float(row["t"]))
                self.assertAlmostEqual(stop["stopped"], float(row["stopped_t"]))

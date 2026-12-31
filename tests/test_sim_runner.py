import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from tests import sim_smoke

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-sim.sh"


class FrameVerificationTests(unittest.TestCase):
    def test_missing_first_and_last_inputs_are_distinguished(self):
        expected = [(1, x, 0.4, 0.1, 0, 0) for x in (0.3, 0.4, 0.5)]
        rows = [dict(zip(sim_smoke.HAND_FIELDS, values)) for values in expected]
        sim_smoke.verify_frames(expected, rows)
        with self.assertRaisesRegex(AssertionError, "앞 1개 누락"):
            sim_smoke.verify_frames(expected, rows[1:])
        with self.assertRaisesRegex(AssertionError, "끝 1개 누락"):
            sim_smoke.verify_frames(expected, rows[:-1])
        with self.assertRaisesRegex(AssertionError, "첫 차이 2행"):
            sim_smoke.verify_frames(expected, [rows[0], rows[0], rows[2]])


class FailureEvidenceTests(unittest.TestCase):
    def test_only_synthetic_input_and_measurement_tables_survive_cleanup(self):
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "run-1.zip"

            def fail(root):
                for name in ("trial", "trial_replay", "other"):
                    folder = root / name
                    folder.mkdir()
                    for table in ("events.csv", "states.csv", "hand.csv", "joint_trace.csv", "links.csv", "raw.mcap"):
                        (folder / table).write_text(name)
                raise AssertionError("measurement unavailable")

            with patch.dict(os.environ, HANDRELAY_FAILURE_ZIP=str(archive)):
                with patch.object(sim_smoke, "run_trial", side_effect=fail):
                    with self.assertRaisesRegex(AssertionError, "measurement unavailable"):
                        sim_smoke.main()

            with ZipFile(archive) as saved:
                expected = ["failure.txt"] + [
                    f"{name}/{table}.csv"
                    for name in ("trial", "trial_replay") for table in ("events", "states", "hand", "joint_trace")
                ]
                self.assertCountEqual(saved.namelist(), expected)
                self.assertIn(b"measurement unavailable", saved.read("failure.txt"))
                self.assertEqual(saved.read("trial_replay/states.csv"), b"trial_replay")

    def test_success_saves_nothing_and_archive_collision_preserves_original_error(self):
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "run-1.zip"
            with patch.dict(os.environ, HANDRELAY_FAILURE_ZIP=str(archive)):
                with patch.object(sim_smoke, "run_trial"):
                    sim_smoke.main()
                self.assertFalse(archive.exists())
                archive.write_bytes(b"previous")
                with patch.object(sim_smoke, "run_trial", side_effect=AssertionError("original")):
                    with patch("sys.stderr"):
                        with self.assertRaisesRegex(AssertionError, "original"):
                            sim_smoke.main()
                self.assertEqual(archive.read_bytes(), b"previous")


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "Bash required")
class SimulationRunnerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        self.script = self.root / "scripts" / SCRIPT.name
        shutil.copyfile(SCRIPT, self.script)
        # Docker를 실행하지 않고 두 번째 실행만 실패시킨다.
        docker = self.root / "docker"
        docker.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" >> runs\n'
            'case "$*" in *run-2.zip*) exit 1 ;; esac\n'
        )
        docker.chmod(0o755)

    def run_script(self, *args):
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"])
        return subprocess.run(
            ["bash", str(self.script), *args], env=env, cwd=self.root,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        )

    def test_failure_between_successes_fails_the_batch(self):
        result = self.run_script("--repeat", "3", "--save-failures")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("2회 통과, 1회 실패", result.stdout)
        calls = (self.root / "runs").read_text().splitlines()
        self.assertEqual(len(calls), 3)
        for index, call in enumerate(calls, 1):
            self.assertIn(f"/evidence/run-{index}.zip", call)
            self.assertIn("--network none", call)
            self.assertIn("dst=/workspace,readonly", call)

    def test_default_is_read_only_and_invalid_counts_never_start_docker(self):
        for args in [("--repeat",), ("--repeat", "0"), ("--repeat", "-2"), ("--repeat", "1+2"), ("--bad",)]:
            self.assertEqual(self.run_script(*args).returncode, 2)
        self.assertFalse((self.root / "runs").exists())
        self.assertEqual(self.run_script().returncode, 0)
        self.assertFalse((self.root / "log").exists())
        call, = (self.root / "runs").read_text().splitlines()
        self.assertNotIn("/evidence", call)

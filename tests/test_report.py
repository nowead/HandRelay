import subprocess
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree

from recorder.report import count_lifts, judge_carry, stop_summary
from sim.workcell import BLOCK, GOAL, GOAL_HALF, in_goal

ROOT = Path(__file__).resolve().parents[1]


class CarryTests(unittest.TestCase):
    def setUp(self):
        # 한 번 들어 올린 뒤 목표 구역에 내려놓고 1초 동안 유지한다.
        self.blocks = [dict(t=-0.01, x=0.5, y=-0.15, z=0.08)]
        self.blocks += [dict(t=i / 100, x=0.5, y=-0.15, z=0.025) for i in range(101)]
        self.states = [dict(panda_finger_joint1=0.038, panda_finger_joint2=0.038)]
        self.events = [dict(type="open")]

    def test_dimensions_match_gazebo(self):
        scene = ElementTree.parse(ROOT / "sim/cell.sdf")
        block = scene.find(".//model[@name='block']")
        goal = scene.find(".//model[@name='goal']")
        self.assertEqual(tuple(map(float, block.findtext("pose").split()[:3])), BLOCK)
        self.assertEqual(tuple(map(float, goal.findtext("pose").split()[:2])), GOAL)
        sides = goal.findtext(".//box/size").split()
        self.assertEqual(list(map(float, sides[:2])), [2 * GOAL_HALF] * 2)
        self.assertFalse(in_goal((0.5, -0.15, 0.06)))
        self.assertFalse(in_goal((0.57, -0.15, 0.025)))

    def test_lift_count_ignores_small_changes_in_height(self):
        self.assertEqual(count_lifts([0.025, 0.04, 0.03, 0.04, 0.025, 0.04]), 2)

    def test_goal_requires_lift_and_release(self):
        self.assertTrue(judge_carry(self.blocks, self.states, self.events)[0])
        self.assertFalse(judge_carry(self.blocks[1:], self.states, self.events)[0])
        self.assertFalse(judge_carry(self.blocks, self.states, [dict(type="close")])[0])

    def test_gap_before_a_full_stable_second_is_allowed(self):
        self.blocks[0]["t"] = -0.4
        self.assertTrue(judge_carry(self.blocks, self.states, self.events)[0])

    def test_missing_or_moving_block_cannot_count_as_stable(self):
        self.assertFalse(judge_carry(self.blocks[:30] + self.blocks[60:], self.states, self.events)[0])
        self.blocks[50]["x"] += 0.002
        self.assertFalse(judge_carry(self.blocks, self.states, self.events)[0])


class ReportTests(unittest.TestCase):
    def test_only_confirmed_stops_contribute_to_statistics(self):
        incomplete = dict(last_input=0, stopped=None)
        summary = stop_summary([dict(last_input=5.0, stopped=5.7), incomplete])
        self.assertIn("미확인 1건", summary)
        self.assertIn("중앙값 0.700초", summary)
        self.assertNotIn("중앙값", stop_summary([incomplete]))

    def test_example_uses_all_original_trials(self):
        output = subprocess.check_output(
            [sys.executable, "-X", "utf8", str(ROOT / "recorder/report.py"), str(ROOT / "examples/trials.zip")],
            text=True, encoding="utf-8",
        )
        self.assertIn("성공 5 / 5, 한 번에 옮긴 것 4", output)
        self.assertIn("손 가려짐 3회", output)
        self.assertIn("전체 기록 8개 · 정지 요청 13건 · 정지 확인 13건 · 미확인 0건", output)
        self.assertIn("중앙값 0.678초", output)
        self.assertIn("0.565 ~ 0.814초", output)

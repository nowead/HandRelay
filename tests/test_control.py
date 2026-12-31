import math
import unittest

from sim.workcell import GRASP_Z
from teleop.control import ControlConfig, HandController
from teleop.protocol import HandFrame


def frame(x=0.5, y=0.4, pinch=0.4, space=False, height=0, visible=True):
    return HandFrame(visible=visible, space=space, x=x, y=y, pinch=pinch, height=height)


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.control = HandController()

    def resume(self, now=0):
        self.assertEqual(self.control.on_hand(frame(space=True), now).kind, "resume")

    def test_requires_visible_hand_and_new_space_press(self):
        self.assertIsNone(self.control.on_hand(frame(space=True, visible=False), 0))
        self.assertIsNone(self.control.on_hand(frame(space=True), 10))
        self.assertEqual(self.control.tick(20), (None, None))
        self.control.on_hand(frame(), 30)
        self.resume(40)
        self.assertEqual(self.control.tick(50), ((0.0, 0.0, 0.0), None))

    def test_timeout_includes_zero_timestamp_and_fires_once(self):
        self.resume()
        self.assertIsNotNone(self.control.tick(200_000_000)[0])
        velocity, event = self.control.tick(200_000_001)
        self.assertIsNone(velocity)
        self.assertEqual((event.kind, event.reason, event.last_input_ns), ("stop", "hand_lost", 0))
        self.assertEqual(self.control.tick(300_000_000), (None, None))

    def test_packet_between_deadline_and_next_tick_cannot_suppress_stop(self):
        self.resume()
        self.control.on_hand(frame(), 10_000_000)
        event = self.control.on_hand(frame(space=True, pinch=0.1), 211_000_000)
        self.assertEqual((event.reason, event.last_input_ns), ("hand_lost", 10_000_000))
        self.assertIsNone(self.control.on_hand(frame(space=True), 220_000_000))
        self.assertFalse(self.control.active)

    def test_jump_keeps_last_good_timestamp_and_resume_reanchors(self):
        self.resume()
        self.control.on_hand(frame(x=0.55, height=1), 10)
        event = self.control.on_hand(frame(x=0.9, pinch=0.1), 20)
        self.assertEqual((event.reason, event.last_input_ns), ("hand_jumped", 10))
        self.assertIsNone(self.control.tick(30)[0])
        self.assertEqual(self.control.on_hand(frame(x=0.1, space=True), 40).kind, "resume")
        self.assertEqual(self.control.tick(50)[0], (0.0, 0.0, 0.0))

    def test_axis_mapping_lag_and_speed_limits(self):
        self.resume()
        self.control.on_hand(frame(x=0.51, y=0.38), 1)
        (vx, vy, _), _ = self.control.tick(2)
        self.assertAlmostEqual(vx, 0.048)
        self.assertAlmostEqual(vy, -0.024)
        for i in range(2, 6):
            self.control.on_hand(frame(x=0.5 + 0.08 * i, y=0.38), i * 10)
        self.assertAlmostEqual(math.hypot(*self.control.remaining), 0.1)
        self.assertAlmostEqual(math.hypot(*self.control.tick(60)[0][:2]), 0.25)

    def test_jump_threshold_allows_exactly_fifteen_percent(self):
        self.control.on_hand(frame(x=0.51, space=True), 0)
        self.assertIsNone(self.control.on_hand(frame(x=0.66), 10))
        self.assertTrue(self.control.active)
        self.assertEqual(self.control.on_hand(frame(x=0.81001), 20).reason, "hand_jumped")

    def test_no_descent_without_tf_or_below_floor(self):
        self.resume()
        self.control.on_hand(frame(height=-1), 1)
        self.assertEqual(self.control.tick(2)[0][2], 0.0)
        self.assertEqual(self.control.tick(3, GRASP_Z - 0.01)[0][2], 0.0)
        self.assertAlmostEqual(self.control.tick(4, GRASP_Z + 0.01)[0][2], -0.04)
        self.control.on_hand(frame(height=1), 5)
        self.assertEqual(self.control.tick(6)[0][2], 0.08)
        self.control.on_hand(frame(visible=False), 7)
        self.assertEqual(self.control.tick(8)[0][2], 0.0)

    def test_resume_cannot_drop_block_and_missing_hand_resets_streak(self):
        self.resume()
        self.assertEqual(self.control.on_hand(frame(pinch=0.1), 1).kind, "close")
        for i, visible in enumerate([True, True, False, True, True], 2):
            self.assertIsNone(self.control.on_hand(frame(pinch=0.7, visible=visible), i))
        self.control.tick(300_000_000)
        self.resume(300_000_001)
        for i in range(4):
            self.assertIsNone(self.control.on_hand(frame(pinch=0.7), 300_000_002 + i))

    def test_bad_replay_input_cannot_extend_control_or_send_invalid_speed(self):
        self.resume()
        self.assertIsNone(self.control.on_hand(frame(pinch=0.1, x=math.nan), 180_000_000))
        self.assertEqual(self.control.tick(190_000_000)[0], (0.0, 0.0, 0.0))
        self.assertEqual(self.control.tick(210_000_000)[1].reason, "hand_lost")

    def test_invalid_parameters_are_rejected_at_startup(self):
        for values in ({"kp": 0}, {"max_speed": -1}, {"hand_timeout": math.inf}, {"pinch_close": 0.5}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                ControlConfig(**values)

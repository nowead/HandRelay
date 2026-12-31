import unittest

from examples.compare_pinch import carry2, openings
from teleop.pinch import PinchFilter


class PinchTests(unittest.TestCase):
    def test_requires_three_open_observations_in_a_row(self):
        pinch = PinchFilter()
        frames = [0.1, 0.2, 0.6, 0.7, 0.5, 0.6, 0.7, 0.8, 0.8]
        results = [pinch.update(value) for value in frames]
        self.assertEqual(results, ["close", None, None, None, None, None, None, "open", None])

    def test_cannot_open_after_resume_without_a_new_close(self):
        pinch = PinchFilter()
        pinch.update(0.1)
        pinch.reset()
        for value in [0.8, 0.8, 0.8, 0.3]:
            self.assertIsNone(pinch.update(value))
        self.assertEqual(pinch.update(0.29), "close")

    def test_missing_hand_interrupts_the_open_sequence(self):
        pinch = PinchFilter()
        pinch.update(0.1)
        for value in [0.8, 0.8, None, 0.8, 0.8]:
            self.assertIsNone(pinch.update(value))
        self.assertEqual(pinch.update(0.8), "open")

    def test_unavailable_gripper_does_not_consume_command(self):
        pinch = PinchFilter()
        self.assertIsNone(pinch.update(0.1, ready=False))
        self.assertEqual(pinch.update(0.1), "close")

    def test_carry2_regression(self):
        hands, recorded = carry2()
        self.assertEqual([t for t, _ in openings(hands, 1)], recorded)
        self.assertEqual(len(recorded), 8)
        self.assertEqual(len(openings(hands, 2)), 4)
        self.assertEqual(openings(hands), [(39.345, 66), (48.848, 64), (55.951, 79)])

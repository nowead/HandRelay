import json
import unittest

from teleop.protocol import HandFrame, MAX_PACKET_BYTES, PacketStream


def packet(seq=1, **fields):
    values = dict(seq=seq, hand=True, x=0.52, y=0.31, pinch=0.62, height=0, space=False)
    return json.dumps({**values, **fields}).encode()


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.stream = PacketStream()

    def test_visible_and_hidden_packets(self):
        hand = self.stream.accept(packet(height=-1), 0)
        self.assertEqual(hand, HandFrame(visible=True, space=False, x=0.52, y=0.31, pinch=0.62, height=-1))
        missing = b'{"seq":2,"hand":false,"space":true}'
        self.assertEqual(self.stream.accept(missing, 0.01), HandFrame(visible=False, space=True))

    def test_malformed_packet_cannot_advance_sequence(self):
        for data in [b"{", b"\xff", b"[]", b"null", b'{"seq":2}', packet(99) + b" " * MAX_PACKET_BYTES]:
            with self.subTest(data=data[:20]):
                self.assertIsNone(self.stream.accept(data, 0))
        self.assertIsNotNone(self.stream.accept(packet(1), 0.02))

    def test_no_silent_type_conversion_or_nonfinite_motion(self):
        for fields in [
            {"space": "false"}, {"hand": 1}, {"seq": True}, {"seq": -1}, {"seq": 1.5},
            {"height": True}, {"height": 2}, {"height": 0.5}, {"x": "0.25"}, {"x": float("nan")},
            {"y": float("inf")}, {"pinch": -0.1}, {"pinch": 10**400}, {"pinch": False},
        ]:
            with self.subTest(fields=fields):
                self.assertIsNone(PacketStream().accept(packet(**fields), 0))

    def test_duplicate_or_late_packets_do_not_extend_restart_deadline(self):
        self.assertIsNotNone(self.stream.accept(packet(30), 1.0))
        self.assertIsNone(self.stream.accept(packet(30), 1.1))
        self.assertIsNone(self.stream.accept(packet(29), 1.49))
        self.assertIsNotNone(self.stream.accept(packet(1), 1.5))
        self.assertIsNotNone(self.stream.accept(packet(2), 1.51))

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from teleop.recording_ready import pending_topics


class PublisherReadinessTests(unittest.TestCase):
    def pending(self, topic, readers, matches):
        publisher = Mock(topic_name=topic)
        publisher.get_subscription_count.return_value = matches
        node = Mock()
        node.get_subscriptions_info_by_topic.return_value = [
            SimpleNamespace(node_name=name) for name in readers
        ]
        result = pending_topics(node, (publisher,))
        node.get_subscriptions_info_by_topic.assert_called_once_with(topic)
        return result

    def test_discovery_alone_is_not_a_connection(self):
        readers = ("console", "hand_bridge", "recorder")
        topic = "/handrelay/events"
        self.assertEqual(self.pending(topic, readers, 2), [topic])
        self.assertEqual(self.pending(topic, readers, 3), [])

    def test_an_unrelated_reader_cannot_replace_the_recorder_or_controller(self):
        topic = "/hand"
        self.assertEqual(self.pending(topic, ["debug", "hand_teleop"], 2), [topic])
        self.assertEqual(self.pending(topic, ["debug", "recorder"], 2), [topic])
        self.assertEqual(self.pending(topic, ["hand_teleop", "recorder"], 2), [])

    def test_command_stream_is_checked_independently_of_events(self):
        topic = "/servo_node/delta_twist_cmds"
        self.assertEqual(self.pending(topic, ["servo_node"], 1), [topic])
        self.assertEqual(self.pending(topic, ["servo_node", "recorder"], 2), [])

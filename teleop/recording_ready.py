"""손 입력과 제어 이벤트를 보내는 노드에서 기록기 연결을 확인한다."""


def pending_topics(node, publishers):
    waiting = []
    for publisher in publishers:
        topic = publisher.topic_name
        readers = node.get_subscriptions_info_by_topic(topic)
        names = {reader.node_name for reader in readers}
        # 발견된 노드 수와 DDS가 연결을 마친 구독자 수는 서로 다른 시점에 갱신된다.
        if ("recorder" not in names or (topic == "/hand" and "hand_teleop" not in names)
                or publisher.get_subscription_count() < len(readers)):
            waiting.append(topic)
    return waiting


def serve_recording_status(node, *publishers):
    from std_srvs.srv import Trigger

    def status(request, response):
        waiting = pending_topics(node, publishers)
        response.success = not waiting
        response.message = ", ".join(waiting)
        return response

    node.create_service(Trigger, "~/recording_ready", status)

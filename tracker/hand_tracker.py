"""웹캠에서 손을 찾아 손바닥 위치와 손가락 벌림, 높이 키를 UDP 로 보낸다. Windows 의 Python 으로 실행한다.

켜지면 웹캠을 열지 않고 기다리다가, 콘솔(console/server.py)에서 웹캠을 켜면 그때 연다.
콘솔과 연결이 끊기면 스스로 끝난다.

프레임마다 JSON 한 줄을 보낸다.
  손이 보일 때  {"seq": 12, "hand": true, "x": 0.52, "y": 0.31, "pinch": 0.62, "height": 0, "space": false}
  손이 없을 때  {"seq": 13, "hand": false, "space": false}
x, y 는 손바닥 중심이고 단위는 화면 너비다.
pinch 는 엄지 끝과 검지 끝 사이의 거리를 손 크기로 나눈 값이라, 손이 카메라에서 멀어져도 거의 그대로다.
height 는 영상 창이 앞에 있을 때 W 를 누르고 있으면 1, S 를 누르고 있으면 -1, 아니면 0 이다.
space 는 영상 창이 앞에 있을 때 Space 를 눌렀는가다. 손 제어(teleop/hand_teleop.py)가 재개 신호로 쓴다.
손 제어는 패킷마다 {"active": 조종 중인가, "reason": 마지막으로 멈춘 이유,
"gripper": 집게가 손가락을 따르는가} 로 답하고, 이것을 영상 창에 보여 준다.
영상은 거울처럼 좌우를 뒤집으므로 손을 오른쪽으로 옮기면 x 가 커진다. y 는 아래로 갈수록 커진다.
"""
import argparse
import ctypes
import json
import math
import os
import socket
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)
# 손목(0)과 네 손가락 뿌리(5, 9, 13, 17). 손가락을 접었다 펴도 거의 움직이지 않는 점들이다.
PALM = (0, 5, 9, 13, 17)
WINDOW = "HandRelay tracker (q: close)"
# 이 시간 동안 콘솔에 닿지 않으면 콘솔이 꺼진 것으로 보고 끝낸다 (s)
CONSOLE_TIMEOUT = 5.0
# 이 시간 동안 답이 없으면 손 제어가 꺼진 것으로 본다 (s)
CONTROL_TIMEOUT = 0.5
GRAY = (160, 160, 160)


class ConsoleLink(threading.Thread):
    """0.5초마다 콘솔에 상태를 알리고, 웹캠을 켜야 하는지 답을 받는다."""

    def __init__(self, url: str):
        super().__init__(daemon=True)
        self.url = url + "/api/tracker"
        self.status = {"open": False}
        self.camera = False
        self.last_reply = time.monotonic()
        self.lock = threading.Lock()

    @property
    def lost(self) -> bool:
        return time.monotonic() - self.last_reply > CONSOLE_TIMEOUT

    def run(self) -> None:
        while True:
            self.report()
            time.sleep(0.5)

    def report(self, **event) -> None:
        with self.lock:
            data = json.dumps({**self.status, **event}).encode()
            try:
                with urllib.request.urlopen(self.url, data=data, timeout=2) as reply:
                    self.camera = json.load(reply)["camera"]
                self.last_reply = time.monotonic()
            except OSError:
                pass


def load_model() -> bytes:
    """손 인식 모델을 읽는다. 없으면 한 번 내려받아 가상환경 옆에 둔다."""
    path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HandRelay" / "hand_landmarker.task"
    if not path.exists():
        print(f"손 인식 모델을 내려받는 중: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(MODEL_URL, path)
    return path.read_bytes()


def window_focused() -> bool:
    user32 = ctypes.windll.user32
    return user32.GetForegroundWindow() == user32.FindWindowW(None, WINDOW)


def height_key() -> int:
    """W 를 누르고 있으면 1, S 를 누르고 있으면 -1.

    cv2.waitKey 는 누르고 있는 키를 처음에 0.5초쯤 쉬었다 주고, 한글 입력 상태에서는 ㅈ, ㄴ 으로 준다.
    그래서 키가 눌려 있는지를 Windows 에 직접 묻는다.
    """
    down = lambda key: bool(ctypes.windll.user32.GetAsyncKeyState(ord(key)) & 0x8000)
    return down("W") - down("S")


def space_key() -> bool:
    """Space 가 눌려 있거나, 지난번에 물어본 뒤로 눌린 적이 있는가. 프레임 사이에 짧게 눌러도 놓치지 않는다."""
    return ctypes.windll.user32.GetAsyncKeyState(0x20) != 0


def read_control(sock) -> dict | None:
    """손 제어가 보낸 답 가운데 가장 최근 것. 없으면 None."""
    control = None
    while True:
        try:
            control = json.loads(sock.recv(1024))
        except BlockingIOError:
            return control
        except ConnectionResetError:  # 손 제어가 꺼져 있어 받는 쪽이 없다
            pass


def measure(landmarks, aspect: float) -> tuple[float, float, float]:
    """손바닥 중심 (x, y) 를 화면 너비 단위로, 손가락 벌림을 손 크기에 대한 비율로 돌려준다. aspect 는 높이 / 너비."""
    pts = [(landmarks[i].x, landmarks[i].y * aspect) for i in range(21)]
    x = sum(pts[i][0] for i in PALM) / len(PALM)
    y = sum(pts[i][1] for i in PALM) / len(PALM)
    # 손이 기울면 길이와 폭 중 한쪽만 줄어 보이므로 덜 줄어든 쪽을 크기로 쓴다.
    length = math.dist(pts[0], pts[9])
    width = math.dist(pts[5], pts[17])
    return x, y, math.dist(pts[4], pts[8]) / max(length, 1.2 * width)


def draw(frame, landmarks, packet, focused, control, origin) -> None:
    h, w = frame.shape[:2]
    if focused:
        text, color = {0: "W: up   S: down   SPACE: resume", 1: "UP", -1: "DOWN"}[packet.get("height", 0)], (255, 255, 255)
    else:
        text, color = "CLICK THIS WINDOW to use the keys", (0, 165, 255)
    cv2.putText(frame, text, (10, h - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

    active = control is not None and control["active"]
    if control is None:
        text, color = "CONTROL OFF", GRAY
    elif active:
        text, color = "ACTIVE" if control["gripper"] else "ACTIVE. pinch once to use gripper", (0, 255, 0)
    else:
        reason = {"hand_lost": "STOPPED: hand lost. ", "hand_jumped": "STOPPED: hand jumped. "}.get(control["reason"], "")
        text, color = reason + ("press SPACE" if landmarks else "show your hand"), (0, 0, 255) if reason else (255, 255, 255)
    cv2.putText(frame, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
    if landmarks is None:
        return
    for c in vision.HandLandmarksConnections.HAND_CONNECTIONS:
        a, b = landmarks[c.start], landmarks[c.end]
        cv2.line(frame, (int(a.x * w), int(a.y * h)), (int(b.x * w), int(b.y * h)), (0, 255, 0) if active else GRAY, 2)
    center = (int(packet["x"] * w), int(packet["y"] * w))
    if active and origin:
        start = (int(origin[0] * w), int(origin[1] * w))
        cv2.drawMarker(frame, start, (255, 255, 255), cv2.MARKER_CROSS, 24, 2)
        cv2.line(frame, start, center, (255, 255, 255), 1)
    cv2.circle(frame, center, 8, (0, 255, 255), -1)
    thumb, index = landmarks[4], landmarks[8]
    cv2.line(frame, (int(thumb.x * w), int(thumb.y * h)), (int(index.x * w), int(index.y * h)), (0, 165, 255), 3)
    cv2.putText(frame, f"pinch {packet['pinch']:.2f}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 165, 255), 2)


def track(args, link: ConsoleLink) -> None:
    """웹캠을 열고 콘솔이 끄라고 하거나 영상 창이 닫힐 때까지 손 위치를 보낸다."""
    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        link.status = {"open": False, "error": f"웹캠 {args.camera}번을 열 수 없음. 다른 프로그램이 쓰는지 확인"}
        link.report(closed=True)
        return

    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=load_model()),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    print(f"{args.host}:{args.port} 로 보내는 중")

    error = None
    with vision.HandLandmarker.create_from_options(options) as landmarker:
        start = time.monotonic()
        stamp_ms = -1
        seq = 0
        fps = 0.0
        last = start
        control, control_time = None, start
        origin = None  # 재개할 때의 손 위치
        while link.camera and not link.lost:
            ok, frame = cap.read()
            if not ok:
                error = "웹캠에서 영상을 읽지 못함"
                break
            frame = cv2.flip(frame, 1)
            h, w = frame.shape[:2]
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            # 타임스탬프는 반드시 증가해야 한다.
            stamp_ms = max(stamp_ms + 1, int((time.monotonic() - start) * 1000))
            result = landmarker.detect_for_video(image, stamp_ms)

            seq += 1
            landmarks = None
            focused = window_focused()
            space = space_key() and focused
            packet = {"seq": seq, "hand": False, "space": space}
            if result.hand_landmarks:
                landmarks = result.hand_landmarks[0]
                x, y, pinch = measure(landmarks, h / w)
                height = height_key() if focused else 0
                packet = {"seq": seq, "hand": True, "x": x, "y": y, "pinch": pinch, "height": height, "space": space}
            sock.sendto(json.dumps(packet).encode(), (args.host, args.port))

            now = time.monotonic()
            reply = read_control(sock)
            if reply:
                if packet["hand"] and reply["active"] and not (control and control["active"]):
                    origin = (packet["x"], packet["y"])
                control, control_time = reply, now
            elif now - control_time > CONTROL_TIMEOUT:
                control = None
            fps += 0.1 * (1.0 / max(now - last, 1e-3) - fps)
            last = now
            link.status = {"open": True, "hand": packet["hand"], "fps": fps}

            draw(frame, landmarks, packet, focused, control, origin)
            cv2.imshow(WINDOW, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break

    cap.release()
    cv2.destroyAllWindows()
    cv2.waitKey(1)
    link.status = {"open": False, "error": error}
    if link.camera:  # 콘솔이 끈 것이 아니라 여기서 닫았다
        link.report(closed=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="웹캠 손 추적 결과를 UDP 로 보낸다.")
    ap.add_argument("--host", default="127.0.0.1", help="받는 쪽 주소")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--camera", type=int, default=0, help="웹캠 번호")
    ap.add_argument("--console", default="http://127.0.0.1:8800", help="콘솔 주소")
    args = ap.parse_args()

    link = ConsoleLink(args.console)
    link.start()
    print(f"콘솔 {args.console} 에서 웹캠을 켜기를 기다리는 중")
    while not link.lost:
        if link.camera:
            track(args, link)
        time.sleep(0.1)
    print("콘솔과 연결이 끊겨 끝냅니다.")


if __name__ == "__main__":
    main()

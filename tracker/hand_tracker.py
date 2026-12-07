"""웹캠에서 손을 찾아 손바닥 위치를 UDP 로 보낸다. Windows 의 Python 으로 실행한다.

프레임마다 JSON 한 줄을 보낸다.
  손이 보일 때  {"seq": 12, "hand": true, "x": 0.52, "y": 0.31, "size": 0.14}
  손이 없을 때  {"seq": 13, "hand": false}
x, y 는 손바닥 중심, size 는 손 크기이고 단위는 모두 화면 너비다.
영상은 거울처럼 좌우를 뒤집으므로 손을 오른쪽으로 옮기면 x 가 커진다. y 는 아래로 갈수록 커진다.
"""
import argparse
import json
import math
import os
import socket
import sys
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
WINDOW = "HandRelay tracker (q: quit)"


def load_model() -> bytes:
    """손 인식 모델을 읽는다. 없으면 한 번 내려받아 가상환경 옆에 둔다."""
    path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HandRelay" / "hand_landmarker.task"
    if not path.exists():
        print(f"손 인식 모델을 내려받는 중: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(MODEL_URL, path)
    return path.read_bytes()


def measure(landmarks, aspect: float) -> tuple[float, float, float]:
    """손바닥 중심 (x, y) 와 손 크기를 화면 너비 단위로 돌려준다. aspect 는 높이 / 너비."""
    pts = [(landmarks[i].x, landmarks[i].y * aspect) for i in range(21)]
    x = sum(pts[i][0] for i in PALM) / len(PALM)
    y = sum(pts[i][1] for i in PALM) / len(PALM)
    # 손이 기울면 길이와 폭 중 한쪽만 줄어 보이므로 덜 줄어든 쪽을 크기로 쓴다.
    length = math.dist(pts[0], pts[9])
    width = math.dist(pts[5], pts[17])
    return x, y, max(length, 1.2 * width)


def draw(frame, landmarks, center) -> None:
    h, w = frame.shape[:2]
    if landmarks is None:
        cv2.putText(frame, "NO HAND", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        return
    for c in vision.HandLandmarksConnections.HAND_CONNECTIONS:
        a, b = landmarks[c.start], landmarks[c.end]
        cv2.line(frame, (int(a.x * w), int(a.y * h)), (int(b.x * w), int(b.y * h)), (0, 255, 0), 2)
    cv2.circle(frame, (int(center[0] * w), int(center[1] * w)), 8, (0, 255, 255), -1)
    cv2.putText(frame, "TRACKING", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)


def main() -> None:
    ap = argparse.ArgumentParser(description="웹캠 손 추적 결과를 UDP 로 보낸다.")
    ap.add_argument("--host", default="127.0.0.1", help="받는 쪽 주소")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--camera", type=int, default=0, help="웹캠 번호")
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        sys.exit(f"웹캠 {args.camera} 번을 열 수 없습니다. 다른 프로그램이 쓰고 있는지 확인하세요.")

    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=load_model()),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    print(f"{args.host}:{args.port} 로 보내는 중. 종료하려면 영상 창에서 q 를 누르세요.")

    with vision.HandLandmarker.create_from_options(options) as landmarker:
        start = time.monotonic()
        stamp_ms = -1
        seq = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                print("웹캠에서 영상을 읽지 못했습니다.")
                break
            frame = cv2.flip(frame, 1)
            h, w = frame.shape[:2]
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            # 타임스탬프는 반드시 증가해야 한다.
            stamp_ms = max(stamp_ms + 1, int((time.monotonic() - start) * 1000))
            result = landmarker.detect_for_video(image, stamp_ms)

            seq += 1
            packet = {"seq": seq, "hand": False}
            landmarks = center = None
            if result.hand_landmarks:
                landmarks = result.hand_landmarks[0]
                x, y, size = measure(landmarks, h / w)
                center = (x, y)
                packet = {"seq": seq, "hand": True, "x": x, "y": y, "size": size}
            sock.sendto(json.dumps(packet).encode(), (args.host, args.port))

            draw(frame, landmarks, center)
            cv2.imshow(WINDOW, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

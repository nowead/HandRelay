"""콘솔 HTTP 경로와 상태 스트림. 애플리케이션 한 개를 서버 인스턴스에 연결한다."""

import json
import logging
import math
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from console.service import Refused

ROOT = Path(__file__).parent
ASSETS = {
    "/": (ROOT / "index.html", "text/html"),
    "/console.css": (ROOT / "console.css", "text/css"),
    "/console.js": (ROOT / "console.js", "text/javascript"),
}
MAX_BODY = 64 * 1024


class ConsoleServer(ThreadingHTTPServer):
    def __init__(self, address, console):
        self.console = console
        self.actions = {
            "/api/sim/restart": console.api_sim_restart,
            "/api/sim/stop": console.api_sim_stop,
            "/api/hand/start": console.api_hand_start,
            "/api/hand/stop": console.api_hand_stop,
            "/api/camera/start": console.api_camera_start,
            "/api/camera/stop": console.api_camera_stop,
            "/api/record/start": console.api_record_start,
            "/api/record/stop": console.api_record_stop,
            "/api/experiment": console.api_experiment,
            "/api/pick": console.api_pick,
            "/api/replay": console.api_replay,
            "/api/gripper/open": console.api_gripper_open,
            "/api/gripper/close": console.api_gripper_close,
            "/api/block/reset": console.api_block_reset,
            "/api/home": console.api_home,
            "/api/stop": console.api_stop,
        }
        super().__init__(address, Handler)


def invalid_number(value):
    raise ValueError("유한한 숫자가 필요합니다.")


def finite_float(value):
    number = float(value)
    return number if math.isfinite(number) else invalid_number(value)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ASSETS:
            path, kind = ASSETS[url.path]
            self.reply(200, path.read_bytes(), kind)
        elif url.path == "/api/state":
            self.reply(200, self.server.console.state())
        elif url.path == "/api/events":
            self.stream()
        elif url.path == "/api/log":
            program = self.server.console.programs.get(parse_qs(url.query).get("name", [""])[0])
            self.reply(200, program.tail().encode(), "text/plain") if program else self.reply(404, {})
        else:
            self.reply(404, {"error": "없는 주소"})

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            while True:
                self.wfile.write(f"data: {json.dumps(self.server.console.state(), ensure_ascii=False)}\n\n".encode())
                time.sleep(0.2)
        except OSError:  # 화면을 닫았다
            pass

    def do_POST(self):
        port = self.server.server_port
        if self.headers.get("Origin") not in (None, f"http://localhost:{port}", f"http://127.0.0.1:{port}"):
            return self.reply(403, {"error": "다른 사이트에서 온 요청"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size < 0:
                raise ValueError
            if size > MAX_BODY:
                return self.reply(413, {"error": "요청이 너무 큽니다."})
            body = json.loads(self.rfile.read(size) or b"{}", parse_constant=invalid_number, parse_float=finite_float)
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.reply(400, {"error": "JSON 객체가 필요합니다."})

        console = self.server.console
        if self.path == "/api/tracker":
            # 긴 작업이 실행 중이어도 추적기의 생존 신호에는 바로 답한다.
            return self.reply(200, console.on_tracker(body))
        action = self.server.actions.get(self.path)
        if action is None:
            return self.reply(404, {"error": "없는 주소"})
        try:
            with console.lock:
                console.error = None
                action(body)
        except Refused as e:
            return self.reply(409, {"error": str(e)})
        except Exception:
            logging.exception("요청 처리 실패 %s", self.path)
            return self.reply(500, {"error": "요청을 처리하지 못했습니다. 서버 로그를 확인하세요."})
        self.reply(200, {"ok": True})

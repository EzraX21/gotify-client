"""pytest 共享夹具：一个本地假 Gotify 服务器 + 隔离的 HOME。"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional

import pytest


class FakeGotify:
    """极简 Gotify 服务器，记录收到的请求供断言。"""

    def __init__(self) -> None:
        self.requests: List[Dict[str, Any]] = []
        self.status = 200
        self.body: Any = {"id": 42, "appid": 1, "message": "ok"}
        self.headers: Dict[str, str] = {"Content-Type": "application/json"}
        self.health_body: Any = {"health": "green"}
        self.redirect_to: Optional[str] = None
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._make_handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def _make_handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            # HTTP/1.0 每次响应后关连接，避免 keep-alive 把单线程服务器占死
            protocol_version = "HTTP/1.0"

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length)
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": dict(self.headers),
                        "json": json.loads(raw) if raw else None,
                    }
                )
                if outer.redirect_to:
                    self._send(302, b"", {"Location": outer.redirect_to})
                    return
                body = (
                    json.dumps(outer.body).encode()
                    if not isinstance(outer.body, bytes)
                    else outer.body
                )
                self._send(outer.status, body, outer.headers)

            def do_GET(self) -> None:  # noqa: N802
                if self.path.endswith("/health"):
                    body = json.dumps(outer.health_body).encode()
                    self._send(200, body, {"Content-Type": "application/json"})
                    return
                self._send(404, b"not found", {})

            def _send(self, status, body, extra_headers):
                self.send_response(status)
                for key, value in extra_headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        return Handler

    def start(self) -> FakeGotify:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def server():
    fake = FakeGotify().start()
    yield fake
    fake.stop()


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    """把 CONFIG_FILE_PATH 指到临时目录，避免读到真实用户配置。"""
    from gotify_client import cli, client

    config_path = tmp_path / ".gotify-client.json"
    monkeypatch.setattr(client, "CONFIG_FILE_PATH", config_path)
    monkeypatch.setattr(cli, "CONFIG_FILE_PATH", config_path)
    monkeypatch.delenv("GOTIFY_URL", raising=False)
    monkeypatch.delenv("GOTIFY_TOKEN", raising=False)
    monkeypatch.delenv("GOTIFY_STYLE", raising=False)
    return config_path

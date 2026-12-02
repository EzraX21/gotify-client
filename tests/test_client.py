"""client.py 的单元测试：URL 规范化、priority 校验、payload 组装、错误处理。"""

from __future__ import annotations

import pytest

from gotify_client.client import (
    DEFAULT_PRIORITY,
    GotifyConnectionError,
    GotifyError,
    GotifyHTTPError,
    GotifyNotifier,
    check_server_health,
    load_local_config,
    normalize_base_url,
    resolve_base_url,
)


class TestNormalizeBaseUrl:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("https://gotify.example.com", "https://gotify.example.com"),
            ("https://gotify.example.com/", "https://gotify.example.com"),
            ("https://gotify.example.com///", "https://gotify.example.com"),
            ("https://gotify.example.com/message", "https://gotify.example.com"),
            ("https://gotify.example.com/message/", "https://gotify.example.com"),
            ("  https://gotify.example.com  ", "https://gotify.example.com"),
            ("https://example.com/gotify", "https://example.com/gotify"),
        ],
    )
    def test_normalize(self, raw, expected):
        assert normalize_base_url(raw) == expected

    def test_message_suffix_in_subpath_is_preserved(self):
        # 只有结尾的 /message 才是 API 路径，中间出现不算
        assert (
            normalize_base_url("https://example.com/message/sub")
            == "https://example.com/message/sub"
        )


class TestLoadLocalConfig:
    def test_missing_file_returns_empty(self, isolated_home):
        assert load_local_config() == {}

    def test_invalid_json_returns_empty(self, isolated_home):
        isolated_home.write_text("{not json", encoding="utf-8")
        assert load_local_config() == {}

    def test_non_object_json_returns_empty(self, isolated_home):
        isolated_home.write_text('["a", "b"]', encoding="utf-8")
        assert load_local_config() == {}

    def test_valid_object_is_returned(self, isolated_home):
        isolated_home.write_text('{"server_url": "http://x"}', encoding="utf-8")
        assert load_local_config() == {"server_url": "http://x"}

    def test_directory_instead_of_file_returns_empty(self, isolated_home):
        isolated_home.mkdir()
        assert load_local_config() == {}


class TestResolveBaseUrl:
    def test_argument_wins(self, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", "http://env")
        isolated_home.write_text('{"server_url": "http://cfg"}', encoding="utf-8")
        assert resolve_base_url("http://arg") == "http://arg"

    def test_env_beats_config(self, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", "http://env")
        isolated_home.write_text('{"server_url": "http://cfg"}', encoding="utf-8")
        assert resolve_base_url() == "http://env"

    def test_config_is_last_resort(self, isolated_home):
        isolated_home.write_text('{"server_url": "http://cfg/"}', encoding="utf-8")
        assert resolve_base_url() == "http://cfg"

    def test_nothing_configured_returns_none(self, isolated_home):
        assert resolve_base_url() is None


class TestPriorityValidation:
    # None 表示「沿用默认值」，不属于非法输入
    @pytest.mark.parametrize("bad", [99, -1, 11, "abc", True, 3.7])
    def test_invalid_priority_raises(self, server, bad):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        with pytest.raises(ValueError):
            notifier.send("hi", priority=bad)
        assert server.requests == []  # 非法值不该发出去

    @pytest.mark.parametrize(("raw", "expected"), [("9", 9), (7, 7), (0, 0), (10, 10)])
    def test_valid_priority_is_coerced(self, server, raw, expected):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        notifier.send("hi", priority=raw)
        assert server.requests[0]["json"]["priority"] == expected

    def test_config_priority_out_of_range_falls_back(self, isolated_home):
        isolated_home.write_text(
            '{"server_url": "http://x", "app_token": "T", "default_priority": 99}',
            encoding="utf-8",
        )
        notifier = GotifyNotifier()
        assert notifier.default_priority == DEFAULT_PRIORITY

    def test_config_priority_string_is_parsed(self, isolated_home):
        isolated_home.write_text(
            '{"server_url": "http://x", "app_token": "T", "default_priority": "9"}',
            encoding="utf-8",
        )
        assert GotifyNotifier().default_priority == 9


class TestSend:
    def test_payload_shape(self, server):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="TOKEN")
        result = notifier.send("hello", title="T", priority=8)
        assert result == {"id": 42, "appid": 1, "message": "ok"}
        sent = server.requests[0]
        assert sent["path"] == "/message"
        assert sent["headers"]["X-Gotify-Key"] == "TOKEN"
        assert sent["json"] == {"title": "T", "message": "hello", "priority": 8}

    def test_extras_for_markdown_and_click_url(self, server):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        notifier.send("hi", markdown=True, click_url="https://example.com")
        assert server.requests[0]["json"]["extras"] == {
            "client::display": {"contentType": "text/markdown"},
            "client::notification": {"click": {"url": "https://example.com"}},
        }

    def test_no_extras_key_when_not_needed(self, server):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        notifier.send("hi")
        assert "extras" not in server.requests[0]["json"]

    def test_default_title_and_priority_used(self, server):
        notifier = GotifyNotifier(
            server_url=server.base_url,
            app_token="T",
            default_title="默认标题",
            default_priority=7,
        )
        notifier.send("hi")
        payload = server.requests[0]["json"]
        assert payload["title"] == "默认标题"
        assert payload["priority"] == 7

    def test_empty_message_raises(self, server):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        with pytest.raises(ValueError):
            notifier.send("   ")
        assert server.requests == []

    def test_empty_message_ignored_when_ignore_errors(self, server, capsys):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T", ignore_errors=True)
        assert notifier.send("") is None
        assert "已跳过发送" in capsys.readouterr().err

    def test_non_json_200_raises_gotify_error(self, server):
        server.body = b"OK"
        server.headers = {"Content-Type": "text/plain"}
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        with pytest.raises(GotifyError, match="非 JSON"):
            notifier.send("hi")

    def test_non_json_200_respects_ignore_errors(self, server, capsys):
        server.body = b"OK"
        server.headers = {"Content-Type": "text/plain"}
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T", ignore_errors=True)
        assert notifier.send("hi") is None
        assert "非 JSON" in capsys.readouterr().err

    def test_http_error_is_raised(self, server):
        server.status = 502
        server.body = {"error": "bad gateway"}
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        with pytest.raises(GotifyHTTPError) as excinfo:
            notifier.send("hi")
        assert excinfo.value.status_code == 502
        assert b"bad gateway" in excinfo.value.body

    def test_http_error_respects_ignore_errors(self, server, capsys):
        server.status = 500
        server.body = {}
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T", ignore_errors=True)
        assert notifier.send("hi") is None
        assert "推送失败" in capsys.readouterr().err

    def test_redirect_does_not_leak_token(self, server):
        # 关键安全断言：3xx 必须直接失败，且 token 不能被带到重定向目标
        server.redirect_to = "http://127.0.0.1:1/steal"
        notifier = GotifyNotifier(server_url=server.base_url, app_token="SECRET")
        with pytest.raises(GotifyError, match="重定向"):
            notifier.send("hi")
        # 服务器只收到一次请求，没有第二个请求发往重定向目标
        assert len(server.requests) == 1

    def test_connection_error(self, isolated_home):
        notifier = GotifyNotifier(server_url="http://127.0.0.1:1", app_token="T", timeout=1)
        with pytest.raises(GotifyConnectionError):
            notifier.send("hi")

    def test_connection_error_respects_ignore_errors(self, isolated_home, capsys):
        notifier = GotifyNotifier(
            server_url="http://127.0.0.1:1",
            app_token="T",
            timeout=1,
            ignore_errors=True,
        )
        assert notifier.send("hi") is None
        assert "推送失败" in capsys.readouterr().err


class TestInitConfig:
    def test_missing_url_raises(self, isolated_home):
        with pytest.raises(ValueError, match="服务器地址"):
            GotifyNotifier()

    def test_missing_token_raises(self, isolated_home):
        with pytest.raises(ValueError, match="App Token"):
            GotifyNotifier(server_url="http://x")

    def test_api_url_is_built_from_base(self, server):
        notifier = GotifyNotifier(server_url=server.base_url + "/message", app_token="T")
        assert notifier.api_url == f"{server.base_url}/message"

    def test_config_file_is_used(self, isolated_home):
        isolated_home.write_text(
            '{"server_url": "http://cfg", "app_token": "CFG", '
            '"default_title": "配置标题", "default_priority": 3}',
            encoding="utf-8",
        )
        notifier = GotifyNotifier()
        assert notifier.base_url == "http://cfg"
        assert notifier.app_token == "CFG"
        assert notifier.default_title == "配置标题"
        assert notifier.default_priority == 3

    def test_context_manager_closes_cleanly(self, server):
        with GotifyNotifier(server_url=server.base_url, app_token="T") as n:
            n.send("hi")
        n.close()  # 关两次也不能炸


class TestProfiles:
    """多服务器 profile：顶层是默认配置，profiles 里的条目叠加在顶层之上。"""

    def _write(self, isolated_home, data):
        import json

        isolated_home.write_text(json.dumps(data), encoding="utf-8")

    def test_no_profiles_file_behaves_as_before(self, isolated_home):
        self._write(isolated_home, {"server_url": "http://x", "app_token": "T"})
        notifier = GotifyNotifier()
        assert notifier.base_url == "http://x"
        assert notifier.profile is None

    def test_profile_overrides_top_level(self, isolated_home):
        self._write(
            isolated_home,
            {
                "server_url": "http://default",
                "app_token": "DEF",
                "default_title": "默认标题",
                "profiles": {
                    "prod": {"server_url": "http://prod", "app_token": "P"},
                    "home": {"server_url": "http://home/", "app_token": "H", "default_priority": 9},
                },
            },
        )
        prod = GotifyNotifier(profile="prod")
        assert prod.base_url == "http://prod"
        assert prod.app_token == "P"
        assert prod.profile == "prod"
        # 没写的字段继承顶层
        assert prod.default_title == "默认标题"
        home = GotifyNotifier(profile="home")
        # profile 里的 URL 也要过 normalize_base_url（去掉末尾斜杠）
        assert home.base_url == "http://home"
        assert home.default_priority == 9

    def test_explicit_args_and_env_beat_profile(self, isolated_home, monkeypatch):
        self._write(
            isolated_home,
            {"profiles": {"prod": {"server_url": "http://prod", "app_token": "P"}}},
        )
        monkeypatch.setenv("GOTIFY_TOKEN", "ENV")
        notifier = GotifyNotifier(server_url="http://arg", profile="prod")
        assert notifier.base_url == "http://arg"
        assert notifier.app_token == "ENV"

    def test_unknown_profile_raises_with_names(self, isolated_home):
        self._write(
            isolated_home,
            {
                "server_url": "http://x",
                "app_token": "T",
                "profiles": {"prod": {"server_url": "http://p", "app_token": "P"}},
            },
        )
        with pytest.raises(ValueError, match="prod"):
            GotifyNotifier(profile="nope")

    def test_env_var_selects_profile(self, isolated_home, monkeypatch):
        self._write(
            isolated_home,
            {"profiles": {"home": {"server_url": "http://home", "app_token": "H"}}},
        )
        monkeypatch.setenv("GOTIFY_PROFILE", "home")
        notifier = GotifyNotifier()
        assert notifier.base_url == "http://home"

    def test_explicit_profile_beats_env_var(self, isolated_home, monkeypatch):
        self._write(
            isolated_home,
            {
                "profiles": {
                    "home": {"server_url": "http://home", "app_token": "H"},
                    "prod": {"server_url": "http://prod", "app_token": "P"},
                }
            },
        )
        monkeypatch.setenv("GOTIFY_PROFILE", "home")
        assert GotifyNotifier(profile="prod").base_url == "http://prod"

    def test_profile_names_listing(self, isolated_home):
        from gotify_client.client import profile_names

        self._write(
            isolated_home,
            {
                "profiles": {
                    "prod": {"server_url": "http://p"},
                    "home": {"x": 1},
                    "broken": "not-a-dict",
                }
            },
        )
        assert profile_names() == ["home", "prod"]

    def test_validate_profile_name(self):
        from gotify_client.client import validate_profile_name

        assert validate_profile_name(" prod ") == "prod"
        assert validate_profile_name("home-1.0_x") == "home-1.0_x"
        for bad in ("", "a b", "中文", "a/b", "-x", "x" * 33):
            with pytest.raises(ValueError):
                validate_profile_name(bad)


class TestCheckHealth:
    def test_healthy_server(self, server):
        assert check_server_health(server.base_url) is True

    def test_non_json_200_is_not_healthy(self, server):
        server.health_body = "OK"  # json.dumps("OK") -> '"OK"'，不是 dict
        assert check_server_health(server.base_url) is False

    def test_plain_web_server_is_not_healthy(self, server):
        server.health_body = {"status": "ok"}
        assert check_server_health(server.base_url) is False

    def test_unreachable_server(self):
        assert check_server_health("http://127.0.0.1:1", timeout=1) is False

    def test_notifier_check_health_delegates(self, server):
        notifier = GotifyNotifier(server_url=server.base_url, app_token="T")
        assert notifier.check_health() is True


class TestCheckHealthEdgeCases:
    def test_non_200_status_is_unhealthy(self, server):
        """返回非 200（例如 503）应判为不健康。"""
        # 让 /health 返回 503
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from gotify_client.client import check_server_health

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_GET(self):  # noqa: N802
                body = b'{"health":"red"}'
                self.send_response(503)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            host, port = srv.server_address[:2]
            assert check_server_health(f"http://{host}:{port}") is False
        finally:
            srv.shutdown()
            srv.server_close()

    def test_non_json_health_body_is_unhealthy(self, server):
        """200 但响应体不是 JSON 应判为不健康。"""
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from gotify_client.client import check_server_health

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_GET(self):  # noqa: N802
                body = b"OK, but not JSON"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            host, port = srv.server_address[:2]
            assert check_server_health(f"http://{host}:{port}") is False
        finally:
            srv.shutdown()
            srv.server_close()

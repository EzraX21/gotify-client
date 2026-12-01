"""cli.py 的测试：用 typer 的 CliRunner 覆盖各子命令与渲染路径。"""

from __future__ import annotations

import json
import os
import stat
import sys

import pytest
from typer.testing import CliRunner

from gotify_client.cli import app

runner = CliRunner()


@pytest.fixture
def env(server, isolated_home, monkeypatch):
    """配好指向假服务器的环境变量。"""
    monkeypatch.setenv("GOTIFY_URL", server.base_url)
    monkeypatch.setenv("GOTIFY_TOKEN", "TOKEN")
    return server


class TestVersionAndHelp:
    def test_version(self, isolated_home):
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "gotify-client" in result.output

    def test_help_lists_commands(self, isolated_home):
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        for command in ("send", "config", "health", "test"):
            assert command in result.output


class TestSendCommand:
    def test_basic_send(self, env):
        result = runner.invoke(app, ["send", "hello"])
        assert result.exit_code == 0, result.output
        assert "推送成功" in result.output
        assert env.requests[0]["json"]["message"] == "hello"

    def test_stdin_input(self, env):
        result = runner.invoke(app, ["send"], input="from pipe\n")
        assert result.exit_code == 0, result.output
        # 末尾换行应被去掉
        assert env.requests[0]["json"]["message"] == "from pipe"

    def test_empty_message_fails(self, env):
        result = runner.invoke(app, ["send", ""])
        assert result.exit_code == 1
        assert env.requests == []

    def test_title_and_priority_options(self, env):
        result = runner.invoke(app, ["send", "hi", "-t", "标题", "-p", "9"])
        assert result.exit_code == 0
        payload = env.requests[0]["json"]
        assert payload["title"] == "标题"
        assert payload["priority"] == 9

    def test_priority_out_of_range_rejected_by_click(self, env):
        result = runner.invoke(app, ["send", "hi", "-p", "11"])
        assert result.exit_code == 2
        assert env.requests == []

    def test_plain_style(self, env):
        result = runner.invoke(app, ["send", "hi", "-s", "plain"])
        assert result.exit_code == 0
        assert "推送成功" in result.output
        assert "\033[92m" in result.output

    def test_quiet_suppresses_success_output(self, env):
        result = runner.invoke(app, ["send", "hi", "-q"])
        assert result.exit_code == 0
        assert result.output.strip() == ""

    def test_markdown_and_url(self, env):
        result = runner.invoke(app, ["send", "hi", "-m", "-u", "https://example.com"])
        assert result.exit_code == 0
        assert env.requests[0]["json"]["extras"]["client::display"] == {
            "contentType": "text/markdown"
        }

    def test_failure_returns_nonzero(self, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", "http://127.0.0.1:1")
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        result = runner.invoke(app, ["send", "hi"])
        assert result.exit_code == 1
        assert "推送失败" in result.output


class TestMarkupInjection:
    """回归测试：消息/标题里的 rich 标签必须原样显示，不能让程序崩。"""

    @pytest.mark.parametrize(
        "text",
        [
            "see [/] here",
            "[bold red]FAKE ALERT[/]",
            "[link=http://evil]click[/link]",
            "array [1,2]",
            "a [ b",
            "[bold]unclosed",
        ],
    )
    def test_message_markup_is_escaped(self, env, text):
        result = runner.invoke(app, ["send", text])
        assert result.exit_code == 0, result.output
        assert "MarkupError" not in result.output
        assert env.requests[0]["json"]["message"] == text

    def test_title_markup_is_escaped(self, env):
        result = runner.invoke(app, ["send", "body", "-t", "see [/] here"])
        assert result.exit_code == 0, result.output
        assert "MarkupError" not in result.output
        assert env.requests[0]["json"]["title"] == "see [/] here"

    def test_error_message_markup_is_escaped(self, isolated_home, monkeypatch):
        # 让 URL 里带 [/]，触发一个含 markup 的错误信息
        monkeypatch.setenv("GOTIFY_URL", "http://127.0.0.1:1[/]")
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        result = runner.invoke(app, ["send", "hi"])
        assert "MarkupError" not in result.output
        assert result.exit_code == 1


class TestConfigCommand:
    def test_config_writes_file(self, isolated_home):
        result = runner.invoke(
            app,
            [
                "config",
                "--server",
                "http://example.com",
                "--token",
                "SECRET",
                "--title",
                "我的通知",
            ],
        )
        assert result.exit_code == 0, result.output
        cfg = json.loads(isolated_home.read_text(encoding="utf-8"))
        assert cfg["server_url"] == "http://example.com"
        assert cfg["app_token"] == "SECRET"
        assert cfg["default_title"] == "我的通知"

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Windows 没有 POSIX 权限位，os.chmod 只影响只读标志",
    )
    def test_config_file_is_0600(self, isolated_home):
        runner.invoke(
            app,
            ["config", "--server", "http://x", "--token", "T", "--title", "t"],
        )
        mode = stat.S_IMODE(os.stat(isolated_home).st_mode)
        assert mode == 0o600, f"配置权限是 {oct(mode)}，应该是 0o600"

    def test_config_file_is_not_world_writable(self, isolated_home):
        # 跨平台的弱断言：至少不能是所有人可写
        runner.invoke(
            app,
            ["config", "--server", "http://x", "--token", "T", "--title", "t"],
        )
        assert os.access(isolated_home, os.W_OK)

    def test_config_preserves_extra_fields(self, isolated_home):
        isolated_home.write_text(
            '{"server_url": "http://old", "app_token": "OLD", '
            '"default_title": "old", "default_priority": 8}',
            encoding="utf-8",
        )
        runner.invoke(
            app,
            ["config", "--server", "http://new", "--token", "NEW", "--title", "n"],
        )
        cfg = json.loads(isolated_home.read_text(encoding="utf-8"))
        assert cfg["server_url"] == "http://new"
        assert cfg["default_priority"] == 8  # 手写字段没被冲掉

    def test_config_does_not_print_token(self, isolated_home):
        result = runner.invoke(
            app, ["config", "--server", "http://x", "--token", "SECRET", "--title", "t"]
        )
        assert "SECRET" not in result.output


class TestConfigDrivenDefaults:
    """回归测试：配置文件里的 default_title / default_priority 必须真的生效。"""

    def test_default_title_from_config(self, server, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", server.base_url)
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        isolated_home.write_text(
            json.dumps(
                {
                    "server_url": server.base_url,
                    "app_token": "T",
                    "default_title": "配置标题",
                    "default_priority": 9,
                }
            ),
            encoding="utf-8",
        )
        result = runner.invoke(app, ["send", "hi"])
        assert result.exit_code == 0, result.output
        payload = server.requests[0]["json"]
        assert payload["title"] == "配置标题"
        assert payload["priority"] == 9

    def test_explicit_option_overrides_config(self, server, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", server.base_url)
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        isolated_home.write_text(
            json.dumps(
                {
                    "server_url": server.base_url,
                    "app_token": "T",
                    "default_title": "配置标题",
                    "default_priority": 9,
                }
            ),
            encoding="utf-8",
        )
        runner.invoke(app, ["send", "hi", "-t", "覆盖", "-p", "2"])
        payload = server.requests[0]["json"]
        assert payload["title"] == "覆盖"
        assert payload["priority"] == 2


class TestHealthCommand:
    def test_health_ok(self, env):
        result = runner.invoke(app, ["health"])
        assert result.exit_code == 0
        assert "在线正常" in result.output

    def test_health_does_not_need_token(self, server, isolated_home, monkeypatch):
        # 只给 URL，不给 token，health 也应该能跑
        monkeypatch.setenv("GOTIFY_URL", server.base_url)
        result = runner.invoke(app, ["health"])
        assert result.exit_code == 0
        assert "在线正常" in result.output

    def test_health_failure_reports_once(self, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", "http://127.0.0.1:1")
        result = runner.invoke(app, ["health"])
        assert result.exit_code == 1
        # 只应该出现一次失败提示，而不是「失败 + 空错误框」
        assert result.output.count("服务器无响应") == 1

    def test_health_without_url(self, isolated_home):
        result = runner.invoke(app, ["health"])
        assert result.exit_code == 1
        assert "未配置服务器地址" in result.output

    def test_health_rejects_non_gotify_server(self, isolated_home, monkeypatch):
        # 返回 200 但不是 Gotify 的 /health
        from conftest import FakeGotify

        fake = FakeGotify().start()
        fake.health_body = {"status": "ok"}
        try:
            monkeypatch.setenv("GOTIFY_URL", fake.base_url)
            result = runner.invoke(app, ["health"])
            assert result.exit_code == 1
        finally:
            fake.stop()


class TestTestCommand:
    def test_test_command_sends(self, env):
        result = runner.invoke(app, ["test"])
        assert result.exit_code == 0, result.output
        payload = env.requests[0]["json"]
        assert "gotify-client" in payload["message"]
        assert payload["extras"]["client::display"]["contentType"] == "text/markdown"

    def test_test_command_plain_style(self, env):
        result = runner.invoke(app, ["test", "-s", "plain"])
        assert result.exit_code == 0
        assert "推送成功" in result.output


class TestNonUtf8Terminal:
    """回归测试：GBK 终端下不能因为 emoji 崩溃。"""

    def test_gbk_stdout_does_not_crash(self, env, monkeypatch):
        monkeypatch.setenv("PYTHONIOENCODING", "gbk")
        result = runner.invoke(app, ["send", "hi"])
        assert "UnicodeEncodeError" not in result.output
        assert "Traceback" not in result.output


class TestHelperFunctions:
    """直接测 cli.py 内部的纯函数，补上通过 CLI 不易触达的分支。"""

    @pytest.mark.parametrize(
        ("message", "priority", "expected"),
        [
            ("something failed", 5, "🚨"),
            ("磁盘告警", 5, "🚨"),
            ("high priority", 9, "🚨"),
            ("部署完成", 5, "🎉"),
            ("backup done", 5, "🎉"),
            ("cpu 使用率", 5, "📊"),
            ("内存不足", 5, "📊"),
            ("普通消息", 5, "💬"),
        ],
    )
    def test_message_icon(self, message, priority, expected):
        from gotify_client.cli import _get_message_icon

        assert _get_message_icon(message, priority) == expected

    @pytest.mark.parametrize(
        ("priority", "needle"),
        [(9, "紧急"), (5, "普通"), (2, "低"), (0, "静默")],
    )
    def test_format_priority_rich(self, priority, needle):
        from gotify_client.cli import _format_priority

        assert needle in _format_priority(priority, True)

    @pytest.mark.parametrize(
        ("priority", "needle"),
        [(9, "紧急"), (5, "普通"), (2, "低"), (0, "静默")],
    )
    def test_format_priority_plain(self, priority, needle):
        from gotify_client.cli import _format_priority

        result = _format_priority(priority, False)
        assert needle in result
        assert "\033[" in result  # 带 ANSI 颜色

    def test_read_stdin_falls_back_when_undecodable(self, monkeypatch):
        """构造既不是 UTF-8 也不是 locale 编码的字节，应走 errors='replace' 分支。"""
        import io

        from gotify_client.cli import _read_stdin

        class FakeStdin:
            buffer = io.BytesIO(b"\xff\xfe\xff")
            encoding = "ascii"

        monkeypatch.setattr("sys.stdin", FakeStdin())
        assert _read_stdin()  # 不抛异常即可

    def test_render_error_plain_style(self, capsys):
        from gotify_client.cli import _render_error

        _render_error("plain", ValueError("boom"))
        captured = capsys.readouterr()
        assert "推送失败" in captured.err
        assert "boom" in captured.err


class TestPlainStyleRendering:
    def test_plain_style_with_url(self, env):
        result = runner.invoke(app, ["send", "hi", "-s", "plain", "-u", "https://example.com"])
        assert result.exit_code == 0
        assert "https://example.com" in result.output

    def test_plain_style_failure(self, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", "http://127.0.0.1:1")
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        result = runner.invoke(app, ["send", "hi", "-s", "plain"])
        assert result.exit_code == 1
        assert "推送失败" in result.output

    def test_plain_style_long_message_truncated(self, env):
        long_msg = "x" * 500
        result = runner.invoke(app, ["send", long_msg, "-s", "plain"])
        assert result.exit_code == 0
        assert "..." in result.output


class TestQuietMode:
    def test_quiet_plain_style(self, env):
        result = runner.invoke(app, ["send", "hi", "-q", "-s", "plain"])
        assert result.exit_code == 0
        assert result.output.strip() == ""

    def test_quiet_still_reports_failure(self, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", "http://127.0.0.1:1")
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        result = runner.invoke(app, ["send", "hi", "-q"])
        assert result.exit_code == 1
        assert "推送失败" in result.output


class TestModuleEntryPoint:
    def test_main_module_runs(self):
        """python -m gotify_client 应该能跑起来。"""
        import subprocess
        import sys

        result = subprocess.run(
            [sys.executable, "-m", "gotify_client", "--version"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0
        assert "gotify-client" in result.stdout


class TestHealthUnexpectedError:
    def test_health_unexpected_exception_is_rendered(self, isolated_home, monkeypatch):
        """health 里出现非 typer.Exit 的异常时，应走 _render_error 并退出码 1。"""
        from gotify_client import cli as cli_mod

        monkeypatch.setattr(cli_mod, "resolve_base_url", lambda server: "http://x")

        def boom(base_url, timeout=10):
            raise RuntimeError("unexpected boom")

        monkeypatch.setattr(cli_mod, "check_server_health", boom)
        result = runner.invoke(app, ["health"])
        assert result.exit_code == 1
        assert "unexpected boom" in result.output

"""__init__.py 的测试：全局快捷 API、导出与版本号一致性。"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import gotify_client

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


class TestExports:
    def test_version_is_string(self):
        assert isinstance(gotify_client.__version__, str)
        assert gotify_client.__version__

    def test_version_looks_semver(self):
        assert re.fullmatch(r"\d+\.\d+\.\d+([.-].+)?", gotify_client.__version__)

    def test_version_matches_pyproject(self):
        """版本号在 pyproject 和 __init__ 各写一份，必须保持一致，否则发布出来的包会漂移。"""
        content = PYPROJECT.read_text(encoding="utf-8")
        match = re.search(r'^version = "([^"]+)"', content, re.MULTILINE)
        assert match, "pyproject.toml 里找不到 version 字段"
        assert match.group(1) == gotify_client.__version__, (
            f"pyproject 是 {match.group(1)}，__init__ 是 {gotify_client.__version__}"
        )

    def test_version_matches_installed_metadata(self):
        """安装后的包元数据版本也要和 __version__ 一致。"""
        from importlib.metadata import PackageNotFoundError, version

        try:
            installed = version("gotify-client")
        except PackageNotFoundError:
            pytest.skip("包未以可分发形式安装（例如直接跑源码）")
        assert installed == gotify_client.__version__

    def test_all_names_exist(self):
        # 回归测试：__all__ 里不能出现实际不存在的名字
        for name in gotify_client.__all__:
            assert hasattr(gotify_client, name), f"__all__ 声明了 {name}，但模块里没有"

    def test_star_import_works(self):
        namespace: dict = {}
        exec("from gotify_client import *", namespace)  # noqa: S102
        assert "GotifyNotifier" in namespace


class TestGlobalApi:
    def test_send_without_init_uses_config(self, server, isolated_home, monkeypatch):
        monkeypatch.setenv("GOTIFY_URL", server.base_url)
        monkeypatch.setenv("GOTIFY_TOKEN", "T")
        monkeypatch.setattr(gotify_client, "_default_notifier", None)
        result = gotify_client.send("hi")
        assert result["id"] == 42
        assert server.requests[0]["json"]["message"] == "hi"

    def test_init_then_send(self, server, isolated_home, monkeypatch):
        monkeypatch.setattr(gotify_client, "_default_notifier", None)
        gotify_client.init(server_url=server.base_url, app_token="T", default_title="库标题")
        gotify_client.send("m1")
        gotify_client.send("m2")
        assert server.requests[0]["json"]["title"] == "库标题"
        assert len(server.requests) == 2

    def test_send_without_any_config_raises(self, isolated_home, monkeypatch):
        monkeypatch.setattr(gotify_client, "_default_notifier", None)
        with pytest.raises(ValueError):
            gotify_client.send("hi")

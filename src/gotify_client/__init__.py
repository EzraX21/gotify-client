"""Gotify 消息推送 Python 客户端工具包。"""

from typing import Any, Dict, Optional

from .client import GotifyNotifier

__version__ = "0.1.1"
__all__ = ["GotifyNotifier", "init", "send"]

_default_notifier: Optional[GotifyNotifier] = None


def init(
    server_url: Optional[str] = None,
    app_token: Optional[str] = None,
    **kwargs: Any,
) -> GotifyNotifier:
    """初始化全局默认推送实例。"""
    global _default_notifier
    _default_notifier = GotifyNotifier(server_url=server_url, app_token=app_token, **kwargs)
    return _default_notifier


def send(
    message: str,
    title: Optional[str] = None,
    priority: Optional[int] = None,
    markdown: bool = False,
    click_url: Optional[str] = None,
    ignore_errors: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """使用全局默认实例发送消息（若未手动调用 init，则自动尝试从环境变量读取配置）。"""
    global _default_notifier
    if _default_notifier is None:
        _default_notifier = GotifyNotifier()

    return _default_notifier.send(
        message=message,
        title=title,
        priority=priority,
        markdown=markdown,
        click_url=click_url,
        ignore_errors=ignore_errors,
    )

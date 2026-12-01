import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import requests

# 本地持久化配置文件路径（默认存放在用户主目录下）
CONFIG_FILE_PATH = Path.home() / ".gotify-client.json"

# Gotify 官方对 priority 的取值范围约束
MIN_PRIORITY = 0
MAX_PRIORITY = 10
DEFAULT_PRIORITY = 5


def _coerce_priority(value: Any, field: str = "priority") -> int:
    """把 priority 归一化为 0~10 的整数，非法值抛 ValueError。

    bool 和浮点一律拒绝（True 会被当成 1、3.7 会被静默截断成 3，都是隐藏 bug）；
    数字字符串（配置文件里手写成 "9"）则接受。
    """
    invalid = ValueError(
        f"{field} 必须是 {MIN_PRIORITY}~{MAX_PRIORITY} 之间的整数，收到: {value!r}"
    )
    if isinstance(value, bool) or isinstance(value, float):
        raise invalid
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.strip().lstrip("+-").isdigit():
        number = int(value.strip())
    else:
        raise invalid
    if not MIN_PRIORITY <= number <= MAX_PRIORITY:
        raise invalid
    return number


def load_local_config() -> Dict[str, Any]:
    """读取本地持久化配置文件。

    返回值:
        dict: 配置字典；如果文件不存在、格式解析失败或内容不是 JSON 对象，返回空字典。
    """
    try:
        data = json.loads(CONFIG_FILE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class GotifyError(RuntimeError):
    """Gotify 客户端自身抛出的可预期错误（响应格式异常、重定向等）。"""


def normalize_base_url(raw_url: str) -> str:
    """把用户填的地址规范化为 Gotify 根地址（去掉末尾斜杠和误填的 /message）。"""
    clean_url = raw_url.strip().rstrip("/")
    if clean_url.endswith("/message"):
        clean_url = clean_url[: -len("/message")]
    return clean_url


def resolve_base_url(server_url: Optional[str] = None) -> Optional[str]:
    """按 显式传参 > 环境变量 > 本地配置文件 的顺序解析服务器地址。"""
    raw_url = server_url or os.getenv("GOTIFY_URL") or load_local_config().get("server_url", "")
    return normalize_base_url(raw_url) if raw_url else None


def check_server_health(base_url: str, timeout: int = 10) -> bool:
    """检查 Gotify 服务器是否在线。

    /health 不需要鉴权，因此这里不构造带 token 的客户端。
    只有返回 200 且响应体是 Gotify 的 JSON（含 health 字段）才算健康，
    避免把任意一个返回 200 的 Web 服务器误判为 Gotify。
    """
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/health", timeout=timeout)
    except requests.exceptions.RequestException:
        return False
    if resp.status_code != 200:
        return False
    try:
        body = resp.json()
    except ValueError:
        return False
    return isinstance(body, dict) and "health" in body


class GotifyNotifier:
    """Gotify 消息推送客户端类。

    配置加载优先级：
        1. 初始化时显式传入的参数 (server_url / app_token)
        2. 系统环境变量 (GOTIFY_URL / GOTIFY_TOKEN)
        3. 本地配置文件 (~/.gotify-client.json)
    """

    def __init__(
        self,
        server_url: Optional[str] = None,
        app_token: Optional[str] = None,
        default_title: Optional[str] = None,
        default_priority: Optional[int] = None,
        timeout: int = 10,
        ignore_errors: bool = False,
    ) -> None:
        """初始化 Gotify 推送客户端。

        参数说明:
            server_url (str, optional): Gotify 服务器地址（如 "https://example.com"）。
            app_token (str, optional): Gotify 应用的 App Token。
            default_title (str, optional): 默认消息标题，默认为 "系统通知"。
            default_priority (int, optional): 默认消息优先级（0~10），默认为 5。
            timeout (int): HTTP 请求超时时间（秒），默认为 10 秒。
            ignore_errors (bool): 是否默认忽略推送异常，默认为 False。
                设为 True 时，网络异常或推送失败仅打印错误提示，不会抛出异常中断主程序。

        异常说明:
            ValueError: 当服务器地址或 App Token 均未提供且环境变量与本地配置也未设置时抛出。
        """
        local_cfg = load_local_config()

        raw_url = server_url or os.getenv("GOTIFY_URL") or local_cfg.get("server_url", "")
        token = app_token or os.getenv("GOTIFY_TOKEN") or local_cfg.get("app_token", "")

        if not raw_url:
            raise ValueError(
                "未找到服务器地址：请传参、设置环境变量 GOTIFY_URL 或运行 `gotify-client config` 配置"
            )
        if not token:
            raise ValueError(
                "未找到 App Token：请传参、设置环境变量 GOTIFY_TOKEN 或运行 `gotify-client config` 配置"
            )

        # 规范化 URL：去除末尾斜杠，提取基础域名并拼接 /message 接口
        self.base_url = normalize_base_url(raw_url)
        self.api_url = f"{self.base_url}/message"

        self.app_token = token
        self.default_title = default_title or local_cfg.get("default_title") or "系统通知"
        raw_priority = (
            default_priority
            if default_priority is not None
            else local_cfg.get("default_priority", DEFAULT_PRIORITY)
        )
        # 配置文件的优先级不可信，非法时静默回落到默认值而不是直接崩溃
        try:
            self.default_priority = _coerce_priority(raw_priority, "default_priority")
        except ValueError:
            self.default_priority = DEFAULT_PRIORITY
        self.timeout = timeout
        self.ignore_errors = ignore_errors

        # 初始化持久化 Session，复用底层 TCP 连接并预置鉴权请求头
        self.session = requests.Session()
        self.session.headers.update(
            {
                "X-Gotify-Key": self.app_token,
                "Content-Type": "application/json",
            }
        )

    def send(
        self,
        message: str,
        title: Optional[str] = None,
        priority: Optional[int] = None,
        markdown: bool = False,
        click_url: Optional[str] = None,
        ignore_errors: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        """向 Gotify 服务器发送一条推送消息。

        参数说明:
            message (str): 【必填】推送的消息正文内容。
            title (str, optional): 消息标题，未传则使用初始化时的 default_title。
            priority (int, optional): 消息优先级（0~10），未传则使用 default_priority。
            markdown (bool): 是否开启 Markdown 格式渲染，默认为 False。
            click_url (str, optional): 点击通知卡片后在浏览器中打开的跳转链接。
            ignore_errors (bool, optional): 临时覆盖初始化时的 ignore_errors 设置。

        返回值:
            dict | None: 推送成功返回服务器响应的 JSON 字典；
                         若开启 ignore_errors 且推送失败，则返回 None。
        """
        should_ignore = self.ignore_errors if ignore_errors is None else ignore_errors

        if not message or not message.strip():
            if should_ignore:
                print("[Gotify 警告] 推送内容为空，已跳过发送。", file=sys.stderr)
                return None
            raise ValueError("推送内容 (message) 不能为空")

        effective_priority = _coerce_priority(
            priority if priority is not None else self.default_priority
        )

        payload: Dict[str, Any] = {
            "title": title if title is not None else self.default_title,
            "message": message,
            "priority": effective_priority,
        }

        # 组装客户端扩展字段
        extras: Dict[str, Any] = {}
        if markdown:
            extras["client::display"] = {"contentType": "text/markdown"}
        if click_url:
            extras["client::notification"] = {"click": {"url": click_url}}

        if extras:
            payload["extras"] = extras

        try:
            response = self.session.post(
                url=self.api_url,
                json=payload,
                timeout=self.timeout,
                # 禁止跟随重定向：requests 会把 X-Gotify-Key 一并带到新的 Host
                allow_redirects=False,
            )
            if response.is_redirect:
                raise GotifyError(
                    f"服务器返回了重定向（HTTP {response.status_code} -> "
                    f"{response.headers.get('Location')!r}）；请把 GOTIFY_URL 直接指向 "
                    "Gotify 的真实地址，例如 https://gotify.example.com"
                )
            response.raise_for_status()
            try:
                return response.json()
            except ValueError:
                raise GotifyError(
                    f"服务器返回了非 JSON 响应（HTTP {response.status_code}）: "
                    f"{response.text[:200]!r}；请确认 {self.base_url} 是 Gotify 服务地址"
                ) from None
        except (requests.exceptions.RequestException, GotifyError) as e:
            if should_ignore:
                print(f"[Gotify 推送失败] {e}", file=sys.stderr)
                return None
            raise

    def check_health(self) -> bool:
        """检查 Gotify 服务器连通性与健康状态。

        返回值:
            bool: 服务器返回 200 且响应体是 Gotify 的 health JSON 时为 True。
        """
        return check_server_health(self.base_url, self.timeout)

    def close(self) -> None:
        """释放底层连接池。"""
        self.session.close()

    def __enter__(self) -> "GotifyNotifier":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

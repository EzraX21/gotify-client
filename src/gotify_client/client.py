"""Gotify 推送核心：配置解析、payload 组装、HTTP 调用。

这里只依赖标准库——库用户（后端服务、Docker 镜像）`pip install gotify-client`
就能用，不需要 requests，也不需要终端 UI 依赖（typer/rich 只在 `[cli]` 里）。
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

# 本地持久化配置文件路径（默认存放在用户主目录下）
CONFIG_FILE_PATH = Path.home() / ".gotify-client.json"

# Gotify 官方对 priority 的取值范围约束
MIN_PRIORITY = 0
MAX_PRIORITY = 10
DEFAULT_PRIORITY = 5

# 调 Gotify API 超时（秒）
DEFAULT_TIMEOUT = 10

# profile 名字会成为 JSON 的键，限制得保守一点
PROFILE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")

USER_AGENT = "gotify-client"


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


def _read_config_file() -> Dict[str, Any]:
    try:
        data = json.loads(CONFIG_FILE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def profile_names() -> list[str]:
    """已配置的 profile 名（按字母序）。"""
    profiles = _read_config_file().get("profiles")
    if not isinstance(profiles, dict):
        return []
    return sorted(name for name, value in profiles.items() if isinstance(value, dict))


def validate_profile_name(name: str) -> str:
    """校验 profile 名：只能用字母数字和 `._-`，最长 32 个字符。"""
    clean = (name or "").strip()
    if not PROFILE_NAME_RE.fullmatch(clean):
        raise ValueError(f"profile 名字只能用字母、数字和 . _ -，最长 32 个字符，收到: {name!r}")
    return clean


def load_local_config(profile: Optional[str] = None) -> Dict[str, Any]:
    """读取本地持久化配置文件。

    参数:
        profile (str, optional): 选中的 profile。给了就把该 profile 的字段叠加在
            顶层配置之上（profile 没写的字段继承顶层），从而只配 server/token 也能用。

    返回值:
        dict: 配置字典；如果文件不存在、格式解析失败或内容不是 JSON 对象，返回空字典。

    异常:
        ValueError: 指定的 profile 不存在。
    """
    data = _read_config_file()
    if not profile:
        return data
    profiles = data.get("profiles")
    entry = profiles.get(profile) if isinstance(profiles, dict) else None
    if not isinstance(entry, dict):
        known = "、".join(profile_names()) or "（无）"
        raise ValueError(f"找不到 profile {profile!r}；已配置的有: {known}")
    merged = {key: value for key, value in data.items() if key != "profiles"}
    merged.update(entry)
    return merged


def resolve_profile(profile: Optional[str] = None) -> Optional[str]:
    """显式传入的 profile 优先，其次环境变量 GOTIFY_PROFILE。"""
    return (profile or os.getenv("GOTIFY_PROFILE") or "").strip() or None


class GotifyError(RuntimeError):
    """Gotify 客户端自身抛出的可预期错误（响应格式异常、重定向等）。"""


class GotifyConnectionError(GotifyError):
    """连不上服务器：DNS 失败、连接被拒、超时、TLS 握手失败。"""


class GotifyHTTPError(GotifyError):
    """服务器返回了 4xx/5xx。`status_code` 和 `body` 保留下来方便调用方判断。"""

    def __init__(self, message: str, status_code: int, body: bytes = b"") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def normalize_base_url(raw_url: str) -> str:
    """把用户填的地址规范化为 Gotify 根地址（去掉末尾斜杠和误填的 /message）。"""
    clean_url = raw_url.strip().rstrip("/")
    if clean_url.endswith("/message"):
        clean_url = clean_url[: -len("/message")]
    return clean_url


def resolve_base_url(
    server_url: Optional[str] = None, profile: Optional[str] = None
) -> Optional[str]:
    """按 显式传参 > 环境变量 > 本地配置文件（含所选 profile） 的顺序解析服务器地址。"""
    config = load_local_config(resolve_profile(profile))
    raw_url = server_url or os.getenv("GOTIFY_URL") or config.get("server_url", "")
    return normalize_base_url(raw_url) if raw_url else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止跟随 3xx。

    urllib 默认会把请求（连同自定义请求头）转发到 Location，等于把 X-Gotify-Key
    送给重定向目标。`redirect_request` 返回 None 会让 urllib 把 3xx 当 HTTPError
    抛出，我们据此报错并提示用户把地址指向 Gotify 真实地址。
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _build_opener() -> urllib.request.OpenerDirector:
    # build_opener 默认带 ProxyHandler，会读 HTTP(S)_PROXY 等环境变量
    return urllib.request.build_opener(_NoRedirect)


def _open(
    opener: urllib.request.OpenerDirector,
    url: str,
    *,
    data: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> tuple[int, bytes, Any]:
    """发一次请求，返回 (状态码, 响应体, 响应头)。4xx/5xx 和 3xx 也按返回值给出。

    只有「连不上」才抛 GotifyConnectionError；HTTP 状态码交给调用方判断。
    """
    request = urllib.request.Request(
        url, data=data, headers=headers or {}, method="POST" if data is not None else "GET"
    )
    request.add_header("User-Agent", USER_AGENT)
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as exc:  # 含 3xx：_NoRedirect 让它们走到这里
        return exc.code, exc.read(), exc.headers
    except urllib.error.URLError as exc:
        raise GotifyConnectionError(f"无法连接 {url}: {exc.reason}") from exc
    except OSError as exc:  # 例如 http.client.RemoteDisconnected
        raise GotifyConnectionError(f"无法连接 {url}: {exc}") from exc


def check_server_health(base_url: str, timeout: int = DEFAULT_TIMEOUT) -> bool:
    """检查 Gotify 服务器是否在线。

    /health 不需要鉴权，因此这里不构造带 token 的客户端。
    只有返回 200 且响应体是 Gotify 的 JSON（含 health 字段）才算健康，
    避免把任意一个返回 200 的 Web 服务器误判为 Gotify。
    """
    try:
        status, body, _headers = _open(
            _build_opener(), f"{base_url.rstrip('/')}/health", timeout=timeout
        )
    except GotifyConnectionError:
        return False
    if status != 200:
        return False
    try:
        payload = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return False
    return isinstance(payload, dict) and "health" in payload


class GotifyNotifier:
    """Gotify 消息推送客户端类。

    配置加载优先级：
        1. 初始化时显式传入的参数 (server_url / app_token)
        2. 系统环境变量 (GOTIFY_URL / GOTIFY_TOKEN)
        3. 本地配置文件 (~/.gotify-client.json)；选了 profile 时 profile 的字段优先于顶层
    """

    def __init__(
        self,
        server_url: Optional[str] = None,
        app_token: Optional[str] = None,
        default_title: Optional[str] = None,
        default_priority: Optional[int] = None,
        timeout: int = DEFAULT_TIMEOUT,
        ignore_errors: bool = False,
        profile: Optional[str] = None,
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
            profile (str, optional): 使用 `~/.gotify-client.json` 里的某个 profile。
                不传时读环境变量 GOTIFY_PROFILE。选中的 profile 优先于顶层配置，
                但显式参数和环境变量仍然优先（见类文档）。

        异常说明:
            ValueError: 当服务器地址或 App Token 均未提供且环境变量与本地配置也未设置时抛出。
        """
        selected_profile = resolve_profile(profile)
        local_cfg = load_local_config(selected_profile)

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
        self.profile = selected_profile

        # 复用同一个 opener：不跟随重定向的策略只装一次
        self._opener = _build_opener()
        self._headers = {
            "X-Gotify-Key": self.app_token,
            "Content-Type": "application/json",
        }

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

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        try:
            status, raw, headers = _open(
                self._opener,
                self.api_url,
                data=body,
                headers=self._headers,
                timeout=self.timeout,
            )
            if 300 <= status < 400:
                raise GotifyError(
                    f"服务器返回了重定向（HTTP {status} -> {headers.get('Location')!r}）；"
                    "请把 GOTIFY_URL 直接指向 Gotify 的真实地址，例如 https://gotify.example.com"
                )
            if status >= 400:
                preview = raw[:200].decode("utf-8", "replace")
                raise GotifyHTTPError(f"服务器返回 HTTP {status}: {preview!r}", status, raw)
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError:
                raise GotifyError(
                    f"服务器返回了非 JSON 响应（HTTP {status}）: "
                    f"{raw[:200]!r}；请确认 {self.base_url} 是 Gotify 服务地址"
                ) from None
        except GotifyError as e:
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
        """保留接口：标准库的响应读完就关连接，没有连接池要释放。"""

    def __enter__(self) -> GotifyNotifier:
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

# gotify-client

[![PyPI](https://img.shields.io/pypi/v/gotify-client.svg)](https://pypi.org/project/gotify-client/)
[![Python](https://img.shields.io/pypi/pyversions/gotify-client.svg)](https://pypi.org/project/gotify-client/)
[![CI](https://github.com/EzraX21/gotify-client/actions/workflows/ci.yml/badge.svg)](https://github.com/EzraX21/gotify-client/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/EzraX21/gotify-client.svg)](https://github.com/EzraX21/gotify-client/blob/main/LICENSE)

**Gotify 消息推送的 Python 核心库，零第三方依赖**（只用标准库）。适合在后端服务、
定时任务、Docker 镜像里直接 `import` 发推送，不引入 requests / urllib3 / certifi
这一串传递依赖。

> 需要命令行工具？见独立项目 **[gotify-client-cli](https://github.com/EzraX21/gotify-client-cli)**。

## 📦 安装

```bash
pip install gotify-client
```

## 🐍 快速开始

```python
from gotify_client import GotifyNotifier

notifier = GotifyNotifier(
    server_url="https://gotify.example.com",
    app_token="A1b2C3d4E5f6G7h",
)

notifier.send("每日数据同步任务已完成！", title="定时任务", priority=5)
```

### 全局快捷模式

```python
import gotify_client

gotify_client.init(
    server_url="https://gotify.example.com",
    app_token="A1b2C3d4E5f6G7h",
    default_title="业务系统",
    ignore_errors=True,  # 网络异常只打印提示，不抛异常中断主程序
)

gotify_client.send("每日数据同步任务已完成！")
gotify_client.send(
    message="### 服务器负载告警\n- **CPU**: `96%`",
    title="紧急告警",
    priority=9,
    markdown=True,
    click_url="https://example.com",
)
```

## ⚙️ 配置加载优先级

**显式传参 > 环境变量 > 本地配置文件 (`~/.gotify-client.json`)**。

| 来源 | 服务器地址 | App Token |
| :--- | :--- | :--- |
| 显式传参 | `server_url=` | `app_token=` |
| 环境变量 | `GOTIFY_URL` | `GOTIFY_TOKEN` |
| 本地配置 | `server_url` | `app_token` |

配置文件示例（可用 `gotify-client-cli` 的 `config` 命令生成）：

```json
{
  "server_url": "https://gotify.example.com",
  "app_token": "A1b2C3d4E5f6G7h",
  "default_title": "系统通知",
  "default_priority": 5
}
```

### 多服务器 Profile

配置文件里可以放多个命名 profile，顶层字段作为默认配置：

```json
{
  "server_url": "https://default.example.com",
  "app_token": "DEFAULT_TOKEN",
  "profiles": {
    "prod": {"server_url": "https://prod.example.com", "app_token": "PROD_TOKEN"},
    "home": {"server_url": "https://home.example.com", "app_token": "HOME_TOKEN"}
  }
}
```

```python
# 用命名 profile；未写的字段继承顶层
GotifyNotifier(profile="prod")
# 或通过环境变量选择
# export GOTIFY_PROFILE=prod
```

优先级：显式参数 > 环境变量 > 所选 profile > 顶层默认配置。

## 📋 `GotifyNotifier` 参数

| 参数 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `server_url` | `str` | 读环境变量 / 配置 | Gotify 服务器地址（如 `https://example.com`） |
| `app_token` | `str` | 读环境变量 / 配置 | Gotify 后台创建应用获取的 App Token |
| `default_title` | `str` | `"系统通知"` | 默认消息标题 |
| `default_priority` | `int` | `5` | 默认优先级（`0`~`10`） |
| `timeout` | `int` | `10` | HTTP 请求超时时间（秒） |
| `ignore_errors` | `bool` | `False` | 为 `True` 时，网络异常/推送失败只打印错误，不抛异常 |
| `profile` | `str` | 读 `GOTIFY_PROFILE` | 使用配置文件里的命名 profile |

`send()` 方法：`send(message, title=None, priority=None, markdown=False, click_url=None, ignore_errors=None)`，
成功返回服务器响应的 JSON 字典，开启 `ignore_errors` 且失败时返回 `None`。

## 🔒 安全说明

- **零第三方依赖，攻击面更小**：HTTP 层只用标准库 `urllib`。
- **不跟随 HTTP 重定向**：`X-Gotify-Key` 放在默认请求头里，跟随 3xx 会把 token 送给
  重定向目标，因此显式禁止跟随；遇到 3xx 直接抛 `GotifyError` 并提示把地址指向 Gotify 真实地址。
  如果你的服务器是 `http://` 被反代 301 到 `https://`，请直接把地址写成 https。
- **优先级严格校验**：`priority` 必须是 `0`~`10` 的整数，`True`、`3.7`、`99` 都会被拒绝，
  配置文件里的非法值静默回落到 `5`。

## 🧪 异常体系

| 异常 | 含义 |
| :--- | :--- |
| `GotifyError` | 基类：可预期的错误（响应格式异常、重定向等） |
| `GotifyConnectionError` | 连不上服务器：DNS 失败、连接被拒、超时、TLS 握手失败 |
| `GotifyHTTPError` | 服务器返回 4xx/5xx；带 `status_code` 和 `body` 属性 |

## 🧪 测试

```bash
uv sync --all-extras
uv run pytest -q --cov=gotify_client
```

测试用 `http.server` 起本地假 Gotify，覆盖 payload 组装、URL 规范化、priority 校验、
重定向不泄漏 token、多 profile、配置文件权限等回归点，不依赖外网。CI 额外验证
「核心 wheel 在干净环境里零依赖可 import、可发消息」。

## 📄 许可证

MIT，详见 [LICENSE](LICENSE)。

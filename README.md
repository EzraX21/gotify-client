# 🚀 gotify-client

[![PyPI](https://img.shields.io/pypi/v/gotify-client.svg)](https://pypi.org/project/gotify-client/)
[![Python](https://img.shields.io/pypi/pyversions/gotify-client.svg)](https://pypi.org/project/gotify-client/)
[![CI](https://github.com/EzraX21/gotify-client/actions/workflows/ci.yml/badge.svg)](https://github.com/EzraX21/gotify-client/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/EzraX21/gotify-client.svg)](https://github.com/EzraX21/gotify-client/blob/main/LICENSE)

轻量级 **Gotify** 消息推送 Python 客户端与多子命令 CLI 工具。支持全局快捷推送、多实例面向对象调用、交互式本地配置、环境变量读取、Markdown 格式渲染、点击跳转链接、管道输入（`stdin`）、静默模式以及双终端输出风格（`rich` 精美卡片 / `plain` 原生彩色）。

## 📁 项目结构

```text
gotify-client/
├── pyproject.toml           # uv 项目与构建配置
├── uv.lock                  # 锁定的依赖版本
├── README.md                # 说明文档
├── CHANGELOG.md             # 版本变更记录
├── LICENSE                  # MIT
├── .pre-commit-config.yaml  # 提交前自动 lint/格式化
├── docs/publishing.md       # 用 Trusted Publishing 发版的说明
├── .github/workflows/
│   ├── ci.yml               # 测试 + lint + 构建
│   └── publish.yml          # 打 v* tag 时自动发布到 PyPI
├── .github/workflows/ci.yml # GitHub Actions：多版本测试 + ruff + 构建
├── tests/                   # pytest 测试（91 个用例，覆盖率 ~91%）
└── src/
    └── gotify_client/       # 核心包目录
        ├── __init__.py      # 包初始化与快捷方法
        ├── __main__.py      # 支持 python -m gotify_client
        ├── client.py        # GotifyNotifier 核心实现与本地配置加载
        └── cli.py           # 基于 Typer 的多子命令 CLI 入口
```

---

## 📦 安装方式

### 0. 从 PyPI 安装（最简单）

```bash
# 用 uv（推荐）
uv tool install gotify-client

# 或用 pip
pip install gotify-client
```

包地址：https://pypi.org/project/gotify-client/

### 1. 使用 `uv` 从源码安装（推荐用于开发）
```bash
# 同步虚拟环境（自动安装 requests、rich、typer）
uv sync

# 或作为全局命令行工具安装到系统任意位置
uv tool install .
```

### 2. 使用 `pip` 安装
```bash
# 本地开发模式安装
pip install -e .

# 或打包后安装生成的 wheel 文件
uv build
pip install dist/gotify_client-0.1.0-py3-none-any.whl
```

### 3. 开发与测试
```bash
uv sync --all-extras          # 安装含 pytest / ruff 的开发依赖
uv run pytest -q              # 跑测试
uv run ruff check src tests   # 静态检查
uv run ruff format src tests  # 格式化

# 可选：装上 pre-commit 钩子，提交前自动检查
uv run pre-commit install
```

> 安装后也可以 `python -m gotify_client` 代替 `gotify-client`，适合在受限环境里调用。

### 4. 发版

打 `v*` tag 会触发 `.github/workflows/publish.yml`，通过 PyPI 的 Trusted Publishing
自动构建并发布，无需任何长期 token。详细步骤见 [docs/publishing.md](docs/publishing.md)。

---

## ⚙️ 配置方式

配置加载优先级：**代码显式传参 > 系统环境变量 > 本地配置文件 (`~/.gotify-client.json`)**。

### 方式一：CLI 交互式配置（最省心，推荐）
运行一次初始化命令，按提示输入服务器地址和 App Token（输入时自动隐藏），配置将持久化保存在 `~/.gotify-client.json`：
```bash
gotify-client config
```

### 方式二：环境变量配置
```bash
export GOTIFY_URL="https://example.com"
export GOTIFY_TOKEN="A1b2C3d4E5f6G7h"
export GOTIFY_STYLE="rich"   # 可选：rich（默认卡片风格）或 plain（紧凑原生彩色）
```

> **提示**：传入 `server_url` 时只需填写基础域名（如 `https://example.com`），程序会自动补全 `/message` 接口路径。

---

## 🖥️ 命令行工具 (`gotify-client`)

### 1. 常用子命令一览

```bash
# 查看彩色帮助菜单与版本
gotify-client --help
gotify-client --version

# ⚙️ 交互式保存服务器地址与 Token 到本地
gotify-client config

# 🧪 发送一条测试通知，验证手机/客户端是否正常接收
gotify-client test

# 🩺 检查 Gotify 服务器在线健康状态（不需要 App Token）
gotify-client health
```

> `health` 只请求 `/health`，该接口本身不需要鉴权，因此没配 token 也能用。
> 判定标准是「HTTP 200 且响应体是 Gotify 的 health JSON」，不会把任意 Web 服务器误判为在线。

### 2. 发送推送 (`gotify-client send`)

```bash
# 最简调用（自动读取本地配置或环境变量）
gotify-client send "备份任务已顺利完成"

# 完整参数调用（标题、高优先级、Markdown、点击跳转链接）
gotify-client send "**警告**：磁盘剩余空间不足 10%" \
  -t "服务器监控" \
  -p 9 \
  -m \
  -u "https://example.com"
```

### 3. 双输出风格切换与效果预览

* **`--style rich`（默认圆角卡片风格）**：
```text
╭──────────── 🚀 Gotify 推送成功 ────────────╮
│  🆔 消息 ID:  #42                          │
│     📌 标题:  服务器监控                   │
│   ⚡ 优先级:  🔴 9 (紧急/强提醒)           │
│     🎨 格式:  📝 Markdown                  │
│ 🚨 正文内容:  **警告**：磁盘剩余不足 10%   │
╰────────────────────────────────────────────╯
```

* **`--style plain`（紧凑原生彩色风格）**：
```text
🚀 推送成功 (🆔 #42)
──────────────────────────────────────────
  📌 标题 : 服务器监控
  ⚡ 等级 : 🔴 9 (紧急)
  🎨 格式 : 📝 Markdown
  🚨 内容 : **警告**：磁盘剩余不足 10%
──────────────────────────────────────────
```

### 4. 管道输入 (`stdin`) 与静默模式 (`-q`)

```bash
# 管道输入：直接推送系统命令输出或日志内容
df -h | gotify-client send -t "磁盘空间报告" -p 4
tail -n 20 /var/log/nginx/error.log | gotify-client send -t "Nginx 异常日志" -p 8

# 静默模式（适合 Crontab 定时任务）：成功时零输出，仅失败时输出错误到 stderr
0 2 * * * /usr/local/bin/backup.sh && gotify-client send "每日备份完成" -q
```

---

## 🐍 Python 代码调用

### 1. 全局快捷模式（推荐在多文件项目中使用）

```python
import gotify_client

# 1. 初始化全局配置（若已配置本地文件 ~/.gotify-client.json 或环境变量，可跳过此步）
gotify_client.init(
    server_url="https://example.com",
    app_token="A1b2C3d4E5f6G7h",
    default_title="业务系统",
    ignore_errors=True,  # 开启安静模式：网络异常仅打印提示，不抛出异常中断主程序
)

# 2. 发送普通文本消息
gotify_client.send("每日数据同步任务已完成！")

# 3. 发送 Markdown 格式与高优先级告警
gotify_client.send(
    message="### 服务器负载告警\n- **CPU**: `96%`\n- **状态**: 持续 5 分钟超载",
    title="紧急告警",
    priority=9,
    markdown=True,
    click_url="https://example.com",
)
```

### 2. 实例化客户端模式（适合多应用 / 多服务器场景）

```python
from gotify_client import GotifyNotifier

notifier = GotifyNotifier(
    server_url="https://example.com",
    app_token="A1b2C3d4E5f6G7h",
    default_title="爬虫监控",
    default_priority=5,
    timeout=10,
    ignore_errors=False,
)

if notifier.check_health():
    notifier.send("服务连通正常，开始执行抓取任务。")
```

---

## 📋 参数说明

### Python 初始化参数 (`GotifyNotifier` / `init`)

| 参数名 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `server_url` | `str` | 读环境变量 / 本地配置 | Gotify 服务器地址（如 `https://example.com`） |
| `app_token` | `str` | 读环境变量 / 本地配置 | Gotify 后台创建应用获取的 App Token |
| `default_title` | `str` | `"系统通知"` | 默认消息标题 |
| `default_priority` | `int` | `5` | 默认消息优先级（范围 `0`~`10`） |
| `timeout` | `int` | `10` | HTTP 请求超时时间（秒） |
| `ignore_errors` | `bool` | `False` | 设为 `True` 时，网络异常或推送失败仅打印错误，不抛出异常 |

### `gotify-client send` 命令行参数

| 参数 | 简写 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `message` | - | 必填（或走管道） | 推送的消息正文，未传时自动读取标准输入管道 (`stdin`) |
| `--title` | `-t` | 读本地配置 / `"系统通知"` | 消息标题 |
| `--priority` | `-p` | 读本地配置 / `5` | 优先级（`0`~`10`）：`0` 静默，`1-3` 低，`4-7` 普通，`8-10` 强提醒 |
| `--markdown` | `-m` | `False` | 启用 Markdown 格式渲染 |
| `--url` | `-u` | `None` | 点击通知跳转的网页链接 |
| `--style` | `-s` | `"rich"` | 终端输出风格：可选 `rich`（卡片）或 `plain`（原生彩色） |
| `--quiet` | `-q` | `False` | 静默模式：成功时不输出内容，仅出错时输出到 `stderr` |
| `--server` | - | 环境变量 / 本地配置 | 临时覆盖 Gotify 服务器地址 |
| `--token` | - | 环境变量 / 本地配置 | 临时覆盖 App Token |

---

## 🔒 安全说明

- **App Token 存在 `~/.gotify-client.json`，文件权限强制为 `0600`**（写入时先建 600 临时文件再原子替换）。
  该 token 等价于对应 Gotify 应用的发送权限，请勿提交到仓库或贴进日志。
- **不跟随 HTTP 重定向。** 客户端把 `X-Gotify-Key` 放在 Session 默认请求头里，
  而 `requests` 默认会带着自定义头跨主机跟随 3xx，等于把 token 送给重定向目标。
  因此 `send` 显式 `allow_redirects=False`，遇到 3xx 直接报错并提示把地址指向 Gotify 真实地址。
  如果你的服务器是 `http://` 被反代 301 到 `https://`，请直接把 `GOTIFY_URL` 写成 https 地址。
- **终端输出对消息内容做了 markup 转义。** 推送正文/标题里出现 `[/]`、`[bold]`、`[link=...]`
  之类的 rich 标签时按普通文本显示，既不会崩，也不会被用来伪造终端里的告警样式。
- **优先级严格校验。** `priority` 必须是 `0`~`10` 的整数，`True`、`3.7`、`99` 都会被拒绝，
  配置文件里的非法值会静默回落到 `5`。

---

## 🧪 测试

```bash
uv sync --all-extras
uv run pytest -q --cov=gotify_client
```

测试用 `http.server` 起一个本地假 Gotify，覆盖 payload 组装、URL 规范化、priority 校验、
markup 转义、重定向不泄漏 token、配置文件权限、GBK 终端等回归点，不依赖外网。

# Changelog

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [0.2.0] - 2026-12-02

### 变更（含不兼容项）

- **核心库零第三方依赖**：HTTP 层从 requests 换为标准库 `urllib`，
  默认 `pip install gotify-client` 不再安装任何第三方包。
  - **Breaking**：`send()` 失败时不再抛 `requests.exceptions.*`，改为
    `gotify_client.client.GotifyHTTPError`（带 `status_code` / `body`）与
    `GotifyConnectionError`，两者都继承 `GotifyError`。
  - **Breaking**：`GotifyNotifier` 不再有 `session` 属性（标准库响应读完即关，无连接池）；
    `close()` 保留为空操作，`with` 用法不受影响。
  - 行为不变：依然不跟随 3xx（防止 token 被重定向带走），3xx 仍抛 `GotifyError`。
- **命令行界面拆分为独立项目** `gotify-client-cli`（typer + rich），
  本仓库只保留核心库，不再提供 `gotify-client` 控制台入口。

### 新增

- 多服务器 profile：`GotifyNotifier(profile="prod")` 或环境变量 `GOTIFY_PROFILE` 选用，
  优先级为 显式参数 > 环境变量 > 所选 profile > 顶层默认配置。
- 测试从 122 增至 148 个（含拆分后核心库覆盖）。

## [0.1.1] - 2026-12-01

### 变更

- 改用 PyPI Trusted Publishing 自动发布（`.github/workflows/publish.yml`），
  不再需要长期 API token。推送 `v*` tag 即自动构建、校验并发布。
- 发布前新增 tag 与版本号一致性校验、`twine check`、wheel 冒烟测试。
- 产物附带 PEP 740 来源证明（attestations）。
- 新增 `docs/publishing.md` 说明发版流程。

## [0.1.0] - 2026-12-01

首个可用版本。原始版本（`gotify-client.rar`）存在导致包完全无法导入的问题，
本版本在修复这些缺陷的基础上补齐了测试与 CI。

### 修复

- **包无法导入**：`__init__.py` 从 `client.py` 导入了不存在的 `main`，导致
  `import gotify_client` 和 `gotify-client` 命令全部失败；`__all__` 里也有同样的错误条目。
- **依赖锁文件过期**：`uv.lock` 与 `pyproject.toml` 不同步（缺 `typer`），
  `uv sync --frozen` 装出的环境无法运行 CLI。
- **安全 - Token 泄漏**：`requests` 默认跟随重定向，且 `X-Gotify-Key` 放在 Session 默认
  请求头里，跨主机 3xx 会把 App Token 送到第三方。现改为 `allow_redirects=False`，
  遇到 3xx 直接报错并提示把地址指向 Gotify 真实地址。
- **安全 - 配置文件权限**：`~/.gotify-client.json` 明文存 token 但权限是 0664，
  现收紧为 0600，并改为「写 600 临时文件 + 原子替换」，避免写入过程中被读到。

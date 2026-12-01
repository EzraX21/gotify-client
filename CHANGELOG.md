# Changelog

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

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
- **安全 - 终端 markup 注入**：消息/标题/URL/错误信息里的 `[/]`、`[bold]`、`[link=...]`
  会被 rich 当作样式标签，轻则标签被吞掉（可伪造告警样式），重则 `MarkupError` 崩溃。
  现全部经 `rich.markup.escape()` 转义。
- **priority 无校验**：库层 `send()` 接受 `99`、`-1`、`True`、`3.7` 等非法值并原样发出。
  现严格校验为 0~10 的整数（拒绝 bool/float，接受数字字符串），配置文件里的非法值回落为 5。
- **配置文件格式异常**：内容为 JSON 数组时抛 `'list' object has no attribute 'get'`。
  现校验必须是 JSON 对象，否则当作空配置。
- **health 命令**：原本必须先有 token 才能用（而 `/health` 不需要鉴权）；
  失败时会重复渲染错误（`typer.Exit` 被 `except Exception` 捕获），多打一个空错误框。
  现在无需 token，且只认「200 + Gotify 的 health JSON」，不会把普通 Web 服务器误判为在线。
- **配置项失效**：CLI 的 `--title`/`--priority` 硬编码默认值，导致配置文件里的
  `default_title`/`default_priority` 永远不生效。现改为 `None` 默认，用 notifier 的值兜底。
- **非 UTF-8 终端崩溃**：GBK 终端下输出 emoji 抛 `UnicodeEncodeError`；
  管道输入中文抛 `UnicodeDecodeError`。现在 stdin 按字节读取后依次尝试 utf-8/locale 解码，
  Console 输出用 `errors="replace"`。
- **200 非 JSON 响应**：抛裸 `json.JSONDecodeError`，`ignore_errors=True` 拦不住。
  现抛自定义 `GotifyError` 并带上响应片段，`ignore_errors` 一并捕获。
- **管道输入多余换行**：`echo hi | gotify-client send` 发送的是 `"hi\n"`，现已去掉尾部换行。

### 新增

- `python -m gotify_client` 支持（`__main__.py`）。
- `GotifyNotifier.close()` 与上下文管理器支持。
- `tests/`：122 个 pytest 用例，覆盖率 98%，用本地 `http.server` 起假 Gotify，不依赖外网。
- `.github/workflows/ci.yml`：Python 3.10~3.14 + Windows + macOS 测试，ruff 检查，构建校验。
- `.pre-commit-config.yaml`：提交前自动跑 ruff。
- `LICENSE`（MIT）、`pyproject.toml` 的 `license`/`classifiers`/`keywords`/`[project.urls]`。
- 版本号一致性测试，防止 `pyproject.toml` 与 `__init__.py` 的版本漂移。
- 已发布到 PyPI：https://pypi.org/project/gotify-client/

### 已知限制

- `uv_build` 0.13.x 不支持 `dynamic = ["version"]`，版本号仍需在 `pyproject.toml`
  和 `__init__.py` 两处维护，由测试保证一致。
- Windows 没有 POSIX 权限位，`os.chmod(0o600)` 不会生效，配置文件的访问控制
  依赖用户目录的默认 ACL。

[0.1.0]: https://github.com/EzraX21/gotify-client/releases/tag/v0.1.0
[0.1.1]: https://github.com/EzraX21/gotify-client/releases/tag/v0.1.1

# 用 Trusted Publishing 发布到 PyPI

Trusted Publishing（可信发布）让 GitHub Actions 直接向 PyPI 证明「我是这个仓库的这个 workflow」，
**不需要在任何地方存 PyPI token**。token 一旦泄漏就等同账号被接管，而 OIDC 凭证是每次发布临时签发、
几分钟就过期的，没法被偷去复用。

---

## 它到底怎么工作的

```
GitHub Actions 运行 publish job
        │
        ├─ 请求一个 OIDC token（GitHub 签发，含仓库名/workflow/分支/tag 等声明）
        │
        ▼
   pypa/gh-action-pypi-publish 拿这个 token 去 PyPI 换「一次性上传凭证」
        │
        ▼
   PyPI 校验：这个 OIDC token 的 issuer/仓库/workflow/environment 是否在项目白名单里
        │
        ├─ 匹配 → 签发短期上传 token（有效几分钟）→ 上传
        └─ 不匹配 → 403
```

关键点：**PyPI 那边必须先登记这个 workflow**，否则 GitHub 这边配得再对也会 403。
所以顺序是「先在 PyPI 登记，再打 tag」。

---

## 第一步：在 PyPI 登记 Trusted Publisher

1. 打开 https://pypi.org/manage/project/gotify-client/settings/publishing/
2. 找到 **Trusted Publishers** → 点 **Add a new publisher** → 选 **GitHub**
3. 按下表填（**必须逐字符一致**，这是最常见的失败原因）：

| 字段 | 填什么 |
| :--- | :--- |
| Owner | `EzraX21` |
| Repository name | `gotify-client` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

> Workflow name 只填文件名 `publish.yml`，**不要**填 `.github/workflows/publish.yml`。
> Environment name 要和 workflow 里 `environment: name: pypi` 完全一致；留空的话两边都得留空。

4. 点 **Add**

如果项目还不存在（首次发布前），PyPI 支持「pending publisher」：
https://pypi.org/manage/account/publishing/ 里同样填一遍，首次成功发布后会自动转为正式 publisher。
本项目已经发过 0.1.0，所以用项目设置页那条路径。

---

## 第二步：workflow 已经写好了

文件：`.github/workflows/publish.yml`

几个要点：

```yaml
on:
  push:
    tags: ["v*"]          # 只在打 tag 时触发，不会因为日常提交误发布

permissions:
  contents: read          # 顶层只给读权限

jobs:
  publish:
    permissions:
      id-token: write     # ← 这一行是 Trusted Publishing 的开关
    environment:
      name: pypi          # ← 必须和 PyPI 登记的 environment 一致
```

`id-token: write` 只加在 `publish` job 上，不给顶层——最小权限。

workflow 里还加了几道保险：

- **tag 与版本号一致性校验**：打了 `v0.2.0` 但 `pyproject.toml` 还是 `0.1.0` 会直接失败，
  避免「tag 和实际上传的版本对不上」这种很难排查的问题
- **twine check**：元数据不合法就停在上传之前
- **wheel 冒烟测试**：装进干净环境跑 `--version`，避免发一个装不上的包
- **`attestations: true`**：给产物生成来源证明（PEP 740），用户能在 PyPI 页面上验证
  这个包确实是从这个仓库的这个 workflow 构建出来的
- **`if: github.repository == 'EzraX21/gotify-client'`**：别人 fork 后打 tag 不会往你的 PyPI 推

---

## 第三步：发版流程

以后发新版本就是三步：

```bash
# 1. 改版本号（三处！）
#    src/gotify_client/__init__.py  → __version__ = "0.2.0"
#    pyproject.toml                 → version = "0.2.0"
#    uv.lock                        → 跑 `uv lock` 自动更新（漏了会 --locked 失败）

# 2. 本地验证
uv sync --all-extras && uv run pytest -q && uv run ruff check src tests

# 3. 提交、打 tag、推送
git add -A && git commit -m "chore: bump version to 0.2.0"
git tag -a v0.2.0 -m "v0.2.0"
git push origin main && git push origin v0.2.0
```

推完 tag 后，GitHub Actions 自动构建并发布。看进度：

```bash
gh run watch
# 或网页
# https://github.com/EzraX21/gotify-client/actions
```

---

## 需要你在网页上点的两件事

我这边没法替你做（都需要浏览器登录 PyPI）：

1. **在 PyPI 加 Trusted Publisher**（第一步那张表）
2. **建议吊销那个已经贴进对话的 token**：
   https://pypi.org/manage/account/token/ → 找到那个 token → Remove

第 2 步很重要。那个 token 现在在对话记录里，虽然我已经从磁盘删了，但对话内容本身可能被留存。

---

## 常见失败与排查

| 报错 | 原因 | 修法 |
| :--- | :--- | :--- |
| `403 Forbidden` + `invalid-publisher` | PyPI 那边没登记，或字段对不上 | 逐字核对 owner/repo/workflow/environment，大小写敏感 |
| `403` + `environment` 相关 | workflow 里的 `environment: pypi` 和 PyPI 登记的不一致 | 两边改成同一个名字，或都留空 |
| `400 File already exists` | 这个版本号已经传过 | PyPI 不允许覆盖，只能升版本号重发 |
| `id-token` 权限报错 | job 上缺 `permissions: id-token: write` | 加上，注意要在 job 级别不是 workflow 级别 |
| tag 校验失败 | tag 和版本号不一致 | 按报错里打印的三个值改一致后重新打 tag |
| `uv sync --locked` 报 lockfile 需要更新 | 改了版本号但没跑 `uv lock` | 跑一次 `uv lock` 并一起提交 |

> **传错了怎么办**：PyPI 不允许删除已发布的文件，但可以在
> https://pypi.org/manage/project/gotify-client/releases/ 里 **Yank** 掉某个版本。
> Yank 之后 `pip install` 默认不会选它，但已经锁定的项目还能装到。真要彻底消失只能改名重发。

---

## 比 token 好在哪

| | Token 方式 | Trusted Publishing |
| :--- | :--- | :--- |
| 长期密钥 | 有，泄漏即失守 | 无 |
| 有效期 | 长期（除非手动轮换） | 每次发布几分钟 |
| 泄漏影响 | 任何人可发任意版本 | 只能在指定仓库的指定 workflow 里用 |
| 轮换成本 | 要改所有用到的地方 | 不用轮换 |
| 来源证明 | 无 | 有（PEP 740 attestations） |

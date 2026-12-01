import json
import os
import sys
from typing import Any, Dict, Optional

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .client import (
    CONFIG_FILE_PATH,
    GotifyNotifier,
    check_server_health,
    load_local_config,
    resolve_base_url,
)

app = typer.Typer(
    name="gotify-client",
    help="🚀 轻量级 Gotify 消息推送命令行工具",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


def _make_console(*, stderr: bool = False) -> Console:
    """构造 Console，并保证在 GBK 等非 UTF-8 终端下不会因为 emoji 直接崩溃。"""
    stream = sys.stderr if stderr else sys.stdout
    # Python 3.7+ 的 TextIOWrapper 支持 reconfigure；不可编码的字符替换掉而不是抛异常
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="replace")
        except (ValueError, OSError):
            pass
    return Console(stderr=stderr)


console = _make_console()
err_console = _make_console(stderr=True)


def _read_stdin() -> str:
    """从管道读取消息正文。

    终端 locale 不一定是 UTF-8（例如 Windows 中文环境是 GBK），
    直接 sys.stdin.read() 会抛 UnicodeDecodeError，因此按字节读取后显式解码。
    """
    raw = sys.stdin.buffer.read()
    for encoding in ("utf-8", sys.stdin.encoding or "utf-8"):
        try:
            text = raw.decode(encoding)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    # 去掉管道末尾的换行：`echo hi | gotify-client send` 应该推送 "hi" 而不是 "hi\n"
    return text.rstrip("\r\n")


def _get_message_icon(message: str, priority: int) -> str:
    msg_lower = message.lower()
    if priority >= 8 or any(
        k in msg_lower for k in ["error", "fail", "异常", "警告", "告警", "超时", "失败"]
    ):
        return "🚨"
    if any(k in msg_lower for k in ["success", "done", "完成", "成功", "部署", "备份"]):
        return "🎉"
    if any(k in msg_lower for k in ["disk", "cpu", "内存", "磁盘", "负载"]):
        return "📊"
    return "💬"


def _format_priority(priority: int, rich_mode: bool = True) -> str:
    if rich_mode:
        if priority >= 8:
            return f"🔴 [bold red]{priority} (紧急/强提醒)[/bold red]"
        if priority >= 4:
            return f"🟡 [yellow]{priority} (普通)[/yellow]"
        if priority >= 1:
            return f"🔵 [blue]{priority} (低)[/blue]"
        return f"⚪ [dim]{priority} (静默)[/dim]"
    else:
        if priority >= 8:
            return f"🔴 \033[91m{priority} (紧急)\033[0m"
        if priority >= 4:
            return f"🟡 \033[93m{priority} (普通)\033[0m"
        if priority >= 1:
            return f"🔵 \033[94m{priority} (低)\033[0m"
        return f"⚪ \033[2m{priority} (静默)\033[0m"


def _render_success(
    style: str,
    title: str,
    message: str,
    priority: int,
    markdown: bool,
    url: Optional[str],
    result: Dict[str, Any],
) -> None:
    msg_icon = _get_message_icon(message, priority)
    preview = message.strip() if len(message.strip()) <= 200 else f"{message.strip()[:200]}..."

    if style == "rich":
        grid = Table.grid(padding=(0, 2))
        grid.add_column(style="bold dim", justify="right")
        grid.add_column()
        grid.add_row("🆔 消息 ID:", f"[bold green]#{result.get('id')}[/bold green]")
        grid.add_row("📌 标题:", f"[bold white]{escape(title)}[/bold white]")
        grid.add_row("⚡ 优先级:", _format_priority(priority, True))
        grid.add_row("🎨 格式:", "📝 [cyan]Markdown[/cyan]" if markdown else "📄 纯文本")
        if url:
            grid.add_row("🔗 跳转链接:", f"[underline blue]{escape(url)}[/underline blue]")
        grid.add_row(f"{msg_icon} 正文内容:", escape(preview))

        console.print(
            Panel(
                grid,
                title="[bold green]🚀 Gotify 推送成功[/bold green]",
                border_style="green",
                expand=False,
            )
        )
    else:
        GREEN, CYAN, DIM, BOLD, RESET = (
            "\033[92m",
            "\033[96m",
            "\033[2m",
            "\033[1m",
            "\033[0m",
        )
        print(f"\n🚀 {GREEN}{BOLD}推送成功{RESET} {DIM}(🆔 #{result.get('id')}){RESET}")
        print(f"{DIM}{'─' * 42}{RESET}")
        print(f"  📌 {CYAN}标题{RESET} : {title}")
        print(f"  ⚡ {CYAN}等级{RESET} : {_format_priority(priority, False)}")
        print(f"  🎨 {CYAN}格式{RESET} : {'📝 Markdown' if markdown else '📄 纯文本'}")
        if url:
            print(f"  🔗 {CYAN}链接{RESET} : {url}")
        print(f"  {msg_icon} {CYAN}内容{RESET} : {preview}")
        print(f"{DIM}{'─' * 42}{RESET}\n")


def _render_error(style: str, error: Exception) -> None:
    if style == "rich":
        err_console.print(
            Panel(
                f"❌ [red]{escape(str(error))}[/red]",
                title="[bold red]💥 Gotify 推送失败[/bold red]",
                border_style="red",
                expand=False,
            )
        )
    else:
        RED, BOLD, RESET = "\033[91m", "\033[1m", "\033[0m"
        print(f"\n💥 {RED}{BOLD}推送失败:{RESET} ❌ {error}\n", file=sys.stderr)


@app.command("send")
def cmd_send(
    message: Optional[str] = typer.Argument(None, help="消息正文（不传则自动从管道 stdin 读取）"),
    title: Optional[str] = typer.Option(
        None, "--title", "-t", help="消息标题（默认取本地配置或「系统通知」）"
    ),
    priority: Optional[int] = typer.Option(
        None,
        "--priority",
        "-p",
        min=0,
        max=10,
        help="消息优先级 (0-10)，默认取本地配置或 5",
    ),
    markdown: bool = typer.Option(False, "--markdown", "-m", help="启用 Markdown 格式渲染"),
    url: Optional[str] = typer.Option(None, "--url", "-u", help="点击通知后打开的链接"),
    style: str = typer.Option(
        os.getenv("GOTIFY_STYLE", "rich"),
        "--style",
        "-s",
        help="输出风格: rich 或 plain",
    ),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="静默模式：成功时不输出信息"),
    server: Optional[str] = typer.Option(None, "--server", help="临时覆盖 Gotify 服务器地址"),
    token: Optional[str] = typer.Option(None, "--token", help="临时覆盖 App Token"),
) -> None:
    """📤 发送一条推送消息到 Gotify 服务器。"""
    if message is None and not sys.stdin.isatty():
        message = _read_stdin()

    if not message or not message.strip():
        err_console.print(
            "[bold red]❌ 错误:[/bold red] 必须提供消息内容，或通过管道传入（例如: [cyan]echo 'hi' | gotify-client send[/cyan]）"
        )
        raise typer.Exit(code=1)

    try:
        notifier = GotifyNotifier(server_url=server, app_token=token)
        effective_title = title if title is not None else notifier.default_title
        effective_priority = priority if priority is not None else notifier.default_priority
        if not quiet and style == "rich":
            with console.status(
                "[bold cyan]📡 正在向 Gotify 服务器发送推送...[/bold cyan]",
                spinner="dots",
            ):
                result = notifier.send(
                    message=message,
                    title=effective_title,
                    priority=effective_priority,
                    markdown=markdown,
                    click_url=url,
                )
        else:
            result = notifier.send(
                message=message,
                title=effective_title,
                priority=effective_priority,
                markdown=markdown,
                click_url=url,
            )

        if result and not quiet:
            _render_success(
                style,
                effective_title,
                message,
                effective_priority,
                markdown,
                url,
                result,
            )
    except Exception as e:
        _render_error(style, e)
        raise typer.Exit(code=1) from e


@app.command("config")
def cmd_config(
    server_url: str = typer.Option(
        ..., "--server", prompt="🌐 请输入 Gotify 服务器地址", help="服务器地址"
    ),
    app_token: str = typer.Option(
        ...,
        "--token",
        prompt="🔑 请输入 App Token",
        hide_input=True,
        help="应用 Token",
    ),
    default_title: str = typer.Option(
        "系统通知", "--title", prompt="📌 默认消息标题", help="默认标题"
    ),
) -> None:
    """⚙️ 交互式配置并保存默认服务器地址与 Token 到本地。"""
    cfg = dict(load_local_config())  # 保留用户手写的 default_priority 等字段
    cfg.update(
        {
            "server_url": server_url.strip(),
            "app_token": app_token.strip(),
            "default_title": default_title.strip(),
        }
    )
    CONFIG_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # 先以 600 建临时文件再原子替换，避免 token 在写入过程中被同组用户读到
    tmp_path = CONFIG_FILE_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp_path, 0o600)
    tmp_path.replace(CONFIG_FILE_PATH)
    console.print(
        Panel(
            f"✅ 配置已保存至: [cyan]{CONFIG_FILE_PATH}[/cyan]\n"
            f"🌐 服务器: [green]{cfg['server_url']}[/green]\n"
            f"📌 默认标题: [yellow]{cfg['default_title']}[/yellow]",
            title="[bold green]⚙️ 配置更新成功[/bold green]",
            border_style="green",
            expand=False,
        )
    )


@app.command("health")
def cmd_health(
    server: Optional[str] = typer.Option(None, "--server", help="指定 Gotify 服务器地址"),
    token: Optional[str] = typer.Option(None, "--token", help="指定 App Token"),
) -> None:
    """🩺 检查 Gotify 服务器连通性与健康状态（/health 不需要 App Token）。"""
    del token  # 保留参数只为兼容，健康检查本身不需要鉴权
    try:
        base_url = resolve_base_url(server)
        if not base_url:
            err_console.print(
                "[bold red]❌ 错误:[/bold red] 未配置服务器地址，请传 --server、"
                "设置 GOTIFY_URL 或运行 [cyan]gotify-client config[/cyan]"
            )
            raise typer.Exit(code=1)

        with console.status(f"[cyan]🔍 正在检测 {base_url} ...[/cyan]", spinner="dots"):
            ok = check_server_health(base_url)

        if ok:
            console.print(f"🟢 [bold green]服务器在线正常！[/bold green] ({base_url})")
        else:
            err_console.print(f"🔴 [bold red]服务器无响应或状态异常！[/bold red] ({base_url})")
            raise typer.Exit(code=1)
    except typer.Exit:
        raise
    except Exception as e:
        _render_error("rich", e)
        raise typer.Exit(code=1) from e


@app.command("test")
def cmd_test(
    style: str = typer.Option("rich", "--style", "-s", help="输出风格: rich 或 plain"),
) -> None:
    """🧪 发送一条测试推送消息以验证配置是否生效。"""
    cmd_send(
        message="🎉 恭喜！如果你收到这条消息，说明 **gotify-client** CLI 工具已配置成功！",
        title="🧪 测试通知",
        priority=5,
        markdown=True,
        url=None,
        style=style,
        quiet=False,
        server=None,
        token=None,
    )


@app.callback(invoke_without_command=True)
def main_callback(
    version: bool = typer.Option(False, "--version", "-v", help="显示当前版本号"),
) -> None:
    if version:
        console.print(
            f"🚀 [bold cyan]gotify-client[/bold cyan] 版本: [green]v{__version__}[/green]"
        )
        raise typer.Exit()


if __name__ == "__main__":
    app()

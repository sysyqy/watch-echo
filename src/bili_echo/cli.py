"""命令行与无黑框绿色打包统一启动入口（含单实例探测与自动拉起网页）。"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from bili_echo.api.app import create_app
from bili_echo.desktop.tray import enable_windows_dpi_and_theme, run_tray_icon
from bili_echo.paths import resolve_paths
from bili_echo.storage.db import LocalDatabase


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="watch-echo",
        description="回响 (watch-echo) — 多平台观看记录归档、笔记整理与年度回顾工具",
    )
    parser.add_argument("--host", default=None, help="监听地址（默认 127.0.0.1；开启 --lan 时为 0.0.0.0）")
    parser.add_argument("--port", type=int, default=int(os.environ.get("BILI_ECHO_PORT", "18765")), help="监听端口（默认 18765）")
    parser.add_argument("--data-dir", default=None, help="自定义本地数据目录路径")
    parser.add_argument("--open-browser", action="store_true", help="启动后在默认浏览器打开本地看板")
    parser.add_argument("--tray", action="store_true", help="启用系统托盘图标")
    parser.add_argument("--lan", action="store_true", help="允许同一局域网手机浏览器访问（监听 0.0.0.0）")
    parser.add_argument("--no-scheduler", action="store_true", help="禁用后台定时同步调度器")
    return parser


def _ensure_stdio_for_windowed(logs_dir: Path) -> None:
    """Windows --noconsole 模式下 sys.stdout/stderr 为 None，自动重定向至日志文件防止 uvicorn 崩溃。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = (logs_dir / "watch-echo.log").open("a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file
    if sys.stderr is None:
        sys.stderr = log_file


def _is_instance_running(url: str) -> bool:
    """探测目标端口是否已有回响实例在运行，避免二次双击 exe 因端口冲突静默失败。"""
    try:
        req = urllib.request.Request(f"{url}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def main(argv: list[str] | None = None) -> None:
    enable_windows_dpi_and_theme()
    parser = build_parser()
    args = parser.parse_args(argv)

    is_frozen = bool(getattr(sys, "frozen", False))
    open_browser = args.open_browser or (is_frozen and os.environ.get("BILI_ECHO_NO_BROWSER") != "1")
    enable_tray = args.tray or (is_frozen and os.environ.get("BILI_ECHO_NO_TRAY") != "1")

    paths = resolve_paths(args.data_dir)
    paths.ensure_runtime_dirs()
    _ensure_stdio_for_windowed(paths.logs_dir)

    host = args.host or os.environ.get("BILI_ECHO_HOST")
    if not host:
        try:
            lan_enabled = bool(LocalDatabase(paths.db_path).get_settings().get("lan_access_enabled", False))
        except Exception:
            lan_enabled = False
        host = "0.0.0.0" if (args.lan or lan_enabled) else "127.0.0.1"

    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{display_host}:{args.port}"

    # 若后台服务已在运行，直接打开浏览器并退出新进程
    if _is_instance_running(url):
        print(f"[echo] 检测到本地服务已在运行，直接打开：{url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        return

    app = create_app(paths=paths, enable_scheduler=not args.no_scheduler)
    app.state.listen_host = host
    app.state.listen_port = args.port

    config = uvicorn.Config(
        app,
        host=host,
        port=args.port,
        log_level="info",
        use_colors=False if is_frozen else None,
        log_config=None if is_frozen else uvicorn.config.LOGGING_CONFIG,
    )
    server = uvicorn.Server(config)

    if enable_tray:
        def _stop_server() -> None:
            server.should_exit = True
        run_tray_icon(url, on_quit=_stop_server, data_dir=paths.data_dir)

    if open_browser:
        def _delayed_open() -> None:
            for _ in range(20):
                if _is_instance_running(url):
                    webbrowser.open(url)
                    return
                time.sleep(0.2)
            webbrowser.open(url)
        threading.Thread(target=_delayed_open, daemon=True).start()

    print(f"[echo] 本地服务已启动：{url}", flush=True)
    print(f"[echo] 本地数据目录：{paths.data_dir}", flush=True)
    server.run()


if __name__ == "__main__":
    main()

"""网络与系统代理工具：自动兼容 Windows 系统代理设置，保证请求失败返回可读提示。"""

from __future__ import annotations

import os
import urllib.request


def resolve_httpx_proxy() -> str | None:
    """优先读取环境变量代理，其次读取 Windows/macOS 系统代理设置。"""
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        val = (os.environ.get(key) or "").strip()
        if val:
            return val
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        return None
    for scheme in ("https", "http", "all"):
        val = (proxies.get(scheme) or "").strip()
        if val:
            if "://" not in val:
                val = f"http://{val}"
            return val
    return None

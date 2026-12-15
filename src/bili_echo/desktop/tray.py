"""Windows/桌面系统托盘外壳：支持后台静默同步、一键打开网页、打开数据目录与优雅退出。"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw


def enable_windows_dpi_and_theme() -> None:
    """在 Windows 10/11 上开启 PerMonitorV2 高分屏感知，并启用系统菜单暗色自适应。"""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    try:
        uxtheme = ctypes.WinDLL("uxtheme")
        # 135: SetPreferredAppMode(1 = AllowDark), 136: FlushMenuThemes
        set_mode = uxtheme[135]
        set_mode.argtypes = [ctypes.c_int]
        set_mode.restype = ctypes.c_int
        set_mode(1)
        flush_themes = uxtheme[136]
        flush_themes()
    except Exception:
        pass


def create_app_icon_image(size: int = 256) -> Image.Image:
    """绘制双层琉璃渐变声波棱镜应用图标（与网页 Logo 与 Favicon 一致）。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pad = max(4, size // 16)
    radius = max(16, int(size * 0.28))

    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(16 + (79 - 16) * t)
        g = int(112 + (70 - 112) * t)
        b = int(229 + (229 - 229) * t)
        gdraw.line([(0, y), (size, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle((pad, pad, size - pad, size - pad), radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(img)
    cx, cy = size // 2, size // 2
    stroke = max(3, size // 18)

    # 居中声波光环 + 回响半弧
    r_inner = int(size * 0.14)
    draw.ellipse((cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner), fill=(255, 255, 255, 245))

    r_mid = int(size * 0.25)
    draw.arc((cx - r_mid, cy - r_mid, cx + r_mid, cy + r_mid), start=305, end=55, fill=(224, 242, 254, 240), width=stroke)
    draw.arc((cx - r_mid, cy - r_mid, cx + r_mid, cy + r_mid), start=125, end=235, fill=(224, 242, 254, 240), width=stroke)

    r_outer = int(size * 0.36)
    draw.arc((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), start=300, end=60, fill=(186, 230, 253, 200), width=max(2, stroke - 1))
    draw.arc((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), start=120, end=240, fill=(186, 230, 253, 200), width=max(2, stroke - 1))

    return img


def open_local_path(target: Path) -> bool:
    """在系统文件管理器中打开本地文件或文件夹。"""
    resolved = Path(target).resolve()
    if not resolved.exists():
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved = resolved.parent
    try:
        if sys.platform == "win32":
            os.startfile(str(resolved))  # type: ignore[attr-defined]
            return True
        webbrowser.open(resolved.as_uri())
        return True
    except Exception:
        return False


def run_tray_icon(
    url: str,
    on_quit: Callable[[], None],
    data_dir: Path | None = None,
) -> None:
    """启动系统托盘图标；若当前环境不支持 pystray 则静默跳过。"""
    try:
        import pystray
    except ImportError:
        return

    def _open(_icon, _item) -> None:
        webbrowser.open(url)

    def _open_data(_icon, _item) -> None:
        if data_dir is not None:
            open_local_path(data_dir)

    def _exit(icon, _item) -> None:
        icon.stop()
        on_quit()

    items = [pystray.MenuItem("打开回响", _open, default=True)]
    if data_dir is not None:
        items.append(pystray.MenuItem("打开数据目录", _open_data))
    items.extend([
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出后台服务", _exit),
    ])

    icon = pystray.Icon("watch-echo", create_app_icon_image(128), "回响 (watch-echo)", pystray.Menu(*items))
    thread = threading.Thread(target=icon.run, daemon=True)
    thread.start()

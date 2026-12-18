"""Windows/桌面系统托盘外壳：支持后台静默同步、一键打开网页、打开数据目录与优雅退出。"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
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


def _bring_explorer_to_front(folder_name: str) -> None:
    """短暂等待资源管理器打开匹配文件夹窗口后前置显示。"""
    if sys.platform != "win32" or not folder_name:
        return
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        target_hwnd: list[int] = []

        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls_buf, 64)
            if cls_buf.value != "CabinetWClass":
                return True
            len_txt = user32.GetWindowTextLengthW(hwnd)
            if len_txt <= 0:
                return True
            txt_buf = ctypes.create_unicode_buffer(len_txt + 1)
            user32.GetWindowTextW(hwnd, txt_buf, len_txt + 1)
            if folder_name.lower() in txt_buf.value.lower():
                target_hwnd.append(hwnd)
                return False
            return True

        cb = WNDENUMPROC(_enum_cb)
        for _ in range(6):
            time.sleep(0.22)
            target_hwnd.clear()
            user32.EnumWindows(cb, 0)
            if target_hwnd:
                hwnd = target_hwnd[0]
                user32.ShowWindow(hwnd, 9)
                user32.SetForegroundWindow(hwnd)
                return
    except Exception:
        pass


def open_local_path(target: Path) -> bool:
    """在系统文件管理器中打开本地文件或文件夹，并在 Windows 上置顶窗口。"""
    resolved = Path(target).resolve()
    if not resolved.exists():
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved = resolved.parent
    try:
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if resolved.is_file():
                subprocess.Popen(["explorer.exe", f"/select,{resolved}"], creationflags=flags)
                folder_hint = resolved.parent.name
            else:
                subprocess.Popen(["explorer.exe", str(resolved)], creationflags=flags)
                folder_hint = resolved.name
            threading.Thread(target=_bring_explorer_to_front, args=(folder_hint,), daemon=True).start()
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

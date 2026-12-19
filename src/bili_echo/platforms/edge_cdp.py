"""基于本机 Edge / Chrome CDP 协议的采集器（抖音内嵌扫码与自动翻页 + 油管官网直采）。"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import qrcode

from bili_echo.analytics.classifier import enrich_classification
from bili_echo.paths import AppPaths
from bili_echo.storage.db import date_from_ts

CN_TZ = timezone(timedelta(hours=8))

PLATFORM_TARGET_URL = {
    "douyin": "https://www.douyin.com/user/self?showTab=record",
    "youtube": "https://www.youtube.com/feed/history",
}

_SCROLL_INNER_JS = """(() => {
  const els = Array.from(document.querySelectorAll('div, main, section'));
  let best = document.scrollingElement || document.documentElement;
  let bestScore = (best.scrollHeight || 0) - (best.clientHeight || 0);
  for (const el of els) {
    if (el.clientHeight < 220 || el.scrollHeight <= el.clientHeight + 40) continue;
    const st = getComputedStyle(el);
    if (st.overflowY === 'auto' || st.overflowY === 'scroll' || st.overflowY === 'overlay') {
      const diff = el.scrollHeight - el.clientHeight;
      if (diff > bestScore) { best = el; bestScore = diff; }
    }
  }
  const targetTop = Math.max(0, (best.scrollHeight || 0) - (best.clientHeight || 0));
  const step = Math.max(960, Math.floor((best.clientHeight || 760) * 1.15));
  best.scrollTop = Math.min(targetTop, (best.scrollTop || 0) + step);
  const cards = document.querySelectorAll(
    '[data-e2e="user-post-list"] li, a[href*="/video/"], ytd-video-renderer, yt-lockup-view-model'
  );
  if (cards.length > 0) {
    const last = cards[cards.length - 1];
    try { last.scrollIntoView({ behavior: 'instant', block: 'end' }); } catch (_) {}
  }
  try {
    best.dispatchEvent(new WheelEvent('wheel', { deltaY: 960, bubbles: true, cancelable: true }));
    best.dispatchEvent(new Event('scroll', { bubbles: true }));
    window.dispatchEvent(new WheelEvent('wheel', { deltaY: 960, bubbles: true, cancelable: true }));
    window.dispatchEvent(new Event('scroll', { bubbles: true }));
  } catch (_) {}
  if (best !== document.scrollingElement) { window.scrollBy(0, 320); }
  const btns = Array.from(document.querySelectorAll('button, div[role="button"], span'));
  for (const b of btns) {
    const t = (b.innerText || '').trim();
    if ((t === '加载更多' || t === '点击重试' || t === '重新加载') && b.offsetParent !== null) {
      try { b.click(); } catch (_) {}
      break;
    }
  }
  return best.scrollTop || window.scrollY || 0;
})()"""

_NUDGE_REBOUND_JS = """(() => {
  const els = Array.from(document.querySelectorAll('div, main, section'));
  let best = document.scrollingElement || document.documentElement;
  let bestScore = (best.scrollHeight || 0) - (best.clientHeight || 0);
  for (const el of els) {
    if (el.clientHeight < 220 || el.scrollHeight <= el.clientHeight + 40) continue;
    const st = getComputedStyle(el);
    if (st.overflowY === 'auto' || st.overflowY === 'scroll' || st.overflowY === 'overlay') {
      const diff = el.scrollHeight - el.clientHeight;
      if (diff > bestScore) { best = el; bestScore = diff; }
    }
  }
  const bottom = Math.max(0, (best.scrollHeight || 0) - (best.clientHeight || 0));
  best.scrollTop = Math.max(0, bottom - 420);
  try { best.dispatchEvent(new Event('scroll', { bubbles: true })); } catch (_) {}
  setTimeout(() => {
    best.scrollTop = best.scrollHeight || bottom;
    try {
      best.dispatchEvent(new WheelEvent('wheel', { deltaY: 1200, bubbles: true, cancelable: true }));
      best.dispatchEvent(new Event('scroll', { bubbles: true }));
      window.dispatchEvent(new WheelEvent('wheel', { deltaY: 1200, bubbles: true, cancelable: true }));
    } catch (_) {}
  }, 180);
  return bottom;
})()"""

_DOUYIN_CLICK_LOGIN_JS = """(() => {
  const selectors = [
    '[data-e2e="login-button"]',
    'button[class*="login"]',
    '#login-pannel button',
  ];
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (el && el.offsetParent !== null) { el.click(); return 'clicked'; }
  }
  const btns = Array.from(document.querySelectorAll('button, a, div[role="button"]'));
  for (const b of btns) {
    const t = (b.innerText || '').trim();
    if ((t === '登录' || t === '立即登录' || t === '扫码登录') && b.offsetParent !== null) {
      b.click();
      return 'clicked-text';
    }
  }
  return 'none';
})()"""

_DOUYIN_SCRAPE_QR_JS = """(() => {
  const imgs = Array.from(document.querySelectorAll('img'));
  for (const img of imgs) {
    const src = img.src || '';
    const r = img.getBoundingClientRect();
    if (r.width >= 100 && r.width <= 320 && Math.abs(r.width - r.height) < 24 && src.startsWith('data:image/')) {
      return src;
    }
  }
  const cvs = Array.from(document.querySelectorAll('canvas'));
  for (const c of cvs) {
    const r = c.getBoundingClientRect();
    if (r.width >= 100 && r.width <= 320 && Math.abs(r.width - r.height) < 24) {
      try { return c.toDataURL('image/png'); } catch (_) {}
    }
  }
  return '';
})()"""


def find_local_chromium_exe() -> str | None:
    """探测本机已安装的 Edge 或 Chrome，不额外打包第三方浏览器。"""
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for p in candidates:
        if p and p.is_file():
            return str(p)
    return None


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _parse_ts_sec(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        n = int(float(val))
        return n // 1000 if n > 10_000_000_000 else max(0, n)
    except (TypeError, ValueError):
        return 0


def _valid_unix_ts(val: Any, now_ts: int) -> int:
    """仅接受合理范围内的 Unix 秒级时间戳，避免将秒级观看时长误当成 1970 年时间戳。"""
    ts = _parse_ts_sec(val)
    if 1_500_000_000 <= ts <= now_ts + 86400 * 7:
        return ts
    return 0


def _qr_text_to_data_uri(text: str) -> str:
    qr_img = qrcode.make(text).convert("RGB")
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def parse_youtube_duration_text(text: str) -> int:
    """将 '12:34' 或 '1:02:03' 格式转为秒数。"""
    parts = [p.strip() for p in (text or "").split(":") if p.strip().isdigit()]
    if not parts:
        return 0
    nums = [int(p) for p in parts]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0]


def extract_douyin_pagination(payload: dict[str, Any]) -> tuple[bool, int]:
    """从抖音历史接口响应中提取 has_more 与 max_cursor 游标。"""
    if not isinstance(payload, dict):
        return False, 0
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    raw_list = payload.get("aweme_list") or payload.get("history_list") or data.get("aweme_list") or []
    hm_raw = payload.get("has_more") if "has_more" in payload else data.get("has_more")
    if hm_raw is None:
        has_more = bool(raw_list)
    elif isinstance(hm_raw, bool):
        has_more = hm_raw
    else:
        has_more = str(hm_raw).lower() in {"1", "true"}
    cursor = _parse_ts_sec(payload.get("max_cursor") or data.get("max_cursor") or 0)
    return has_more, cursor


def parse_douyin_api_payload(
    payload: dict[str, Any],
    *,
    settings: dict[str, Any] | None = None,
    base_ts: int | None = None,
    source: str = "douyin_cdp",
) -> list[dict[str, Any]]:
    """解析抖音网页端 `/aweme/v1/web/history/read` 返回体中的真实视频记录。"""
    if not isinstance(payload, dict):
        return []
    data_box = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    raw_list = (
        payload.get("aweme_list")
        or payload.get("history_list")
        or data_box.get("aweme_list")
        or (payload.get("data") if isinstance(payload.get("data"), list) else [])
        or []
    )
    if not isinstance(raw_list, list):
        return []

    aweme_date_map: dict[str, Any] = {}
    for candidate_map in (payload.get("aweme_date"), data_box.get("aweme_date")):
        if isinstance(candidate_map, dict):
            aweme_date_map.update({str(k): v for k, v in candidate_map.items()})

    now_ts = base_ts or int(datetime.now(tz=CN_TZ).timestamp())
    cursor_ts = _valid_unix_ts(payload.get("max_cursor") or data_box.get("max_cursor"), now_ts)

    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_list):
        if not isinstance(raw, dict):
            continue
        aweme = raw.get("aweme_info") if isinstance(raw.get("aweme_info"), dict) else raw
        aweme_id = str(aweme.get("aweme_id") or aweme.get("item_id") or raw.get("aweme_id") or "").strip()
        if not aweme_id:
            continue
        title = str(aweme.get("desc") or aweme.get("item_title") or "").strip()
        author_obj = aweme.get("author") if isinstance(aweme.get("author"), dict) else {}
        author_name = str(author_obj.get("nickname") or "").strip()
        avatar_obj = author_obj.get("avatar_thumb") if isinstance(author_obj.get("avatar_thumb"), dict) else {}
        avatar_urls = avatar_obj.get("url_list") if isinstance(avatar_obj.get("url_list"), list) else []
        author_face = str(avatar_urls[0] if avatar_urls else "").strip()

        video_obj = aweme.get("video") if isinstance(aweme.get("video"), dict) else {}
        cover_obj = video_obj.get("cover") if isinstance(video_obj.get("cover"), dict) else {}
        cover_urls = cover_obj.get("url_list") if isinstance(cover_obj.get("url_list"), list) else []
        cover = str(cover_urls[0] if cover_urls else "").strip()
        if cover.startswith("http://"):
            cover = "https://" + cover[7:]

        if title in {"发现更多精彩视频", "抖音-记录美好生活", "抖音网页版", "抖音"} and not author_name and not cover:
            continue
        if not title:
            title = f"抖音视频 {aweme_id}"

        raw_dur = video_obj.get("duration") or aweme.get("duration") or 35000
        try:
            d = int(float(raw_dur))
            duration = d // 1000 if d > 2000 else max(5, d)
        except (TypeError, ValueError):
            duration = 35

        ts = (
            _valid_unix_ts(aweme_date_map.get(aweme_id), now_ts)
            or _valid_unix_ts(raw.get("view_time"), now_ts)
            or _valid_unix_ts(raw.get("last_watch_time"), now_ts)
            or _valid_unix_ts(raw.get("watch_time"), now_ts)
            or _valid_unix_ts(aweme.get("watch_time"), now_ts)
            or (max(1, cursor_ts - idx * 25) if cursor_ts > 0 else 0)
            or max(1, now_ts - idx * 25)
        )

        rec = {
            "platform": "douyin",
            "item_key": f"dy:{aweme_id}",
            "bvid": aweme_id,
            "business": "douyin",
            "title": title[:180],
            "author_name": author_name,
            "author_face": author_face,
            "tag_name": "抖音",
            "tname": "抖音",
            "cover": cover,
            "url": f"https://www.douyin.com/video/{aweme_id}",
            "duration": duration,
            "progress": -2,
            "view_at": ts,
            "view_date": date_from_ts(ts),
            "watch_count": 1,
            "device_type": "mobile",
            "is_like": bool((aweme.get("user_digged") or 0) == 1),
            "is_fav": bool((aweme.get("collect_stat") or 0) == 1),
            "source": source,
        }
        items.append(enrich_classification(rec, settings))
    return items


def _read_runs_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj.strip()
    if not isinstance(obj, dict):
        return ""
    if obj.get("simpleText"):
        return str(obj["simpleText"]).strip()
    runs = obj.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict)).strip()
    if obj.get("content"):
        return str(obj["content"]).strip()
    return ""


_MONTH_EN = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_WEEKDAY_MAP = {
    "星期一": 0, "周一": 0, "monday": 0,
    "星期二": 1, "周二": 1, "tuesday": 1,
    "星期三": 2, "周三": 2, "wednesday": 2,
    "星期四": 3, "周四": 3, "thursday": 3,
    "星期五": 4, "周五": 4, "friday": 4,
    "星期六": 5, "周六": 5, "saturday": 5,
    "星期日": 6, "星期天": 6, "周日": 6, "周天": 6, "sunday": 6,
}


def _parse_yt_section_ts(header_text: str, now_ts: int) -> int:
    """将 YouTube 历史页分组标题（今天/昨天/星期三/11月18日/Nov 18）转为精确日期时间戳。"""
    text = (header_text or "").strip()
    if not text:
        return now_ts
    low = text.lower()
    now_dt = datetime.fromtimestamp(now_ts, tz=CN_TZ)
    today = now_dt.date()

    if low in {"今天", "today"}:
        return now_ts
    if low in {"昨天", "yesterday"}:
        d = today - timedelta(days=1)
        return int(datetime(d.year, d.month, d.day, 20, 0, 0, tzinfo=CN_TZ).timestamp())
    if low in _WEEKDAY_MAP:
        target_wd = _WEEKDAY_MAP[low]
        delta = (today.weekday() - target_wd) % 7
        if delta == 0:
            delta = 7
        d = today - timedelta(days=delta)
        return int(datetime(d.year, d.month, d.day, 20, 0, 0, tzinfo=CN_TZ).timestamp())

    m_zh_full = re.match(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if m_zh_full:
        y, mo, da = int(m_zh_full.group(1)), int(m_zh_full.group(2)), int(m_zh_full.group(3))
        try:
            return int(datetime(y, mo, da, 20, 0, 0, tzinfo=CN_TZ).timestamp())
        except ValueError:
            return now_ts

    m_zh_md = re.match(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if m_zh_md:
        mo, da = int(m_zh_md.group(1)), int(m_zh_md.group(2))
        y = today.year
        try:
            cand = datetime(y, mo, da, 20, 0, 0, tzinfo=CN_TZ)
            if cand.date() > today:
                cand = datetime(y - 1, mo, da, 20, 0, 0, tzinfo=CN_TZ)
            return int(cand.timestamp())
        except ValueError:
            return now_ts

    m_en = re.match(r"([A-Za-z]{3,9})\s+(\d{1,2})(?:,\s*(\d{4}))?$", text)
    if m_en:
        mo = _MONTH_EN.get(m_en.group(1)[:3].lower(), 0)
        da = int(m_en.group(2))
        y = int(m_en.group(3)) if m_en.group(3) else today.year
        if mo:
            try:
                cand = datetime(y, mo, da, 20, 0, 0, tzinfo=CN_TZ)
                if not m_en.group(3) and cand.date() > today:
                    cand = datetime(y - 1, mo, da, 20, 0, 0, tzinfo=CN_TZ)
                return int(cand.timestamp())
            except ValueError:
                return now_ts

    return now_ts


def extract_youtube_continuations(payload: Any) -> list[str]:
    """从 YouTube InnerTube 结构中提取分页 continuation token。"""
    tokens: list[str] = []
    if not isinstance(payload, (dict, list)):
        return tokens

    def _walk(node: Any) -> None:
        if isinstance(node, list):
            for ch in node:
                _walk(ch)
            return
        if not isinstance(node, dict):
            return
        cmd = node.get("continuationCommand")
        if isinstance(cmd, dict) and cmd.get("token"):
            tok = str(cmd["token"]).strip()
            if tok and tok not in tokens:
                tokens.append(tok)
        for v in node.values():
            if isinstance(v, (dict, list)):
                _walk(v)

    _walk(payload)
    return tokens


def parse_youtube_innertube_payload(
    payload: Any,
    *,
    settings: dict[str, Any] | None = None,
    base_ts: int | None = None,
    source: str = "youtube_cdp",
) -> list[dict[str, Any]]:
    """递归提取 YouTube InnerTube (`FEhistory` / `ytInitialData`) 中的真实历史视频节点，并继承日期分组标题时间。"""
    if not isinstance(payload, (dict, list)):
        return []

    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    now_ts = base_ts or int(datetime.now(tz=CN_TZ).timestamp())
    sec_counters: dict[int, int] = {}

    def _next_ts(section_ts: int) -> int:
        idx = sec_counters.get(section_ts, 0)
        sec_counters[section_ts] = idx + 1
        return max(1, section_ts - idx * 60)

    def _walk(node: Any, section_ts: int) -> None:
        if isinstance(node, list):
            for child in node:
                _walk(child, section_ts)
            return
        if not isinstance(node, dict):
            return

        # 分组标题日期（今天 / 昨天 / 星期X / M月D日）
        isr = node.get("itemSectionRenderer")
        if isinstance(isr, dict):
            hdr = (isr.get("header") or {}).get("itemSectionHeaderRenderer") or {}
            hdr_title = _read_runs_text(hdr.get("title"))
            next_ts = _parse_yt_section_ts(hdr_title, now_ts) if hdr_title else section_ts
            _walk(isr.get("contents") or [], next_ts)
            return

        # 经典 videoRenderer
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            vid = str(vr["videoId"]).strip()
            if vid and vid not in seen_ids:
                seen_ids.add(vid)
                title = _read_runs_text(vr.get("title")) or f"油管视频 {vid}"
                author = (
                    _read_runs_text(vr.get("ownerText"))
                    or _read_runs_text(vr.get("longBylineText"))
                    or _read_runs_text(vr.get("shortBylineText"))
                )
                dur_sec = parse_youtube_duration_text(_read_runs_text(vr.get("lengthText"))) or 420
                pct = 0
                for ov in vr.get("thumbnailOverlays") or []:
                    if isinstance(ov, dict) and isinstance(ov.get("thumbnailOverlayResumePlaybackRenderer"), dict):
                        pct = int(ov["thumbnailOverlayResumePlaybackRenderer"].get("percentDurationWatched") or 0)
                        break
                thumbs = (vr.get("thumbnail") or {}).get("thumbnails") or []
                cover = (
                    str(thumbs[-1].get("url") or "")
                    if thumbs and isinstance(thumbs[-1], dict)
                    else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                )
                progress = -1 if pct >= 90 else (int(dur_sec * pct / 100) if pct > 0 else -2)
                ts = _next_ts(section_ts)
                rec = {
                    "platform": "youtube",
                    "item_key": f"yt:{vid}",
                    "bvid": vid,
                    "business": "youtube",
                    "title": title[:180],
                    "author_name": author,
                    "tag_name": "油管",
                    "tname": "油管",
                    "cover": cover or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "duration": dur_sec,
                    "progress": progress,
                    "view_at": ts,
                    "view_date": date_from_ts(ts),
                    "watch_count": 1,
                    "device_type": "web",
                    "source": source,
                }
                found.append(enrich_classification(rec, settings))

        # 新版 lockupViewModel
        lv = node.get("lockupViewModel")
        if isinstance(lv, dict) and lv.get("contentId"):
            vid = str(lv["contentId"]).strip()
            if len(vid) >= 8 and vid not in seen_ids:
                meta = lv.get("metadata") or {}
                lockup_meta = meta.get("lockupMetadataViewModel") or {}
                title = _read_runs_text(lockup_meta.get("title"))
                if title:
                    seen_ids.add(vid)
                    rows = ((lockup_meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows") or []
                    author = ""
                    if rows and isinstance(rows[0], dict):
                        parts = rows[0].get("metadataParts") or []
                        if parts and isinstance(parts[0], dict):
                            author = _read_runs_text(parts[0].get("text"))
                    ts = _next_ts(section_ts)
                    rec = {
                        "platform": "youtube",
                        "item_key": f"yt:{vid}",
                        "bvid": vid,
                        "business": "youtube",
                        "title": title[:180],
                        "author_name": author,
                        "tag_name": "油管",
                        "tname": "油管",
                        "cover": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "duration": 420,
                        "progress": -2,
                        "view_at": ts,
                        "view_date": date_from_ts(ts),
                        "watch_count": 1,
                        "device_type": "web",
                        "source": source,
                    }
                    found.append(enrich_classification(rec, settings))

        for val in node.values():
            if isinstance(val, (dict, list)):
                _walk(val, section_ts)

    _walk(payload, now_ts)
    return found


class PlatformCaptureManager:
    """管理本机隔离 Edge/Chrome 窗口的 CDP 扫码捕获、自动翻页与进程清理。"""

    def __init__(
        self,
        paths: AppPaths,
        on_ingest: Callable[[list[dict[str, Any]], str], dict[str, Any]],
        get_settings: Callable[[], dict[str, Any]],
        on_finish: Callable[[str, int, int, str], None] | None = None,
    ) -> None:
        self.paths = paths
        self.on_ingest = on_ingest
        self.get_settings = get_settings
        self.on_finish = on_finish
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._procs: dict[str, subprocess.Popen[Any]] = {}
        self._stops: dict[str, threading.Event] = {}
        self._reveals: dict[str, threading.Event] = {}
        self._hides: dict[str, threading.Event] = {}

    def get_status(self, platform: str) -> dict[str, Any]:
        plat = platform.strip().lower()
        exe = find_local_chromium_exe()
        profile_dir = self.paths.sessions_dir / f"{plat}_profile"
        with self._lock:
            st = dict(self._sessions.get(plat) or {})
        return {
            "platform": plat,
            "browser_found": bool(exe),
            "has_profile": profile_dir.exists() and any(profile_dir.iterdir()) if profile_dir.exists() else False,
            "state": st.get("state", "idle"),
            "mode": st.get("mode", "auto"),
            "captured_count": int(st.get("captured_count", 0)),
            "new_count": int(st.get("new_count", 0)),
            "qr_data_uri": st.get("qr_data_uri", ""),
            "window_visible": bool(st.get("window_visible", False)),
            "needs_verify": bool(st.get("needs_verify", False)),
            "message": st.get("message", "未启动" if exe else "未检测到 Edge 或 Chrome 浏览器"),
        }

    def start_session(self, platform: str, *, mode: str = "auto") -> dict[str, Any]:
        plat = platform.strip().lower()
        if plat not in PLATFORM_TARGET_URL:
            raise ValueError("仅支持 douyin 或 youtube")
        exe = find_local_chromium_exe()
        if not exe:
            raise RuntimeError("未检测到本机 Microsoft Edge 或 Chrome 浏览器，请改用导入历史文件")

        self.stop_session(plat)

        profile_dir = self.paths.sessions_dir / f"{plat}_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        port = _find_free_port()
        stop_ev = threading.Event()
        reveal_ev = threading.Event()
        hide_ev = threading.Event()

        offscreen_qr = plat == "douyin" and mode in {"auto", "qr"}
        cmd = [
            exe,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1120,760",
            f"--app={PLATFORM_TARGET_URL[plat]}",
        ]
        if offscreen_qr:
            cmd.insert(5, "--window-position=-2400,-2400")

        popen_kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if flags:
                popen_kwargs["creationflags"] = flags
            if offscreen_qr:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 4  # SW_SHOWNOACTIVATE，避免抢焦点
                popen_kwargs["startupinfo"] = si

        proc = subprocess.Popen(cmd, **popen_kwargs)

        with self._lock:
            self._procs[plat] = proc
            self._stops[plat] = stop_ev
            self._reveals[plat] = reveal_ev
            self._hides[plat] = hide_ev
            self._sessions[plat] = {
                "state": "waiting_login",
                "mode": "qr" if offscreen_qr else "window",
                "captured_count": 0,
                "new_count": 0,
                "qr_data_uri": "",
                "window_visible": not offscreen_qr,
                "needs_verify": False,
                "message": "正在准备抖音二维码与登录态..." if offscreen_qr else "已打开独立窗口，请登录后停留在观看历史页...",
            }

        t = threading.Thread(
            target=self._run_worker,
            args=(plat, port, proc, stop_ev, reveal_ev, hide_ev, offscreen_qr),
            daemon=True,
        )
        t.start()
        return self.get_status(plat)

    def reveal_session(self, platform: str) -> dict[str, Any]:
        """将后台隐身运行的采集窗口移回桌面前台（如遇到滑块验证）。"""
        plat = platform.strip().lower()
        with self._lock:
            ev = self._reveals.get(plat)
            st = self._sessions.get(plat)
            if ev is not None:
                ev.set()
            if st is not None:
                st["window_visible"] = True
                st["message"] = "已切出官方窗口，请在窗口内完成验证或登录"
        return self.get_status(plat)

    def stop_session(self, platform: str) -> dict[str, Any]:
        plat = platform.strip().lower()
        with self._lock:
            ev = self._stops.pop(plat, None)
            self._reveals.pop(plat, None)
            self._hides.pop(plat, None)
            proc = self._procs.pop(plat, None)
            st = self._sessions.get(plat)
        if ev:
            ev.set()
        self._terminate_proc(proc)
        if st and st.get("state") in {"waiting_login", "capturing"}:
            with self._lock:
                cap = int(st.get("captured_count", 0))
                new_c = int(st.get("new_count", 0))
                self._sessions[plat]["state"] = "done"
                self._sessions[plat]["qr_data_uri"] = ""
                self._sessions[plat]["window_visible"] = False
                self._sessions[plat]["message"] = f"同步已结束（捕获 {cap} 条，新增 {new_c} 条）"
            if cap > 0 and self.on_finish is not None:
                try:
                    self.on_finish(plat, cap, new_c, f"手动结束{plat}同步，捕获 {cap} 条（新增 {new_c} 条）")
                except Exception:
                    pass
        return self.get_status(plat)

    def stop_all(self) -> None:
        for plat in list(self._procs.keys()):
            self.stop_session(plat)

    @staticmethod
    def _terminate_proc(proc: subprocess.Popen[Any] | None) -> None:
        if not proc or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _run_worker(
        self,
        plat: str,
        port: int,
        proc: subprocess.Popen[Any],
        stop_ev: threading.Event,
        reveal_ev: threading.Event,
        hide_ev: threading.Event,
        offscreen_qr: bool,
    ) -> None:
        try:
            asyncio.run(self._cdp_loop(plat, port, proc, stop_ev, reveal_ev, hide_ev, offscreen_qr))
        except Exception as exc:
            with self._lock:
                cur = self._sessions.get(plat, {})
                if cur.get("state") != "done":
                    self._sessions[plat] = {
                        **cur,
                        "state": "error",
                        "qr_data_uri": "",
                        "message": f"采集会话已结束：{exc}",
                    }
        finally:
            self._terminate_proc(proc)
            with self._lock:
                if self._procs.get(plat) is proc:
                    self._procs.pop(plat, None)

    async def _set_window_bounds(self, ws: Any, seq: int, *, visible: bool) -> int:
        seq += 1
        await ws.send(json.dumps({"id": seq, "method": "Browser.getWindowForTarget", "params": {}}))
        return seq

    async def _cdp_loop(
        self,
        plat: str,
        port: int,
        proc: subprocess.Popen[Any],
        stop_ev: threading.Event,
        reveal_ev: threading.Event,
        hide_ev: threading.Event,
        offscreen_qr: bool,
    ) -> None:
        import websockets  # noqa: PLC0415

        ws_url = ""
        for _ in range(30):
            if stop_ev.is_set() or proc.poll() is not None:
                return
            try:
                async with httpx.AsyncClient(timeout=1.5) as hc:
                    resp = await hc.get(f"http://127.0.0.1:{port}/json")
                    if resp.status_code == 200:
                        targets = resp.json()
                        for tg in targets:
                            if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                                ws_url = str(tg["webSocketDebuggerUrl"])
                                break
                if ws_url:
                    break
            except Exception:
                pass
            await asyncio.sleep(0.4)

        if not ws_url:
            raise RuntimeError("未能连接到独立浏览器的调试端口")

        pending_req: dict[str, str] = {}
        eval_id_seq = 100
        seen_keys: set[str] = set()
        body_req_map: dict[int, str] = {}
        win_req_map: dict[int, bool] = {}

        started_at = time.monotonic()
        last_scroll_at = 0.0
        last_dom_at = 0.0
        last_ingest_at = 0.0
        clicked_login = False
        scraped_qr = False
        consecutive_no_more = 0
        reached_api_end = False
        stagnant_scrolls = 0
        prev_captured_at_scroll = 0
        history_pages = 0
        deadline = started_at + 600.0

        async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
            await ws.send(json.dumps({"id": 1, "method": "Network.enable"}))
            await ws.send(json.dumps({"id": 2, "method": "Runtime.enable"}))

            while not stop_ev.is_set() and proc.poll() is None and time.monotonic() < deadline:
                now = time.monotonic()
                with self._lock:
                    cur_st = dict(self._sessions.get(plat) or {})
                state_now = str(cur_st.get("state") or "waiting_login")

                if reveal_ev.is_set():
                    reveal_ev.clear()
                    eval_id_seq += 1
                    win_req_map[eval_id_seq] = True
                    await ws.send(json.dumps({"id": eval_id_seq, "method": "Browser.getWindowForTarget", "params": {}}))
                elif hide_ev.is_set():
                    hide_ev.clear()
                    eval_id_seq += 1
                    win_req_map[eval_id_seq] = False
                    await ws.send(json.dumps({"id": eval_id_seq, "method": "Browser.getWindowForTarget", "params": {}}))

                # 抖音二维码引导：4秒无数据且无二维码时尝试触发登录弹窗，8秒补抓 DOM QR
                if plat == "douyin" and offscreen_qr and state_now == "waiting_login":
                    if not clicked_login and (now - started_at) >= 4.0 and not cur_st.get("qr_data_uri"):
                        clicked_login = True
                        eval_id_seq += 1
                        await ws.send(json.dumps({
                            "id": eval_id_seq,
                            "method": "Runtime.evaluate",
                            "params": {"expression": _DOUYIN_CLICK_LOGIN_JS, "returnByValue": True},
                        }))
                    elif not scraped_qr and (now - started_at) >= 7.5 and not cur_st.get("qr_data_uri"):
                        scraped_qr = True
                        eval_id_seq += 1
                        await ws.send(json.dumps({
                            "id": eval_id_seq,
                            "method": "Runtime.evaluate",
                            "params": {"expression": _DOUYIN_SCRAPE_QR_JS, "returnByValue": True},
                        }))

                if plat == "youtube" and now - last_dom_at >= 3.5:
                    last_dom_at = now
                    eval_id_seq += 1
                    await ws.send(
                        json.dumps(
                            {
                                "id": eval_id_seq,
                                "method": "Runtime.evaluate",
                                "params": {
                                    "expression": "JSON.stringify(window.ytInitialData || null)",
                                    "returnByValue": True,
                                },
                            }
                        )
                    )

                # 仅在进入历史捕获阶段（或油管窗口内）执行多策略滚动翻页
                if (state_now == "capturing" or plat == "youtube") and now - last_scroll_at >= 1.9:
                    last_scroll_at = now
                    cur_cap = int(cur_st.get("captured_count", 0))
                    if state_now == "capturing" and cur_cap == prev_captured_at_scroll and last_ingest_at > 0:
                        stagnant_scrolls += 1
                    else:
                        stagnant_scrolls = 0
                    prev_captured_at_scroll = cur_cap

                    if state_now == "capturing" and (
                        consecutive_no_more >= 2
                        or (consecutive_no_more == 1 and stagnant_scrolls >= 4 and last_ingest_at > 0 and (now - last_ingest_at) >= 10.0)
                        or (stagnant_scrolls >= 12 and last_ingest_at > 0 and (now - last_ingest_at) >= 24.0)
                        or history_pages >= 250
                    ):
                        if consecutive_no_more >= 1:
                            reached_api_end = True
                        break

                    use_rebound = state_now == "capturing" and stagnant_scrolls in {4, 8}
                    eval_id_seq += 1
                    await ws.send(
                        json.dumps(
                            {
                                "id": eval_id_seq,
                                "method": "Runtime.evaluate",
                                "params": {
                                    "expression": _NUDGE_REBOUND_JS if use_rebound else _SCROLL_INNER_JS,
                                    "returnByValue": True,
                                },
                            }
                        )
                    )

                try:
                    raw_msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue

                msg = json.loads(raw_msg)
                mid = msg.get("id")
                method = msg.get("method")
                params = msg.get("params") or {}

                if method == "Network.responseReceived":
                    url = str((params.get("response") or {}).get("url") or "")
                    req_id = str(params.get("requestId") or "")
                    if plat == "douyin":
                        if "/aweme/v1/web/history/read" in url:
                            pending_req[req_id] = "douyin_history"
                        elif "get_qrcode" in url:
                            pending_req[req_id] = "douyin_qr"
                        elif "check_qrconnect" in url:
                            pending_req[req_id] = "douyin_qr_check"
                        elif any(k in url for k in ("verify.snssdk.com", "rmc.bytedance.com", "captcha")):
                            with self._lock:
                                cur = self._sessions.get(plat, {})
                                if cur.get("state") == "waiting_login":
                                    cur["needs_verify"] = True
                                    cur["window_visible"] = True
                                    cur["message"] = "检测到安全滑块验证，已在官方窗口中展示，完成后将自动继续"
                            reveal_ev.set()
                    elif plat == "youtube" and "/youtubei/v1/browse" in url:
                        pending_req[req_id] = "youtube_browse"

                elif method == "Network.loadingFinished":
                    req_id = str(params.get("requestId") or "")
                    kind = pending_req.pop(req_id, None)
                    if kind:
                        eval_id_seq += 1
                        body_req_map[eval_id_seq] = kind
                        await ws.send(
                            json.dumps(
                                {
                                    "id": eval_id_seq,
                                    "method": "Network.getResponseBody",
                                    "params": {"requestId": req_id},
                                }
                            )
                        )

                elif mid is not None and mid in win_req_map:
                    show_win = win_req_map.pop(mid)
                    win_id = (msg.get("result") or {}).get("windowId")
                    if win_id is not None:
                        eval_id_seq += 1
                        bounds = (
                            {"left": 120, "top": 70, "width": 1120, "height": 760, "windowState": "normal"}
                            if show_win
                            else {"left": -2400, "top": -2400, "width": 1120, "height": 760}
                        )
                        await ws.send(json.dumps({
                            "id": eval_id_seq,
                            "method": "Browser.setWindowBounds",
                            "params": {"windowId": int(win_id), "bounds": bounds},
                        }))

                elif mid is not None and mid in body_req_map:
                    kind = body_req_map.pop(mid)
                    body_text = str(((msg.get("result") or {}).get("body")) or "")
                    if not body_text:
                        continue
                    if kind == "douyin_qr":
                        self._handle_douyin_qr_body(plat, body_text)
                    elif kind == "douyin_qr_check":
                        self._handle_douyin_qr_check(plat, body_text)
                    else:
                        if kind == "douyin_history":
                            history_pages += 1
                            if offscreen_qr:
                                hide_ev.set()
                            try:
                                hm, _ = extract_douyin_pagination(json.loads(body_text))
                                if hm:
                                    consecutive_no_more = 0
                                else:
                                    consecutive_no_more += 1
                                    if consecutive_no_more == 1:
                                        eval_id_seq += 1
                                        await ws.send(
                                            json.dumps(
                                                {
                                                    "id": eval_id_seq,
                                                    "method": "Runtime.evaluate",
                                                    "params": {"expression": _NUDGE_REBOUND_JS, "returnByValue": True},
                                                }
                                            )
                                        )
                            except ValueError:
                                pass
                        added_cnt = self._ingest_captured_json(plat, kind, body_text, seen_keys, page_num=history_pages)
                        if added_cnt > 0:
                            last_ingest_at = time.monotonic()

                elif mid is not None and isinstance((msg.get("result") or {}).get("result"), dict):
                    val = msg["result"]["result"].get("value")
                    if isinstance(val, str):
                        if plat == "youtube" and val.startswith("{") and ("videoRenderer" in val or "lockupViewModel" in val):
                            added_cnt = self._ingest_captured_json(plat, "youtube_initial", val, seen_keys)
                            if added_cnt > 0:
                                last_ingest_at = time.monotonic()
                        elif plat == "douyin" and val.startswith("data:image/"):
                            with self._lock:
                                cur = self._sessions.get(plat, {})
                                if cur.get("state") == "waiting_login" and not cur.get("qr_data_uri"):
                                    cur["qr_data_uri"] = val
                                    cur["message"] = "请使用抖音 App 扫码登录"

        with self._lock:
            cur = self._sessions.get(plat, {})
            if cur.get("state") != "error":
                cap = int(cur.get("captured_count", 0))
                new_c = int(cur.get("new_count", 0))
                if cap > 0:
                    suffix = "（已达抖音网页端接口保留上限）" if plat == "douyin" and reached_api_end else ""
                    msg_done = f"自动同步完成，共捕获 {cap} 条，新增 {new_c} 条{suffix}"
                else:
                    msg_done = "同步结束，暂未捕获到新记录"
                self._sessions[plat] = {
                    **cur,
                    "state": "done",
                    "qr_data_uri": "",
                    "window_visible": False,
                    "needs_verify": False,
                    "message": msg_done,
                }
            else:
                cap = int(cur.get("captured_count", 0))
                new_c = int(cur.get("new_count", 0))
                msg_done = ""

        if msg_done and cap > 0 and self.on_finish is not None:
            try:
                self.on_finish(plat, cap, new_c, msg_done)
            except Exception:
                pass

    def _handle_douyin_qr_body(self, plat: str, body_text: str) -> None:
        try:
            obj = json.loads(body_text)
        except ValueError:
            return
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        raw_qr = str(data.get("qrcode") or "").strip()
        idx_url = str(data.get("qrcode_index_url") or data.get("url") or "").strip()
        qr_uri = ""
        if raw_qr.startswith("data:image/"):
            qr_uri = raw_qr
        elif raw_qr and len(raw_qr) > 100 and not raw_qr.startswith("http"):
            qr_uri = "data:image/png;base64," + raw_qr
        elif idx_url:
            qr_uri = _qr_text_to_data_uri(idx_url)
        elif raw_qr.startswith("http"):
            qr_uri = _qr_text_to_data_uri(raw_qr)

        if qr_uri:
            with self._lock:
                cur = self._sessions.get(plat, {})
                if cur.get("state") == "waiting_login":
                    cur["qr_data_uri"] = qr_uri
                    cur["message"] = "请使用抖音 App 扫码登录"

    def _handle_douyin_qr_check(self, plat: str, body_text: str) -> None:
        try:
            obj = json.loads(body_text)
        except ValueError:
            return
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        status = str(data.get("status") or "").lower()
        with self._lock:
            cur = self._sessions.get(plat, {})
            if cur.get("state") != "waiting_login":
                return
            if status in {"2", "scanned"}:
                cur["message"] = "已扫码，请在抖音 App 点击确认登录"
            elif status in {"3", "confirmed"}:
                cur["qr_data_uri"] = ""
                cur["message"] = "登录成功，正在自动读取历史列表..."
            elif status in {"4", "5", "expired"}:
                cur["message"] = "二维码已过期，正在刷新..."

    def _ingest_captured_json(
        self,
        plat: str,
        kind: str,
        body_text: str,
        seen_keys: set[str],
        *,
        page_num: int = 0,
    ) -> int:
        try:
            payload = json.loads(body_text)
        except ValueError:
            return 0
        settings = self.get_settings()
        if plat == "douyin":
            items = parse_douyin_api_payload(payload, settings=settings)
        else:
            items = parse_youtube_innertube_payload(payload, settings=settings)
        if not items:
            return 0

        fresh = [it for it in items if it["item_key"] not in seen_keys]
        if not fresh:
            return 0
        for it in fresh:
            seen_keys.add(it["item_key"])

        res = self.on_ingest(fresh, kind)
        with self._lock:
            cur = self._sessions.get(plat, {})
            cap = int(cur.get("captured_count", 0)) + len(fresh)
            new_c = int(cur.get("new_count", 0)) + int(res.get("new", 0))
            page_tag = f"（第 {page_num} 页）" if page_num > 0 else ""
            self._sessions[plat] = {
                **cur,
                "state": "capturing",
                "qr_data_uri": "",
                "window_visible": False if plat == "douyin" and cur.get("mode") == "qr" else cur.get("window_visible", False),
                "needs_verify": False,
                "captured_count": cap,
                "new_count": new_c,
                "message": f"正在自动翻页同步{page_tag}：已捕获 {cap} 条（新增 {new_c} 条）",
            }
        return len(fresh)

"""本机浏览器（Edge / Chrome）观看记录一键只读同步器：无感提取抖音与油管观看记录，零手动导出。"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from bili_echo.analytics.classifier import enrich_classification
from bili_echo.storage.db import date_from_ts

CN_TZ = timezone(timedelta(hours=8))
CHROME_EPOCH_OFFSET_SEC = 11644473600


def _chrome_ts_to_unix(chrome_us: int) -> int:
    if not chrome_us or chrome_us <= 0:
        return 0
    return max(0, int(chrome_us // 1_000_000) - CHROME_EPOCH_OFFSET_SEC)


def _discover_browser_history_dbs() -> list[tuple[str, Path]]:
    """探测本机 Edge / Chrome / Brave / Vivaldi / Opera 常见配置目录的 History SQLite 文件（只读）。"""
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    roaming_app = Path(os.environ.get("APPDATA", ""))
    candidates: list[tuple[str, Path]] = []

    chromium_roots = [
        ("Edge", local_app / "Microsoft" / "Edge" / "User Data"),
        ("Chrome", local_app / "Google" / "Chrome" / "User Data"),
        ("Brave", local_app / "BraveSoftware" / "Brave-Browser" / "User Data"),
        ("Vivaldi", local_app / "Vivaldi" / "User Data"),
    ]
    if local_app.exists():
        for browser_name, user_data in chromium_roots:
            if not user_data.exists():
                continue
            for profile_dir in [user_data / "Default", *sorted(user_data.glob("Profile *"))]:
                hist_db = profile_dir / "History"
                if hist_db.is_file():
                    candidates.append((f"{browser_name} ({profile_dir.name})", hist_db))

    if roaming_app.exists():
        for opera_name, opera_dir in [
            ("Opera", roaming_app / "Opera Software" / "Opera Stable"),
            ("Opera GX", roaming_app / "Opera Software" / "Opera GX Stable"),
        ]:
            hist_db = opera_dir / "History"
            if hist_db.is_file():
                candidates.append((opera_name, hist_db))
    return candidates


def _extract_yt_id(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if "youtu.be" in host:
        return parsed.path.strip("/").split("/")[0]
    qs = parse_qs(parsed.query)
    if qs.get("v"):
        return str(qs["v"][0])
    m = re.search(r"/(?:shorts|live)/([A-Za-z0-9_-]{6,})", parsed.path)
    return m.group(1) if m else ""


def _extract_douyin_id(url: str) -> str:
    parsed = urlparse(url)
    m = re.search(r"/(?:video|note)/(\d{10,})", parsed.path)
    if m:
        return m.group(1)
    qs = parse_qs(parsed.query)
    if qs.get("modal_id"):
        return str(qs["modal_id"][0])
    return ""


def _clean_page_title(title: str, platform: str) -> str:
    t = (title or "").strip()
    if platform == "youtube":
        t = re.sub(r"^\(\d+\)\s*", "", t)
        t = re.sub(r"\s*-\s*YouTube\s*$", "", t, flags=re.I)
    elif platform == "douyin":
        t = re.sub(r"\s*-\s*抖音.*$", "", t)
    return t.strip()


def parse_browser_history_rows(
    rows: list[dict[str, Any]],
    platform: str,
    *,
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """将浏览器 History 表行数据标准化并去重为回响历史条目。"""
    plat = platform.strip().lower()
    dedup: dict[str, dict[str, Any]] = {}

    for r in rows:
        url = str(r.get("url") or "").strip()
        ts = _chrome_ts_to_unix(int(r.get("last_visit_time") or 0))
        if ts <= 0:
            continue
        raw_title = _clean_page_title(str(r.get("title") or ""), plat)
        if plat == "youtube":
            vid = _extract_yt_id(url)
            if not vid:
                continue
            item_key = f"yt:{vid}"
            clean_url = f"https://www.youtube.com/watch?v={vid}"
            cover = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            title = raw_title or f"油管视频 {vid}"
            zone = "油管"
            est_dur = 480
        else:
            vid = _extract_douyin_id(url)
            if not vid:
                continue
            item_key = f"dy:{vid}"
            clean_url = f"https://www.douyin.com/video/{vid}"
            cover = ""
            title = raw_title or f"抖音视频 {vid}"
            zone = "抖音"
            est_dur = 60

        visit_cnt = max(1, int(r.get("visit_count") or 1))
        existing = dedup.get(item_key)
        if existing and existing["view_at"] >= ts:
            existing["watch_count"] = max(existing["watch_count"], visit_cnt)
            continue

        rec = {
            "platform": plat,
            "item_key": item_key,
            "bvid": vid,
            "business": plat,
            "title": title[:180],
            "author_name": "",
            "tag_name": zone,
            "tname": zone,
            "cover": cover,
            "url": clean_url,
            "duration": est_dur,
            "progress": -2,
            "view_at": ts,
            "view_date": date_from_ts(ts),
            "watch_count": visit_cnt,
            "device_type": "web",
            "source": f"{plat}_browser_sync",
        }
        dedup[item_key] = enrich_classification(rec, settings)

    return sorted(dedup.values(), key=lambda x: x["view_at"], reverse=True)


def sync_from_local_browsers(
    platform: str,
    *,
    days: int = 365,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """从本机 Chromium 系浏览器 History 临时只读副本提取抖音或油管观看历史。"""
    plat = platform.strip().lower()
    if plat not in {"douyin", "youtube"}:
        raise ValueError("仅支持同步 douyin 或 youtube")

    dbs = _discover_browser_history_dbs()
    if not dbs:
        return {
            "items": [],
            "browsers_scanned": [],
            "message": "未在本机检测到 Edge / Chrome / Brave / Vivaldi / Opera 浏览器记录目录",
        }

    cutoff_unix = int((datetime.now(tz=CN_TZ) - timedelta(days=max(7, days))).timestamp())
    cutoff_chrome = (cutoff_unix + CHROME_EPOCH_OFFSET_SEC) * 1_000_000

    like_clauses = (
        [
            "url LIKE '%youtube.com/watch%'",
            "url LIKE '%music.youtube.com/watch%'",
            "url LIKE '%m.youtube.com/watch%'",
            "url LIKE '%youtube.com/shorts/%'",
            "url LIKE '%youtu.be/%'",
        ]
        if plat == "youtube"
        else ["url LIKE '%douyin.com/video/%'", "url LIKE '%douyin.com/note/%'", "url LIKE '%douyin.com/%modal_id=%'"]
    )
    where_sql = f"({' OR '.join(like_clauses)}) AND last_visit_time >= ?"

    all_rows: list[dict[str, Any]] = []
    scanned_names: list[str] = []

    with tempfile.TemporaryDirectory(prefix="echo_browser_") as tmpdir:
        for idx, (bname, src_path) in enumerate(dbs):
            tmp_copy = Path(tmpdir) / f"hist_{idx}.sqlite"
            try:
                shutil.copy2(src_path, tmp_copy)
            except OSError:
                continue
            scanned_names.append(bname)
            try:
                conn = sqlite3.connect(f"file:{tmp_copy}?mode=ro", uri=True)
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    f"SELECT url, title, visit_count, last_visit_time FROM urls WHERE {where_sql} ORDER BY last_visit_time DESC LIMIT 5000",
                    (cutoff_chrome,),
                ).fetchall()
                all_rows.extend(dict(r) for r in rows)
                conn.close()
            except sqlite3.Error:
                continue

    items = parse_browser_history_rows(all_rows, plat, settings=settings)
    return {
        "items": items,
        "browsers_scanned": scanned_names,
        "message": f"已扫描本机 {', '.join(scanned_names)}，提取 {len(items)} 条记录",
    }

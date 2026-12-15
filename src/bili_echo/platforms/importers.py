"""抖音 & 油管（YouTube）观看记录标准化导入器：严格按 platform 字段与前缀分桶，绝不与 B站数据冲突。"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Any
from urllib.parse import parse_qs, urlparse

from bili_echo.analytics.classifier import enrich_classification
from bili_echo.storage.db import date_from_ts

CN_TZ = timezone(timedelta(hours=8))


def _parse_any_timestamp(val: Any) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, (int, float)):
        n = int(val)
        return n // 1000 if n > 10_000_000_000 else max(0, n)
    s = str(val).strip()
    if s.isdigit():
        n = int(s)
        return n // 1000 if n > 10_000_000_000 else max(0, n)
    # ISO-8601 (如 Google Takeout: 2026-12-10T14:23:11.123Z)
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=CN_TZ)
        return max(0, int(dt.timestamp()))
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y年%m月%d日 %H:%M:%S"):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=CN_TZ)
            return max(0, int(dt.timestamp()))
        except ValueError:
            continue
    return 0


def _extract_yt_video_id(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if "youtu.be" in host:
        return parsed.path.strip("/").split("/")[0]
    qs = parse_qs(parsed.query)
    if qs.get("v"):
        return str(qs["v"][0])
    m = re.search(r"/(?:shorts|embed|live)/([A-Za-z0-9_-]{6,})", parsed.path)
    if m:
        return m.group(1)
    return ""


def parse_youtube_history(raw_text: str, settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    解析油管（YouTube）观看记录：
    - 官方 Google Takeout `watch-history.json`
    - 官方 Google Takeout `watch-history.html`
    - 通用 JSON / JSONL 列表
    """
    text = raw_text.strip()
    if not text:
        return []

    records: list[dict[str, Any]] = []

    # 1. HTML (Google Takeout watch-history.html)
    if text.lstrip().startswith("<"):
        blocks = re.findall(
            r'<a\s+href="(https?://(?:www\.)?(?:youtube\.com|youtu\.be)[^"]+)"[^>]*>([^<]+)</a>',
            text,
            flags=re.I,
        )
        now_ts = int(datetime.now(tz=CN_TZ).timestamp())
        for idx, (url, title_html) in enumerate(blocks[:3000]):
            vid = _extract_yt_video_id(url)
            if not vid:
                continue
            title = unescape(title_html).strip()
            rec = {
                "platform": "youtube",
                "item_key": f"yt:{vid}",
                "bvid": vid,
                "business": "youtube",
                "title": title or "未命名油管视频",
                "author_name": "",
                "tag_name": "油管",
                "tname": "油管",
                "cover": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "url": f"https://www.youtube.com/watch?v={vid}",
                "duration": 480,
                "progress": -1,
                "view_at": now_ts - idx * 60,
                "view_date": date_from_ts(now_ts - idx * 60),
                "watch_count": 1,
                "device_type": "web",
                "source": "youtube_takeout_html",
            }
            records.append(enrich_classification(rec, settings))
        return records

    # 2. JSON / JSONL
    raw_items: list[Any] = []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            raw_items = parsed
        elif isinstance(parsed, dict):
            for k in ("history", "items", "records", "list", "data"):
                if isinstance(parsed.get(k), list):
                    raw_items = parsed[k]
                    break
    except ValueError:
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                raw_items.append(json.loads(line))
            except ValueError:
                continue

    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("titleUrl") or entry.get("url") or "").strip()
        vid = str(entry.get("video_id") or entry.get("videoId") or _extract_yt_video_id(url) or "").strip()
        raw_title = str(entry.get("title") or "").strip()
        for prefix in ("Watched ", "观看了 ", "看了 "):
            if raw_title.startswith(prefix):
                raw_title = raw_title[len(prefix) :].strip()
        if not raw_title or raw_title.startswith("Watched a video that has been removed"):
            continue
        ts = _parse_any_timestamp(entry.get("time") or entry.get("view_at") or entry.get("timestamp") or entry.get("watched_at"))
        if ts <= 0:
            continue
        if not vid:
            vid = hashlib.md5(f"{raw_title}|{url}".encode("utf-8")).hexdigest()[:12]
        author = str(entry.get("author_name") or entry.get("channel") or "").strip()
        if not author and isinstance(entry.get("subtitles"), list) and entry["subtitles"]:
            first_sub = entry["subtitles"][0]
            if isinstance(first_sub, dict):
                author = str(first_sub.get("name") or "").strip()
        cover = str(entry.get("cover") or entry.get("thumbnail") or "").strip()
        if not cover and len(vid) == 11:
            cover = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        duration = int(entry.get("duration") or 420)
        progress = int(entry.get("progress") if entry.get("progress") is not None else -1)
        zone = str(entry.get("tname") or entry.get("category") or "油管").strip()
        rec = {
            "platform": "youtube",
            "item_key": f"yt:{vid}",
            "bvid": vid,
            "business": "youtube",
            "title": raw_title,
            "author_name": author,
            "tag_name": zone,
            "tname": zone,
            "cover": cover,
            "url": url or f"https://www.youtube.com/watch?v={vid}",
            "duration": duration,
            "progress": progress,
            "view_at": ts,
            "view_date": date_from_ts(ts),
            "watch_count": max(1, int(entry.get("watch_count") or 1)),
            "device_type": str(entry.get("device_type") or "web"),
            "source": "youtube_import",
        }
        records.append(enrich_classification(rec, settings))

    return records


def parse_archive_zip_bytes(
    raw_bytes: bytes,
    platform: str,
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """支持直接拖入 Google Takeout .zip 或抖音导出压缩包，自动识别内部 JSON / HTML / CSV。"""
    plat = platform.strip().lower()
    collected: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        names = sorted(zf.namelist())
        # 优先 watch-history.json，再考虑 .html / 其它数据文件
        prioritized = sorted(
            [n for n in names if not n.endswith("/")],
            key=lambda n: (
                0 if n.lower().endswith("watch-history.json") else
                1 if n.lower().endswith(".json") or n.lower().endswith(".jsonl") else
                2 if n.lower().endswith("watch-history.html") or n.lower().endswith(".html") else
                3 if n.lower().endswith(".csv") else 9
            ),
        )
        for name in prioritized:
            lower = name.lower()
            if not lower.endswith((".json", ".jsonl", ".html", ".htm", ".csv")):
                continue
            if "search-history" in lower:
                continue
            try:
                text = zf.read(name).decode("utf-8-sig", errors="ignore")
            except Exception:
                continue
            if not text.strip():
                continue
            if plat == "youtube":
                parsed = parse_youtube_history(text, settings=settings)
            elif plat == "douyin":
                parsed = parse_douyin_history(text, settings=settings)
            else:
                from bili_echo.bilibili.history import parse_external_history_json
                parsed = parse_external_history_json(text, source=f"zip:{name}", settings=settings)
            if parsed:
                collected.extend(parsed)
                if lower.endswith("watch-history.json"):
                    break
    return collected


def parse_douyin_history(raw_text: str, settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    解析抖音观看 / 点赞 / 收藏导出记录（兼容常见浏览器扩展 JSON/JSONL 与 CSV）。
    """
    text = raw_text.strip()
    if not text:
        return []

    raw_items: list[dict[str, Any]] = []
    # 尝试 JSON / JSONL
    parsed_ok = False
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            raw_items = [x for x in parsed if isinstance(x, dict)]
            parsed_ok = True
        elif isinstance(parsed, dict):
            for k in ("aweme_list", "history", "items", "records", "list", "data", "videos"):
                val = parsed.get(k)
                if isinstance(val, list):
                    raw_items = [x for x in val if isinstance(x, dict)]
                    parsed_ok = True
                    break
                if isinstance(val, dict) and isinstance(val.get("aweme_list"), list):
                    raw_items = [x for x in val["aweme_list"] if isinstance(x, dict)]
                    parsed_ok = True
                    break
    except ValueError:
        pass

    if not parsed_ok:
        # 尝试 JSONL
        lines_items = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    lines_items.append(obj)
            except ValueError:
                continue
        if lines_items:
            raw_items = lines_items
            parsed_ok = True

    if not parsed_ok:
        # 尝试 CSV
        try:
            reader = csv.DictReader(io.StringIO(text))
            raw_items = [dict(r) for r in reader if any(r.values())]
        except Exception:
            raw_items = []

    records: list[dict[str, Any]] = []
    now_ts = int(datetime.now(tz=CN_TZ).timestamp())
    for idx, entry in enumerate(raw_items):
        aweme_id = str(
            entry.get("aweme_id")
            or entry.get("video_id")
            or entry.get("id")
            or entry.get("item_id")
            or ""
        ).strip()
        title = str(
            entry.get("desc")
            or entry.get("title")
            or entry.get("caption")
            or entry.get("标题")
            or entry.get("文案")
            or ""
        ).strip()
        if not title and not aweme_id:
            continue
        if not title:
            title = f"抖音视频 {aweme_id}"
        if not aweme_id:
            aweme_id = hashlib.md5(f"{title}|{idx}".encode("utf-8")).hexdigest()[:14]

        author_obj = entry.get("author") if isinstance(entry.get("author"), dict) else {}
        author_name = str(
            entry.get("author_name")
            or author_obj.get("nickname")
            or entry.get("nickname")
            or entry.get("作者")
            or entry.get("创作者")
            or ""
        ).strip()

        video_obj = entry.get("video") if isinstance(entry.get("video"), dict) else {}
        cover_obj = video_obj.get("cover") if isinstance(video_obj.get("cover"), dict) else {}
        cover_list = cover_obj.get("url_list") if isinstance(cover_obj.get("url_list"), list) else []
        cover = str(entry.get("cover") or entry.get("pic") or (cover_list[0] if cover_list else "") or "").strip()

        url = str(
            entry.get("share_url")
            or entry.get("url")
            or entry.get("链接")
            or f"https://www.douyin.com/video/{aweme_id}"
        ).strip()

        raw_dur = entry.get("duration") or video_obj.get("duration") or 45
        try:
            dur_num = int(float(raw_dur))
            duration = dur_num // 1000 if dur_num > 36000 else max(5, dur_num)
        except (TypeError, ValueError):
            duration = 45

        ts = _parse_any_timestamp(
            entry.get("view_at")
            or entry.get("watch_time")
            or entry.get("watched_at")
            or entry.get("timestamp")
            or entry.get("create_time")
            or entry.get("观看时间")
            or entry.get("时间")
        )
        if ts <= 0:
            ts = now_ts - idx * 30

        zone = str(entry.get("tname") or entry.get("tag_name") or entry.get("category") or "抖音短视频").strip()
        rec = {
            "platform": "douyin",
            "item_key": f"dy:{aweme_id}",
            "bvid": aweme_id,
            "business": "douyin",
            "title": title[:180],
            "author_name": author_name,
            "tag_name": zone,
            "tname": zone,
            "cover": cover,
            "url": url,
            "duration": duration,
            "progress": int(entry.get("progress") if entry.get("progress") is not None else -1),
            "view_at": ts,
            "view_date": date_from_ts(ts),
            "watch_count": max(1, int(entry.get("watch_count") or 1)),
            "device_type": str(entry.get("device_type") or "mobile"),
            "is_fav": bool(entry.get("is_fav") or entry.get("collected")),
            "is_like": bool(entry.get("is_like") or entry.get("digged")),
            "source": "douyin_import",
        }
        records.append(enrich_classification(rec, settings))

    return records


def parse_archive_zip_bytes(
    raw_bytes: bytes,
    platform: str,
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """支持直接拖入 Google Takeout .zip 或抖音导出压缩包，自动识别内部 JSON / HTML / CSV。"""
    plat = platform.strip().lower()
    collected: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        names = sorted(zf.namelist())
        # 优先 watch-history.json，再考虑 .html / 其它数据文件
        prioritized = sorted(
            [n for n in names if not n.endswith("/")],
            key=lambda n: (
                0 if n.lower().endswith("watch-history.json") else
                1 if n.lower().endswith(".json") or n.lower().endswith(".jsonl") else
                2 if n.lower().endswith("watch-history.html") or n.lower().endswith(".html") else
                3 if n.lower().endswith(".csv") else 9
            ),
        )
        for name in prioritized:
            lower = name.lower()
            if not lower.endswith((".json", ".jsonl", ".html", ".htm", ".csv")):
                continue
            if "search-history" in lower:
                continue
            try:
                text = zf.read(name).decode("utf-8-sig", errors="ignore")
            except Exception:
                continue
            if not text.strip():
                continue
            if plat == "youtube":
                parsed = parse_youtube_history(text, settings=settings)
            elif plat == "douyin":
                parsed = parse_douyin_history(text, settings=settings)
            else:
                from bili_echo.bilibili.history import parse_external_history_json
                parsed = parse_external_history_json(text, source=f"zip:{name}", settings=settings)
            if parsed:
                collected.extend(parsed)
                if lower.endswith("watch-history.json"):
                    break
    return collected

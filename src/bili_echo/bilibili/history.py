"""B站历史记录增量同步器（含设备来源/分P）+ 稍后再看/收藏夹拉取 + 兼容无限历史 JSON 导入。"""

from __future__ import annotations

import asyncio
import json
import random
from typing import Any, Callable

import httpx

from bili_echo.analytics.classifier import enrich_classification
from bili_echo.bilibili.auth import BiliAuthManager
from bili_echo.storage.db import date_from_ts


def map_device_type(dt: Any) -> str:
    """将 B站 history.dt 设备编号映射为标准终端类型。"""
    try:
        code = int(dt)
    except (TypeError, ValueError):
        text = str(dt or "").lower()
        if text in {"web", "mobile", "pad", "tv"}:
            return text
        return "unknown"
    if code in {1, 3, 5, 7}:
        return "mobile"
    if code == 2:
        return "web"
    if code in {4, 6}:
        return "pad"
    if code == 33:
        return "tv"
    return "unknown"


def _coerce_timestamp(value: Any) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, (int, float)):
        num = int(value)
        return num // 1000 if num > 10_000_000_000 else max(0, num)
    text = str(value).strip()
    if text.isdigit():
        num = int(text)
        return num // 1000 if num > 10_000_000_000 else max(0, num)
    return 0


def _build_video_url(business: str, bvid: str, oid: int, uri: str = "") -> str:
    if uri and uri.startswith("http"):
        return uri
    if bvid:
        return f"https://www.bilibili.com/video/{bvid}"
    if business == "live" and oid:
        return f"https://live.bilibili.com/{oid}"
    if business == "article" and oid:
        return f"https://www.bilibili.com/read/cv{oid}"
    if oid:
        return f"https://www.bilibili.com/video/av{oid}"
    return "https://www.bilibili.com/"


def normalize_bili_history_item(
    raw: dict[str, Any],
    *,
    source: str = "bilibili_api",
    settings: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """标准化 B站官方 API 或外部插件（含「哔哩哔哩无限历史记录」）记录。"""
    if not isinstance(raw, dict):
        return None

    hist_obj = raw.get("history") if isinstance(raw.get("history"), dict) else {}
    bvid = str(raw.get("bvid") or hist_obj.get("bvid") or raw.get("bv_id") or "").strip()
    business = str(raw.get("business") or hist_obj.get("business") or "archive").strip() or "archive"
    oid = int(raw.get("oid") or hist_obj.get("oid") or raw.get("aid") or raw.get("avid") or 0)
    aid = int(raw.get("aid") or (oid if business == "archive" else 0))
    cid = int(raw.get("cid") or hist_obj.get("cid") or 0)

    item_key = bvid or (f"{business}:{oid}" if oid else "")
    if not item_key:
        fallback_id = str(raw.get("item_key") or raw.get("id") or raw.get("kid") or "").strip()
        if not fallback_id:
            return None
        item_key = f"{business}:{fallback_id}"

    view_at = _coerce_timestamp(
        raw.get("view_at") or raw.get("viewAt") or raw.get("timestamp") or raw.get("time") or raw.get("watched_at")
    )
    if view_at <= 0:
        return None

    title = str(raw.get("title") or raw.get("name") or "未命名内容").strip()
    author_name = str(
        raw.get("author_name")
        or raw.get("authorName")
        or raw.get("owner_name")
        or ((raw.get("owner") or {}).get("name", "") if isinstance(raw.get("owner"), dict) else "")
        or raw.get("up")
        or ""
    ).strip()
    author_mid = int(
        raw.get("author_mid")
        or raw.get("authorMid")
        or ((raw.get("owner") or {}).get("mid") if isinstance(raw.get("owner"), dict) else 0)
        or 0
    )
    tag_name = str(raw.get("tag_name") or raw.get("tagName") or raw.get("badge") or "").strip()
    tname = str(raw.get("tname") or raw.get("category") or tag_name).strip()
    cover = str(raw.get("cover") or raw.get("pic") or raw.get("thumb") or "").strip()
    if cover.startswith("//"):
        cover = "https:" + cover
    elif cover.startswith("http://"):
        cover = "https://" + cover[7:]
    uri = str(raw.get("uri") or raw.get("url") or "").strip()

    duration = int(raw.get("duration") or raw.get("len") or 0)
    raw_progress = raw.get("progress")
    if raw_progress is None:
        raw_progress = raw.get("view_progress")
    if raw_progress is None:
        raw_progress = raw.get("watch_progress")
    progress = int(raw_progress) if raw_progress is not None else 0

    device_type = map_device_type(raw.get("device_type") or hist_obj.get("dt") or raw.get("dt"))
    page_num = max(1, int(raw.get("page_num") or hist_obj.get("page") or raw.get("page") or 1))
    total_pages = max(page_num, int(raw.get("total_pages") or raw.get("videos") or 1))
    part_title = str(raw.get("part_title") or hist_obj.get("part") or "").strip()
    watch_count = max(1, int(raw.get("watch_count") or 1))

    record: dict[str, Any] = {
        "platform": str(raw.get("platform") or "bilibili"),
        "item_key": item_key,
        "bvid": bvid,
        "aid": aid,
        "cid": cid,
        "oid": oid,
        "business": business,
        "title": title,
        "author_name": author_name,
        "author_mid": author_mid,
        "author_face": str(raw.get("author_face") or ((raw.get("owner") or {}).get("face", "") if isinstance(raw.get("owner"), dict) else "") or ""),
        "tag_name": tag_name,
        "tname": tname,
        "cover": cover,
        "url": _build_video_url(business, bvid, oid, uri),
        "duration": duration,
        "progress": progress,
        "view_at": view_at,
        "view_date": date_from_ts(view_at),
        "watch_count": watch_count,
        "device_type": device_type,
        "page_num": page_num,
        "total_pages": total_pages,
        "part_title": part_title,
        "is_fav": bool(raw.get("is_fav") or raw.get("isFav") or raw.get("favorite")),
        "is_coin": bool(raw.get("is_coin") or raw.get("isCoin")),
        "is_like": bool(raw.get("is_like") or raw.get("isLike")),
        "source": source,
        "raw": {
            "kid": raw.get("kid"),
            "badge": raw.get("badge"),
            "show_title": raw.get("show_title"),
            "is_finish": raw.get("is_finish"),
            "dt": hist_obj.get("dt"),
        },
    }
    return enrich_classification(record, settings)


def parse_external_history_json(
    raw_text: str,
    *,
    source: str = "external_json",
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    text = raw_text.strip()
    if not text:
        return []

    raw_items: list[Any] = []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            raw_items = parsed
        elif isinstance(parsed, dict):
            for key in ("history", "list", "records", "items", "data"):
                val = parsed.get(key)
                if isinstance(val, list):
                    raw_items = val
                    break
                if isinstance(val, dict) and isinstance(val.get("list"), list):
                    raw_items = val["list"]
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

    normalized: list[dict[str, Any]] = []
    for entry in raw_items:
        if isinstance(entry, dict):
            item = normalize_bili_history_item(entry, source=source, settings=settings)
            if item is not None:
                normalized.append(item)
    return normalized


class BiliHistorySyncer:
    """带礼貌节流、退避重试的 B站历史、稍后再看与收藏夹抓取器。"""

    def __init__(self, auth: BiliAuthManager) -> None:
        self.auth = auth

    async def fetch_incremental(
        self,
        *,
        latest_view_at: int = 0,
        full_backfill: bool = False,
        settings: dict[str, Any] | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        cfg = settings or {}
        max_pages = 200 if full_backfill else int(cfg.get("max_pages_per_incremental_sync", 40))
        delay_min = float(cfg.get("request_delay_min_sec", 0.45))
        delay_max = float(cfg.get("request_delay_max_sec", 0.95))
        stop_watermark = 0 if full_backfill else max(0, latest_view_at - 300)

        def _emit(stage: str, message: str, pages: int = 0, items_cnt: int = 0) -> None:
            if on_progress is not None:
                try:
                    on_progress({"stage": stage, "message": message, "pages_fetched": pages, "items_fetched": items_cnt})
                except Exception:
                    pass

        _emit("auth", "正在检查 B站登录状态...", 0, 0)
        refresh_result = await self.auth.check_and_refresh_cookie()
        if not refresh_result.get("logged_in"):
            raise RuntimeError(str(refresh_result.get("message") or "未登录或登录态已失效"))

        session = self.auth.load_session()
        collected: list[dict[str, Any]] = []
        cursor_max = 0
        cursor_view_at = 0
        cursor_business = ""
        pages_fetched = 0

        async with self.auth.build_client(session=session) as client:
            for page_idx in range(max_pages):
                params: dict[str, Any] = {"ps": 30, "type": "all"}
                if cursor_view_at > 0:
                    params["max"] = cursor_max
                    params["view_at"] = cursor_view_at
                    params["business"] = cursor_business

                payload = await self._request_with_backoff(
                    client,
                    "https://api.bilibili.com/x/web-interface/history/cursor",
                    params=params,
                )
                code = int(payload.get("code", -1))
                if code == -101:
                    raise RuntimeError("B站登录态已过期，请前往设置重新扫码")
                if code != 0:
                    raise RuntimeError(f"拉取历史记录失败（code={code}）：{payload.get('message') or '未知错误'}")

                data = payload.get("data") or {}
                raw_list = data.get("list") or []
                pages_fetched += 1
                if not raw_list:
                    _emit("history", f"历史记录分页完成（共 {pages_fetched} 页，{len(collected)} 条）", pages_fetched, len(collected))
                    break

                reached_watermark = False
                for raw in raw_list:
                    norm = normalize_bili_history_item(raw, source="bilibili_api", settings=cfg)
                    if norm is None:
                        continue
                    collected.append(norm)
                    if stop_watermark > 0 and norm["view_at"] < stop_watermark:
                        reached_watermark = True

                _emit("history", f"正在拉取 B站历史第 {pages_fetched} 页（已获取 {len(collected)} 条）...", pages_fetched, len(collected))
                cursor = data.get("cursor") or {}
                cursor_max = int(cursor.get("max") or 0)
                cursor_view_at = int(cursor.get("view_at") or 0)
                cursor_business = str(cursor.get("business") or "")

                if reached_watermark or cursor_view_at <= 0:
                    break

                if page_idx + 1 < max_pages:
                    await asyncio.sleep(random.uniform(delay_min, max(delay_min, delay_max)))

            _emit("extras", f"正在同步稍后再看与收藏夹（已获取 {len(collected)} 条历史）...", pages_fetched, len(collected))
            toview_items = await self._fetch_toview_safe(client)
            mid = int(((session or {}).get("profile") or {}).get("mid") or 0)
            fav_folders = await self._fetch_fav_folders_safe(client, mid)
            fav_items = await self._fetch_fav_items_safe(client, fav_folders)
            popular_items = await self._fetch_popular_safe(client)
            _emit("saving", "正在写入本地数据库与按月档案...", pages_fetched, len(collected))

        return {
            "items": collected,
            "pages_fetched": pages_fetched,
            "refresh_result": refresh_result,
            "toview": toview_items,
            "fav_folders": fav_folders,
            "fav_items": fav_items,
            "popular_items": popular_items,
        }

    async def _fetch_toview_safe(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        try:
            resp = await client.get("https://api.bilibili.com/x/v2/history/toview")
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if int(payload.get("code", -1)) != 0:
                return []
            raw_list = (payload.get("data") or {}).get("list") or []
            out: list[dict[str, Any]] = []
            for raw in raw_list[:60]:
                bvid = str(raw.get("bvid") or "").strip()
                if not bvid:
                    continue
                cover = str(raw.get("pic") or "").strip()
                if cover.startswith("http://"):
                    cover = "https://" + cover[7:]
                out.append(
                    {
                        "bvid": bvid,
                        "aid": int(raw.get("aid") or 0),
                        "title": str(raw.get("title") or "未命名视频"),
                        "author_name": str((raw.get("owner") or {}).get("name") or ""),
                        "tname": str(raw.get("tname") or ""),
                        "cover": cover,
                        "url": f"https://www.bilibili.com/video/{bvid}",
                        "duration": int(raw.get("duration") or 0),
                        "progress": int(raw.get("progress") or 0),
                        "add_at": int(raw.get("add_at") or 0),
                    }
                )
            return out
        except Exception:
            return []

    async def _fetch_fav_items_safe(
        self,
        client: httpx.AsyncClient,
        folders: list[dict[str, Any]],
        max_folders: int = 12,
        pages_per_folder: int = 2,
    ) -> list[dict[str, Any]]:
        """拉取个人收藏夹内的具体视频明细，便于按收藏夹分类筛选与点击预览。"""
        out: list[dict[str, Any]] = []
        for f in folders[:max_folders]:
            fid = int(f.get("id") or 0)
            if fid <= 0 or int(f.get("media_count") or 0) <= 0:
                continue
            for pn in range(1, pages_per_folder + 1):
                try:
                    resp = await client.get(
                        "https://api.bilibili.com/x/v3/fav/resource/list",
                        params={"media_id": fid, "pn": pn, "ps": 20, "platform": "web"},
                    )
                    if resp.status_code != 200:
                        break
                    payload = resp.json()
                    if int(payload.get("code", -1)) != 0:
                        break
                    data = payload.get("data") or {}
                    medias = data.get("medias") or []
                    for m in medias:
                        bvid = str(m.get("bvid") or "").strip()
                        if not bvid:
                            continue
                        cover = str(m.get("cover") or "").strip()
                        if cover.startswith("http://"):
                            cover = "https://" + cover[7:]
                        upper = m.get("upper") or {}
                        out.append(
                            {
                                "folder_id": fid,
                                "bvid": bvid,
                                "title": str(m.get("title") or "未命名视频"),
                                "author_name": str(upper.get("name") or ""),
                                "author_mid": int(upper.get("mid") or 0),
                                "tname": str(f.get("title") or ""),
                                "cover": cover,
                                "url": f"https://www.bilibili.com/video/{bvid}",
                                "duration": int(m.get("duration") or 0),
                                "intro": str(m.get("intro") or "")[:240],
                                "fav_time": int(m.get("fav_time") or 0),
                            }
                        )
                    if not data.get("has_more"):
                        break
                    await asyncio.sleep(random.uniform(0.2, 0.4))
                except Exception:
                    break
        return out

    async def _fetch_popular_safe(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        """拉取 B站当前热门榜前 50 条，用于交叉比对用户看过的热门爆款。"""
        try:
            resp = await client.get("https://api.bilibili.com/x/web-interface/popular", params={"ps": 50, "pn": 1})
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if int(payload.get("code", -1)) != 0:
                return []
            raw_list = (payload.get("data") or {}).get("list") or []
            out: list[dict[str, Any]] = []
            for idx, item in enumerate(raw_list, 1):
                bvid = str(item.get("bvid") or "").strip()
                if not bvid:
                    continue
                cover = str(item.get("pic") or "").strip()
                if cover.startswith("http://"):
                    cover = "https://" + cover[7:]
                out.append(
                    {
                        "bvid": bvid,
                        "title": str(item.get("title") or ""),
                        "author_name": str((item.get("owner") or {}).get("name") or ""),
                        "tname": str(item.get("tname") or ""),
                        "cover": cover,
                        "url": f"https://www.bilibili.com/video/{bvid}",
                        "rank_pos": idx,
                        "rcmd_reason": str((item.get("rcmd_reason") or {}).get("content") or ""),
                    }
                )
            return out
        except Exception:
            return []

    async def fetch_creator_faces(self, creators: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """批量按需拉取灵魂 UP 主真实头像（使用轻量化公开名片接口）。"""
        session = self.auth.load_session()
        results: list[dict[str, Any]] = []
        async with self.auth.build_client(session=session or {}, timeout=10.0) as client:
            for c in creators[:12]:
                mid = int(c.get("author_mid") or 0)
                if mid <= 0:
                    continue
                try:
                    resp = await client.get("https://api.bilibili.com/x/web-interface/card", params={"mid": mid})
                    if resp.status_code == 200:
                        payload = resp.json()
                        if int(payload.get("code", -1)) == 0:
                            card = (payload.get("data") or {}).get("card") or {}
                            face = str(card.get("face") or "").strip()
                            if face.startswith("http://"):
                                face = "https://" + face[7:]
                            if face:
                                results.append(
                                    {
                                        "platform": "bilibili",
                                        "author_key": str(mid),
                                        "author_mid": mid,
                                        "author_name": str(c.get("author_name") or card.get("name") or ""),
                                        "face_url": face,
                                    }
                                )
                    await asyncio.sleep(0.18)
                except Exception:
                    continue
        return results

    async def _fetch_fav_folders_safe(self, client: httpx.AsyncClient, mid: int) -> list[dict[str, Any]]:
        if mid <= 0:
            return []
        try:
            resp = await client.get(
                "https://api.bilibili.com/x/v3/fav/folder/created/list-all",
                params={"up_mid": mid},
            )
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if int(payload.get("code", -1)) != 0:
                return []
            raw_list = (payload.get("data") or {}).get("list") or []
            return [
                {
                    "id": int(f.get("id") or 0),
                    "title": str(f.get("title") or "默认收藏夹"),
                    "media_count": int(f.get("media_count") or 0),
                }
                for f in raw_list
                if f.get("id")
            ]
        except Exception:
            return []

    async def _fetch_fav_items_safe(
        self,
        client: httpx.AsyncClient,
        folders: list[dict[str, Any]],
        max_folders: int = 12,
        pages_per_folder: int = 2,
    ) -> list[dict[str, Any]]:
        """拉取个人收藏夹内的具体视频明细，便于按收藏夹分类筛选与点击预览。"""
        out: list[dict[str, Any]] = []
        for f in folders[:max_folders]:
            fid = int(f.get("id") or 0)
            if fid <= 0 or int(f.get("media_count") or 0) <= 0:
                continue
            for pn in range(1, pages_per_folder + 1):
                try:
                    resp = await client.get(
                        "https://api.bilibili.com/x/v3/fav/resource/list",
                        params={"media_id": fid, "pn": pn, "ps": 20, "platform": "web"},
                    )
                    if resp.status_code != 200:
                        break
                    payload = resp.json()
                    if int(payload.get("code", -1)) != 0:
                        break
                    data = payload.get("data") or {}
                    medias = data.get("medias") or []
                    for m in medias:
                        bvid = str(m.get("bvid") or "").strip()
                        if not bvid:
                            continue
                        cover = str(m.get("cover") or "").strip()
                        if cover.startswith("http://"):
                            cover = "https://" + cover[7:]
                        upper = m.get("upper") or {}
                        out.append(
                            {
                                "folder_id": fid,
                                "bvid": bvid,
                                "title": str(m.get("title") or "未命名视频"),
                                "author_name": str(upper.get("name") or ""),
                                "author_mid": int(upper.get("mid") or 0),
                                "tname": str(f.get("title") or ""),
                                "cover": cover,
                                "url": f"https://www.bilibili.com/video/{bvid}",
                                "duration": int(m.get("duration") or 0),
                                "intro": str(m.get("intro") or "")[:240],
                                "fav_time": int(m.get("fav_time") or 0),
                            }
                        )
                    if not data.get("has_more"):
                        break
                    await asyncio.sleep(random.uniform(0.2, 0.4))
                except Exception:
                    break
        return out

    async def _fetch_popular_safe(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        """拉取 B站当前热门榜前 50 条，用于交叉比对用户看过的热门爆款。"""
        try:
            resp = await client.get("https://api.bilibili.com/x/web-interface/popular", params={"ps": 50, "pn": 1})
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if int(payload.get("code", -1)) != 0:
                return []
            raw_list = (payload.get("data") or {}).get("list") or []
            out: list[dict[str, Any]] = []
            for idx, item in enumerate(raw_list, 1):
                bvid = str(item.get("bvid") or "").strip()
                if not bvid:
                    continue
                cover = str(item.get("pic") or "").strip()
                if cover.startswith("http://"):
                    cover = "https://" + cover[7:]
                out.append(
                    {
                        "bvid": bvid,
                        "title": str(item.get("title") or ""),
                        "author_name": str((item.get("owner") or {}).get("name") or ""),
                        "tname": str(item.get("tname") or ""),
                        "cover": cover,
                        "url": f"https://www.bilibili.com/video/{bvid}",
                        "rank_pos": idx,
                        "rcmd_reason": str((item.get("rcmd_reason") or {}).get("content") or ""),
                    }
                )
            return out
        except Exception:
            return []

    async def fetch_creator_faces(self, creators: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """批量按需拉取灵魂 UP 主真实头像（使用轻量化公开名片接口）。"""
        session = self.auth.load_session()
        results: list[dict[str, Any]] = []
        async with self.auth.build_client(session=session or {}, timeout=10.0) as client:
            for c in creators[:12]:
                mid = int(c.get("author_mid") or 0)
                if mid <= 0:
                    continue
                try:
                    resp = await client.get("https://api.bilibili.com/x/web-interface/card", params={"mid": mid})
                    if resp.status_code == 200:
                        payload = resp.json()
                        if int(payload.get("code", -1)) == 0:
                            card = (payload.get("data") or {}).get("card") or {}
                            face = str(card.get("face") or "").strip()
                            if face.startswith("http://"):
                                face = "https://" + face[7:]
                            if face:
                                results.append(
                                    {
                                        "platform": "bilibili",
                                        "author_key": str(mid),
                                        "author_mid": mid,
                                        "author_name": str(c.get("author_name") or card.get("name") or ""),
                                        "face_url": face,
                                    }
                                )
                    await asyncio.sleep(0.18)
                except Exception:
                    continue
        return results

    async def _request_with_backoff(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        params: dict[str, Any],
        max_retries: int = 3,
    ) -> dict[str, Any]:
        for attempt in range(max_retries):
            resp = await client.get(url, params=params)
            if resp.status_code in {412, 429, 502, 503}:
                wait_sec = (2 ** attempt) * 1.5 + random.uniform(0.3, 0.9)
                await asyncio.sleep(wait_sec)
                continue
            resp.raise_for_status()
            data = resp.json()
            if int(data.get("code", 0)) in {-412, -352, -509} and attempt + 1 < max_retries:
                wait_sec = (2 ** attempt) * 2.0 + random.uniform(0.5, 1.2)
                await asyncio.sleep(wait_sec)
                continue
            return data
        raise RuntimeError("B站接口暂时触发限流，已自动退避停止，请稍后再试")

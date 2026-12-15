"""四级视频内容提取降级管线（L1 字幕 -> L2 B站官方AI总结 -> L3 简介分P -> L4 元信息保底）。"""

from __future__ import annotations

import asyncio
import random
from typing import Any

import httpx

from bili_echo.bilibili.auth import BiliAuthManager
from bili_echo.bilibili.wbi import WbiSigner


class BiliContentExtractor:
    """按需为高价值学习视频提取真实内容，内置限速与优雅降级，永不阻塞主流程。"""

    def __init__(self, auth: BiliAuthManager, wbi: WbiSigner | None = None) -> None:
        self.auth = auth
        self.wbi = wbi or WbiSigner()

    async def extract_for_item(self, item: dict[str, Any], *, max_subtitle_chars: int = 4500) -> dict[str, Any]:
        item_key = str(item["item_key"])
        bvid = str(item.get("bvid") or "")
        cid = int(item.get("cid") or 0)
        author_mid = int(item.get("author_mid") or 0)
        business = str(item.get("business") or "archive")

        result: dict[str, Any] = {
            "item_key": item_key,
            "bvid": bvid,
            "source_level": "L4_META_ONLY",
            "description": "",
            "pages": [],
            "tags": [t for t in [item.get("tname"), item.get("tag_name")] if t],
            "bili_summary": "",
            "bili_outline": [],
            "subtitle_excerpt": "",
            "interaction": {"is_fav": False, "is_coin": False, "is_like": False},
        }

        if not bvid or business != "archive":
            return result

        session = self.auth.load_session()
        if not session:
            return result

        async with self.auth.build_client(session=session) as client:
            # 1. 拉取基础视频详情（简介、分P、准确 cid、UP 主 mid）
            try:
                view_resp = await client.get(
                    "https://api.bilibili.com/x/web-interface/view",
                    params={"bvid": bvid},
                )
                if view_resp.status_code == 200:
                    vjson = view_resp.json()
                    if int(vjson.get("code", -1)) == 0:
                        vdata = vjson.get("data") or {}
                        result["description"] = str(vdata.get("desc") or "").strip()
                        cid = int(vdata.get("cid") or cid)
                        owner = vdata.get("owner") or {}
                        author_mid = int(owner.get("mid") or author_mid)
                        pages = vdata.get("pages") or []
                        result["pages"] = [
                            {"page": int(p.get("page") or idx + 1), "part": str(p.get("part") or "")}
                            for idx, p in enumerate(pages[:30])
                        ]
                        if result["description"] or len(result["pages"]) > 1:
                            result["source_level"] = "L3_DESC_PAGES"
            except (httpx.HTTPError, ValueError):
                pass

            await asyncio.sleep(random.uniform(0.25, 0.55))

            # 2. 尝试读取本人互动信号（点赞/投币/收藏），辅助高价值干货加权
            result["interaction"] = await self._fetch_user_interactions(client, bvid)

            if cid > 0:
                # 3. 尝试 L1：CC / AI 字幕
                subtitle_text = await self._fetch_subtitle(client, bvid, cid, max_subtitle_chars)
                if subtitle_text:
                    result["subtitle_excerpt"] = subtitle_text
                    result["source_level"] = "L1_SUBTITLE"

                # 4. 尝试 L2：B站官方 AI 视频总结（即使已有字幕也补充大纲，没字幕时做王牌兜底）
                await asyncio.sleep(random.uniform(0.25, 0.55))
                bili_summary, outline = await self._fetch_bili_ai_conclusion(client, bvid, cid, author_mid)
                if bili_summary or outline:
                    result["bili_summary"] = bili_summary
                    result["bili_outline"] = outline
                    if result["source_level"] != "L1_SUBTITLE":
                        result["source_level"] = "L2_BILI_AI_SUMMARY"

        return result

    async def _fetch_user_interactions(self, client: httpx.AsyncClient, bvid: str) -> dict[str, bool]:
        flags = {"is_fav": False, "is_coin": False, "is_like": False}
        try:
            like_r = await client.get("https://api.bilibili.com/x/web-interface/archive/has/like", params={"bvid": bvid})
            if like_r.status_code == 200 and like_r.json().get("data") == 1:
                flags["is_like"] = True
        except (httpx.HTTPError, ValueError):
            pass
        try:
            coin_r = await client.get("https://api.bilibili.com/x/web-interface/archive/coins", params={"bvid": bvid})
            if coin_r.status_code == 200 and int((coin_r.json().get("data") or {}).get("multiply") or 0) > 0:
                flags["is_coin"] = True
        except (httpx.HTTPError, ValueError):
            pass
        try:
            fav_r = await client.get("https://api.bilibili.com/x/v2/fav/video/favoured", params={"aid": bvid})
            if fav_r.status_code == 200 and bool((fav_r.json().get("data") or {}).get("favoured")):
                flags["is_fav"] = True
        except (httpx.HTTPError, ValueError):
            pass
        return flags

    async def _fetch_subtitle(
        self,
        client: httpx.AsyncClient,
        bvid: str,
        cid: int,
        max_chars: int,
    ) -> str:
        try:
            signed = await self.wbi.sign(client, {"bvid": bvid, "cid": cid})
            resp = await client.get("https://api.bilibili.com/x/player/wbi/v2", params=signed)
            if resp.status_code != 200:
                return ""
            payload = resp.json()
            if int(payload.get("code", -1)) != 0:
                return ""
            subtitles = (((payload.get("data") or {}).get("subtitle") or {}).get("subtitles") or [])
            if not subtitles:
                return ""

            # 优先人工中文字幕，其次 AI 中文字幕，其次第一条可用字幕
            chosen = None
            for pref in ("zh-CN", "zh-Hans", "ai-zh", "zh"):
                for s in subtitles:
                    if str(s.get("lan") or "").lower().startswith(pref.lower()) and s.get("subtitle_url"):
                        chosen = s
                        break
                if chosen:
                    break
            if chosen is None:
                chosen = next((s for s in subtitles if s.get("subtitle_url")), None)
            if not chosen:
                return ""

            sub_url = str(chosen["subtitle_url"])
            if sub_url.startswith("//"):
                sub_url = "https:" + sub_url
            sub_resp = await client.get(sub_url)
            if sub_resp.status_code != 200:
                return ""
            body = (sub_resp.json().get("body") or [])
            lines = [str(seg.get("content") or "").strip() for seg in body if seg.get("content")]
            joined = " ".join(lines)
            return joined[:max_chars]
        except Exception:
            return ""

    async def _fetch_bili_ai_conclusion(
        self,
        client: httpx.AsyncClient,
        bvid: str,
        cid: int,
        up_mid: int,
    ) -> tuple[str, list[dict[str, Any]]]:
        try:
            params: dict[str, Any] = {"bvid": bvid, "cid": cid}
            if up_mid > 0:
                params["up_mid"] = up_mid
            signed = await self.wbi.sign(client, params)
            resp = await client.get(
                "https://api.bilibili.com/x/web-interface/view/conclusion/get",
                params=signed,
            )
            if resp.status_code != 200:
                return "", []
            payload = resp.json()
            if int(payload.get("code", -1)) != 0:
                return "", []
            data = payload.get("data") or {}
            if int(data.get("code", -1)) != 0:
                return "", []
            model_res = data.get("model_result") or {}
            summary = str(model_res.get("summary") or "").strip()
            raw_outline = model_res.get("outline") or []
            outline: list[dict[str, Any]] = []
            for sec in raw_outline[:12]:
                title = str(sec.get("title") or "").strip()
                parts = []
                for p in (sec.get("part_outline") or [])[:6]:
                    if isinstance(p, dict) and p.get("content"):
                        parts.append(str(p["content"]).strip())
                    elif isinstance(p, str) and p.strip():
                        parts.append(p.strip())
                if title or parts:
                    outline.append({"title": title, "timestamp": int(sec.get("timestamp") or 0), "points": parts})
            return summary, outline
        except Exception:
            return "", []

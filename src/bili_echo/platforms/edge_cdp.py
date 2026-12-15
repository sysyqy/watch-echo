"""基于本机 Edge / Chrome CDP 协议的无入侵登录采集器（抖音 & 油管官网真实历史直采）。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from bili_echo.analytics.classifier import enrich_classification
from bili_echo.paths import AppPaths
from bili_echo.storage.db import date_from_ts

CN_TZ = timezone(timedelta(hours=8))

PLATFORM_TARGET_URL = {
    "douyin": "https://www.douyin.com/user/self?showTab=record",
    "youtube": "https://www.youtube.com/feed/history",
}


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


def parse_douyin_api_payload(
    payload: dict[str, Any],
    *,
    settings: dict[str, Any] | None = None,
    base_ts: int | None = None,
) -> list[dict[str, Any]]:
    """解析抖音网页端 `/aweme/v1/web/history/read` 返回体中的真实视频记录。"""
    if not isinstance(payload, dict):
        return []
    raw_list = payload.get("aweme_list") or payload.get("history_list") or payload.get("data") or []
    if not isinstance(raw_list, list):
        return []

    now_ts = base_ts or int(datetime.now(tz=CN_TZ).timestamp())
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_list):
        if not isinstance(raw, dict):
            continue
        aweme = raw.get("aweme_info") if isinstance(raw.get("aweme_info"), dict) else raw
        aweme_id = str(aweme.get("aweme_id") or aweme.get("item_id") or raw.get("aweme_id") or "").strip()
        if not aweme_id:
            continue
        title = str(aweme.get("desc") or aweme.get("item_title") or "").strip()
        if not title:
            title = f"抖音视频 {aweme_id}"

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

        raw_dur = video_obj.get("duration") or aweme.get("duration") or 35000
        try:
            d = int(float(raw_dur))
            duration = d // 1000 if d > 2000 else max(5, d)
        except (TypeError, ValueError):
            duration = 35

        ts = (
            _parse_ts_sec(raw.get("watch_time"))
            or _parse_ts_sec(raw.get("view_time"))
            or _parse_ts_sec(aweme.get("watch_time"))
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
            "progress": -1,
            "view_at": ts,
            "view_date": date_from_ts(ts),
            "watch_count": 1,
            "device_type": "mobile",
            "is_like": bool((aweme.get("user_digged") or 0) == 1),
            "is_fav": bool((aweme.get("collect_stat") or 0) == 1),
            "source": "douyin_cdp",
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


def parse_youtube_innertube_payload(
    payload: Any,
    *,
    settings: dict[str, Any] | None = None,
    base_ts: int | None = None,
) -> list[dict[str, Any]]:
    """递归提取 YouTube InnerTube (`FEhistory` / `ytInitialData`) 中的真实历史视频节点。"""
    if not isinstance(payload, (dict, list)):
        return []

    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    now_ts = base_ts or int(datetime.now(tz=CN_TZ).timestamp())

    def _walk(node: Any) -> None:
        if isinstance(node, list):
            for child in node:
                _walk(child)
            return
        if not isinstance(node, dict):
            return

        # 经典 videoRenderer
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            vid = str(vr["videoId"]).strip()
            if vid and vid not in seen_ids:
                seen_ids.add(vid)
                title = _read_runs_text(vr.get("title")) or f"油管视频 {vid}"
                author = _read_runs_text(vr.get("ownerText")) or _read_runs_text(vr.get("longBylineText")) or _read_runs_text(vr.get("shortBylineText"))
                dur_sec = parse_youtube_duration_text(_read_runs_text(vr.get("lengthText"))) or 420
                pct = 0
                for ov in vr.get("thumbnailOverlays") or []:
                    if isinstance(ov, dict) and isinstance(ov.get("thumbnailOverlayResumePlaybackRenderer"), dict):
                        pct = int(ov["thumbnailOverlayResumePlaybackRenderer"].get("percentDurationWatched") or 0)
                        break
                thumbs = ((vr.get("thumbnail") or {}).get("thumbnails") or [])
                cover = str(thumbs[-1].get("url") or "") if thumbs and isinstance(thumbs[-1], dict) else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                progress = -1 if (pct >= 90 or pct == 0) else int(dur_sec * pct / 100)
                idx = len(found)
                ts = max(1, now_ts - idx * 90)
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
                    "source": "youtube_cdp",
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
                    idx = len(found)
                    ts = max(1, now_ts - idx * 90)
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
                        "progress": -1,
                        "view_at": ts,
                        "view_date": date_from_ts(ts),
                        "watch_count": 1,
                        "device_type": "web",
                        "source": "youtube_cdp",
                    }
                    found.append(enrich_classification(rec, settings))

        for val in node.values():
            if isinstance(val, (dict, list)):
                _walk(val)

    _walk(payload)
    return found


class PlatformCaptureManager:
    """管理本机隔离 Edge 窗口的 CDP 登录与被动历史抓包生命周期。"""

    def __init__(
        self,
        paths: AppPaths,
        on_ingest: Callable[[list[dict[str, Any]], str], dict[str, Any]],
        get_settings: Callable[[], dict[str, Any]],
    ) -> None:
        self.paths = paths
        self.on_ingest = on_ingest
        self.get_settings = get_settings
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._procs: dict[str, subprocess.Popen[Any]] = {}
        self._stops: dict[str, threading.Event] = {}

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
            "captured_count": int(st.get("captured_count", 0)),
            "new_count": int(st.get("new_count", 0)),
            "message": st.get("message", "未启动" if exe else "未检测到 Edge 或 Chrome 浏览器"),
        }

    def start_session(self, platform: str) -> dict[str, Any]:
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

        cmd = [
            exe,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1120,760",
            f"--app={PLATFORM_TARGET_URL[plat]}",
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        with self._lock:
            self._procs[plat] = proc
            self._stops[plat] = stop_ev
            self._sessions[plat] = {
                "state": "waiting_login",
                "captured_count": 0,
                "new_count": 0,
                "message": f"已弹出独立窗口，请在窗口内登录并停留在观看历史页...",
            }

        t = threading.Thread(target=self._run_worker, args=(plat, port, proc, stop_ev), daemon=True)
        t.start()
        return self.get_status(plat)

    def stop_session(self, platform: str) -> dict[str, Any]:
        plat = platform.strip().lower()
        with self._lock:
            ev = self._stops.pop(plat, None)
            proc = self._procs.pop(plat, None)
            st = self._sessions.get(plat)
        if ev:
            ev.set()
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if st and st.get("state") in {"waiting_login", "capturing"}:
            with self._lock:
                self._sessions[plat]["state"] = "done"
                self._sessions[plat]["message"] = f"已结束采集（累计捕获 {st.get('captured_count', 0)} 条，新增 {st.get('new_count', 0)} 条）"
        return self.get_status(plat)

    def _run_worker(self, plat: str, port: int, proc: subprocess.Popen[Any], stop_ev: threading.Event) -> None:
        try:
            asyncio.run(self._cdp_loop(plat, port, proc, stop_ev))
        except Exception as exc:
            with self._lock:
                cur = self._sessions.get(plat, {})
                if cur.get("state") != "done":
                    self._sessions[plat] = {
                        "state": "error",
                        "captured_count": int(cur.get("captured_count", 0)),
                        "new_count": int(cur.get("new_count", 0)),
                        "message": f"采集会话已结束：{exc}",
                    }

    async def _cdp_loop(
        self,
        plat: str,
        port: int,
        proc: subprocess.Popen[Any],
        stop_ev: threading.Event,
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

        async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
            await ws.send(json.dumps({"id": 1, "method": "Network.enable"}))
            await ws.send(json.dumps({"id": 2, "method": "Runtime.enable"}))

            last_scroll_at = 0.0
            last_dom_at = 0.0
            deadline = time.monotonic() + 300.0

            while not stop_ev.is_set() and proc.poll() is None and time.monotonic() < deadline:
                now = time.monotonic()
                # 周期性读取页面初始 ytInitialData（仅 YouTube 需要）或轻柔下滑加载历史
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

                if now - last_scroll_at >= 4.0:
                    last_scroll_at = now
                    eval_id_seq += 1
                    await ws.send(
                        json.dumps(
                            {
                                "id": eval_id_seq,
                                "method": "Runtime.evaluate",
                                "params": {
                                    "expression": "window.scrollBy(0, 900); true;",
                                    "returnByValue": True,
                                },
                            }
                        )
                    )

                try:
                    raw_msg = await asyncio.wait_for(ws.recv(), timeout=0.6)
                except asyncio.TimeoutError:
                    continue

                msg = json.loads(raw_msg)
                mid = msg.get("id")
                method = msg.get("method")
                params = msg.get("params") or {}

                # 处理 Network 拦截
                if method == "Network.responseReceived":
                    url = str((params.get("response") or {}).get("url") or "")
                    req_id = str(params.get("requestId") or "")
                    if plat == "douyin" and "/aweme/v1/web/history/read" in url:
                        pending_req[req_id] = "douyin_history"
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

                elif mid is not None and mid in body_req_map:
                    kind = body_req_map.pop(mid)
                    body_text = str(((msg.get("result") or {}).get("body")) or "")
                    if body_text:
                        self._ingest_captured_json(plat, kind, body_text, seen_keys)

                elif mid is not None and isinstance((msg.get("result") or {}).get("result"), dict):
                    val = msg["result"]["result"].get("value")
                    if plat == "youtube" and isinstance(val, str) and val.startswith("{") and (
                        "videoRenderer" in val or "lockupViewModel" in val
                    ):
                        self._ingest_captured_json(plat, "youtube_initial", val, seen_keys)

        with self._lock:
            cur = self._sessions.get(plat, {})
            if cur.get("state") != "error":
                self._sessions[plat] = {
                    "state": "done",
                    "captured_count": int(cur.get("captured_count", 0)),
                    "new_count": int(cur.get("new_count", 0)),
                    "message": f"采集结束，共捕获 {cur.get('captured_count', 0)} 条，新增入库 {cur.get('new_count', 0)} 条",
                }

    def _ingest_captured_json(self, plat: str, kind: str, body_text: str, seen_keys: set[str]) -> None:
        try:
            payload = json.loads(body_text)
        except ValueError:
            return
        settings = self.get_settings()
        if plat == "douyin":
            items = parse_douyin_api_payload(payload, settings=settings)
        else:
            items = parse_youtube_innertube_payload(payload, settings=settings)
        if not items:
            return

        fresh = [it for it in items if it["item_key"] not in seen_keys]
        if not fresh:
            return
        for it in fresh:
            seen_keys.add(it["item_key"])

        res = self.on_ingest(fresh, kind)
        with self._lock:
            cur = self._sessions.get(plat, {})
            cap = int(cur.get("captured_count", 0)) + len(fresh)
            new_c = int(cur.get("new_count", 0)) + int(res.get("new", 0))
            self._sessions[plat] = {
                "state": "capturing",
                "captured_count": cap,
                "new_count": new_c,
                "message": f"正在同步真实观看历史：已捕获 {cap} 条（新增 {new_c} 条），下滑窗口可继续加载更早记录",
            }

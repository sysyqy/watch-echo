"""核心业务编排层：串联多平台存储、B站全量同步与收藏明细、抖音/油管导入、AI 复盘权限、分类笔记与本地备份。"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import shutil
import socket
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import qrcode

from bili_echo.ai.client import AIConfigManager, BYOKAIClient
from bili_echo.analytics.classifier import should_enter_knowledge_inbox
from bili_echo.analytics.demo_data import generate_demo_history
from bili_echo.analytics.reports import (
    build_annual_report,
    build_anti_dust_list,
    build_daily_stats,
    build_local_fallback_markdown,
    normalize_topic_name,
    render_standalone_annual_html,
)
from bili_echo.bilibili.auth import BiliAuthManager
from bili_echo.bilibili.content import BiliContentExtractor
from bili_echo.bilibili.history import BiliHistorySyncer, parse_external_history_json
from bili_echo.desktop.tray import open_local_path
from bili_echo.paths import AppPaths, resolve_paths
from bili_echo.platforms.browser_sync import parse_browser_history_rows, sync_from_local_browsers
from bili_echo.platforms.edge_cdp import (
    PlatformCaptureManager,
    parse_douyin_api_payload,
    parse_youtube_innertube_payload,
)
from bili_echo.platforms.importers import parse_archive_zip_bytes, parse_douyin_history, parse_youtube_history
from bili_echo.storage.archive import MonthlyJsonArchive
from bili_echo.storage.crypto import LocalVault
from bili_echo.storage.db import LocalDatabase, now_iso

CN_TZ = timezone(timedelta(hours=8))
VALID_PLATFORMS = {"all", "bilibili", "douyin", "youtube"}


def normalize_platform(platform: str | None) -> str:
    p = (platform or "all").strip().lower()
    return p if p in VALID_PLATFORMS else "all"


def _safe_filename(name: str, fallback: str = "general") -> str:
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "_", (name or "").strip()).strip("_")
    return cleaned[:32] or fallback


class BiliEchoService:
    """回响统一应用服务（单实例注入至 API 与后台调度器）。"""

    def __init__(self, paths: AppPaths | None = None) -> None:
        self.paths = paths or resolve_paths()
        self.paths.ensure_runtime_dirs()

        self.vault = LocalVault(self.paths.key_path)
        self.db = LocalDatabase(self.paths.db_path)
        self.archive = MonthlyJsonArchive(self.paths.history_dir)
        self.auth = BiliAuthManager(self.paths, self.vault)
        self.syncer = BiliHistorySyncer(self.auth)
        self.extractor = BiliContentExtractor(self.auth)
        self.ai_config = AIConfigManager(self.paths, self.vault)
        self.ai_client = BYOKAIClient(self.ai_config, self.db)
        self.capture_mgr = PlatformCaptureManager(
            self.paths,
            on_ingest=lambda items, src: self.ingest_items(items, source=src),
            get_settings=lambda: self.db.get_settings(),
            on_finish=self._on_capture_finished,
        )
        self._sync_lock = threading.Lock()
        self._sync_task: asyncio.Task[Any] | None = None
        self._sync_state: dict[str, Any] = {
            "running": False,
            "full_backfill": False,
            "stage": "idle",
            "pages_fetched": 0,
            "items_fetched": 0,
            "new_count": 0,
            "message": "",
            "started_at": "",
            "finished_at": "",
            "error": "",
            "result": None,
        }

    def _on_capture_finished(self, plat: str, fetched: int, new_cnt: int, message: str) -> None:
        self.db.record_sync_run(now_iso(), "success", fetched, new_cnt, f"{plat}_cdp", message)

    def get_sync_status(self) -> dict[str, Any]:
        with self._sync_lock:
            return dict(self._sync_state)

    def start_bilibili_sync_async(self, *, full_backfill: bool = True) -> dict[str, Any]:
        with self._sync_lock:
            if self._sync_state.get("running"):
                return dict(self._sync_state)
            self._sync_state = {
                "running": True,
                "full_backfill": full_backfill,
                "stage": "starting",
                "pages_fetched": 0,
                "items_fetched": 0,
                "new_count": 0,
                "message": "正在启动 B站全量拉取..." if full_backfill else "正在启动 B站增量同步...",
                "started_at": now_iso(),
                "finished_at": "",
                "error": "",
                "result": None,
            }

        async def _runner() -> None:
            try:
                res = await self.run_bilibili_sync(full_backfill=full_backfill)
                with self._sync_lock:
                    self._sync_state.update(
                        {
                            "running": False,
                            "stage": "done",
                            "pages_fetched": int(res.get("pages_fetched", 0)),
                            "items_fetched": int(res.get("fetched", 0)),
                            "new_count": int(res.get("new", 0)),
                            "message": str(res.get("message") or "同步完成"),
                            "finished_at": now_iso(),
                            "error": "",
                            "result": res,
                        }
                    )
            except Exception as exc:
                with self._sync_lock:
                    self._sync_state.update(
                        {
                            "running": False,
                            "stage": "error",
                            "message": str(exc),
                            "finished_at": now_iso(),
                            "error": str(exc),
                        }
                    )

        self._sync_task = asyncio.create_task(_runner())
        return self.get_sync_status()

    def today_str(self) -> str:
        return datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")

    def clamp_to_today(self, date_str: str) -> str:
        """禁止查询未来日期，若超出今日则自动收敛至今日。"""
        today = self.today_str()
        if not date_str or date_str > today:
            return today
        return date_str

    def read_legal_documents(self) -> dict[str, str]:
        docs_dir = self.paths.root_dir / "docs"
        if not docs_dir.exists() and self.paths.static_dir.parent.joinpath("docs").exists():
            docs_dir = self.paths.static_dir.parent / "docs"

        def _load(name: str, fallback: str) -> str:
            p = docs_dir / name
            if p.exists():
                return p.read_text(encoding="utf-8")
            return fallback

        return {
            "privacy": _load("PRIVACY.md", "回响纯本地运行在你的电脑上，历史记录、登录凭据与 AI 密钥全部留在本地硬盘，不会上传给开发者。"),
            "terms": _load("TERMS.md", "回响基于 MIT 协议开源，与各视频平台官方无隶属关系，仅限用于整理与复盘本人账号的观看记录。"),
            "disclaimer": _load("DISCLAIMER.md", "本工具按现状提供，AI 摘要与知识点仅供参考，原视频版权归原创作者及相关权利人所有。"),
        }

    def ingest_items(self, items: list[dict[str, Any]], *, source: str = "bilibili_api") -> dict[str, Any]:
        if not items:
            return {"fetched": 0, "new": 0, "updated": 0, "months": {}}

        months = self.archive.upsert_records(items)
        db_res = self.db.upsert_history_batch(items)

        existing_kb = {k["item_key"]: k for k in self.db.list_knowledge_items(status="all", limit=5000)}
        inbox_added = 0
        for it in items:
            enter, confidence = should_enter_knowledge_inbox(it)
            if enter and it["item_key"] not in existing_kb:
                self.db.upsert_knowledge_item(
                    it["item_key"],
                    status="inbox",
                    confidence=confidence,
                    source_level="L4_META_ONLY",
                )
                inbox_added += 1

        return {
            "fetched": len(items),
            "new": db_res["new"],
            "updated": db_res["updated"],
            "inbox_added": inbox_added,
            "months": months,
            "source": source,
        }

    async def run_bilibili_sync(self, *, full_backfill: bool = False) -> dict[str, Any]:
        started = now_iso()
        settings = self.db.get_settings()
        latest_ts = self.db.get_latest_view_at(platform="bilibili")

        def _on_progress(prog: dict[str, Any]) -> None:
            with self._sync_lock:
                self._sync_state.update(
                    {
                        "stage": prog.get("stage", "history"),
                        "pages_fetched": int(prog.get("pages_fetched", 0)),
                        "items_fetched": int(prog.get("items_fetched", 0)),
                        "message": str(prog.get("message") or ""),
                    }
                )

        try:
            res = await self.syncer.fetch_incremental(
                latest_view_at=latest_ts,
                full_backfill=full_backfill,
                settings=settings,
                on_progress=_on_progress,
            )
            ingest = self.ingest_items(res["items"], source="bilibili_api")
            toview_cnt = self.db.replace_toview(res.get("toview") or []) if res.get("toview") is not None else 0
            fav_cnt = self.db.replace_fav_folders(res.get("fav_folders") or []) if res.get("fav_folders") is not None else 0
            fav_items_cnt = self.db.replace_fav_items(res.get("fav_items") or []) if res.get("fav_items") else 0
            pop_cnt = self.db.replace_popular_videos(res.get("popular_items") or []) if res.get("popular_items") else 0

            # 顺手补全高频 UP 主真实头像（仅查缺失者，轻量不卡顿）
            await self.refresh_missing_creator_avatars(limit=10)

            msg = (
                f"同步 {res['pages_fetched']} 页 B站历史（新增 {ingest['new']} 条），"
                f"更新 {toview_cnt} 条稍后再看、{fav_cnt} 个收藏夹（{fav_items_cnt} 条明细）与 {pop_cnt} 条热门对照"
            )
            self.db.record_sync_run(started, "success", ingest["fetched"], ingest["new"], "bilibili_api", msg)
            return {
                "status": "success",
                "pages_fetched": res["pages_fetched"],
                "refresh_result": res["refresh_result"],
                "toview_count": toview_cnt,
                "fav_folder_count": fav_cnt,
                "fav_item_count": fav_items_cnt,
                "popular_count": pop_cnt,
                **ingest,
                "message": msg,
            }
        except Exception as exc:
            self.db.record_sync_run(started, "error", 0, 0, "bilibili_api", str(exc))
            raise

    async def refresh_missing_creator_avatars(self, *, year: int | None = None, limit: int = 12) -> int:
        """为高频 B站 UP 主按需补全头像缓存（用于年度报告灵魂 UP 主展示）。"""
        existing_avatars = self.db.get_creator_avatars("bilibili")
        items = self.db.get_all_history_for_year(year, "bilibili") if year else self.db.get_all_history("bilibili")
        counts: dict[int, dict[str, Any]] = {}
        for it in items:
            mid = int(it.get("author_mid") or 0)
            name = str(it.get("author_name") or "").strip()
            if mid <= 0 or not name:
                continue
            if str(mid) in existing_avatars:
                continue
            slot = counts.setdefault(mid, {"author_mid": mid, "author_name": name, "sec": 0})
            slot["sec"] += int(it.get("estimated_watch_seconds") or 0)
        targets = sorted(counts.values(), key=lambda x: x["sec"], reverse=True)[:limit]
        if not targets:
            return 0
        try:
            fetched = await self.syncer.fetch_creator_faces(targets)
            if fetched:
                self.db.save_creator_avatars(fetched)
            return len(fetched)
        except Exception:
            return 0

    def import_external_json_text(self, raw_text: str, *, source: str = "infinite_history_json") -> dict[str, Any]:
        started = now_iso()
        settings = self.db.get_settings()
        items = parse_external_history_json(raw_text, source=source, settings=settings)
        if not items:
            raise ValueError("未能从文件中解析出有效 B站观看记录，请确认文件为标准 JSON 或 JSONL 历史导出格式。")
        ingest = self.ingest_items(items, source=source)
        msg = f"成功导入 {ingest['fetched']} 条 B站历史（新增 {ingest['new']} 条，归档至 {len(ingest['months'])} 个月份）"
        self.db.record_sync_run(started, "success", ingest["fetched"], ingest["new"], source, msg)
        return {"status": "success", **ingest, "message": msg}

    def import_platform_history(self, platform: str, raw_text: str, *, filename: str = "") -> dict[str, Any]:
        plat = normalize_platform(platform)
        started = now_iso()
        settings = self.db.get_settings()
        if plat == "youtube":
            items = parse_youtube_history(raw_text, settings=settings)
            label = "油管"
        elif plat == "douyin":
            items = parse_douyin_history(raw_text, settings=settings)
            label = "抖音"
        else:
            items = parse_external_history_json(raw_text, source=f"file:{filename or 'bili.json'}", settings=settings)
            label = "B站"

        if not items:
            raise ValueError(f"未能从文件中解析出有效{label}观看记录，请核对导出格式。")
        src = f"{plat}:{filename or 'import'}"
        ingest = self.ingest_items(items, source=src)
        msg = f"成功导入 {ingest['fetched']} 条{label}记录（新增 {ingest['new']} 条）"
        self.db.record_sync_run(started, "success", ingest["fetched"], ingest["new"], src, msg)
        return {"status": "success", "platform": plat, **ingest, "message": msg}

    def import_archive_zip(self, platform: str, raw_bytes: bytes, *, filename: str = "") -> dict[str, Any]:
        plat = normalize_platform(platform)
        started = now_iso()
        settings = self.db.get_settings()
        items = parse_archive_zip_bytes(raw_bytes, plat, settings=settings)
        if not items:
            raise ValueError("压缩包中未识别到有效观看历史 JSON / HTML / CSV 文件")
        src = f"{plat}:zip:{filename or 'archive.zip'}"
        ingest = self.ingest_items(items, source=src)
        label = {"youtube": "油管", "douyin": "抖音"}.get(plat, "B站")
        msg = f"已从压缩包解析 {ingest['fetched']} 条{label}记录（新增 {ingest['new']} 条）"
        self.db.record_sync_run(started, "success", ingest["fetched"], ingest["new"], src, msg)
        return {"status": "success", "platform": plat, **ingest, "message": msg}

    def purge_dirty_douyin(self) -> dict[str, Any]:
        removed = self.db.purge_dirty_douyin()
        return {"status": "ok", "removed": removed, "message": f"已清理 {removed} 条旧版抖音网页占位记录"}

    def get_network_info(self, listen_host: str = "127.0.0.1", port: int = 18765) -> dict[str, Any]:
        import ipaddress

        candidates: list[str] = []
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = str(info[4][0])
                if ip not in candidates:
                    candidates.append(ip)
        except Exception:
            pass

        def _is_usable_lan(ip_str: str) -> bool:
            if ip_str.startswith(("127.", "169.254.", "198.18.", "198.19.")):
                return False
            try:
                return ipaddress.IPv4Address(ip_str).is_private
            except ValueError:
                return False

        usable = [ip for ip in candidates if _is_usable_lan(ip)]
        usable.sort(
            key=lambda x: (
                0 if x.startswith("192.168.") else (1 if x.startswith("10.") else 2)
            )
        )

        lan_ip = usable[0] if usable else ""
        if not lan_ip:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.connect(("8.8.8.8", 80))
                    probe = str(s.getsockname()[0])
                    lan_ip = probe if _is_usable_lan(probe) else "127.0.0.1"
            except Exception:
                lan_ip = "127.0.0.1"

        settings = self.db.get_settings()
        lan_enabled = bool(settings.get("lan_access_enabled", False)) or listen_host in {"0.0.0.0", "::"}
        lan_url = f"http://{lan_ip}:{port}"
        local_url = f"http://127.0.0.1:{port}"
        qr_img = qrcode.make(lan_url).convert("RGB")
        buf = io.BytesIO()
        qr_img.save(buf, format="PNG")
        qr_data_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        return {
            "lan_enabled": lan_enabled,
            "listening_all": listen_host in {"0.0.0.0", "::"},
            "lan_ip": lan_ip,
            "port": port,
            "local_url": local_url,
            "lan_url": lan_url,
            "qr_data_uri": qr_data_uri,
            "firewall_command": f'New-NetFirewallRule -DisplayName "Watch Echo LAN {port}" -Direction Inbound -Protocol TCP -LocalPort {port} -Profile Private -Action Allow',
            "http_note": "局域网 HTTP 仅在自家 Wi-Fi 内网传输，公共证书机构无法为 192.168.x.x 签发受信任 HTTPS，浏览器提示不安全属正常现象。",
        }

    def ingest_extension_payload(
        self,
        platform: str,
        *,
        payloads: list[Any] | None = None,
        history_rows: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """接收浏览器伴随扩展回传的油管或抖音记录，合并精确浏览时间戳与视频元信息。"""
        plat = normalize_platform(platform)
        if plat not in {"douyin", "youtube"}:
            raise ValueError("扩展仅支持同步 douyin 或 youtube")

        started = now_iso()
        settings = self.db.get_settings()
        src = f"{plat}_extension"

        hist_items = parse_browser_history_rows(history_rows or [], plat, settings=settings)
        hist_map: dict[str, dict[str, Any]] = {it["item_key"]: it for it in hist_items}
        for it in hist_items:
            it["source"] = src

        merged: dict[str, dict[str, Any]] = {}
        for p in payloads or []:
            parsed = (
                parse_youtube_innertube_payload(p, settings=settings, source=src)
                if plat == "youtube"
                else parse_douyin_api_payload(p, settings=settings, source=src)
            )
            for it in parsed:
                key = it["item_key"]
                if key in merged:
                    continue
                exact = hist_map.pop(key, None)
                if exact and int(exact.get("view_at") or 0) > 0:
                    it["view_at"] = exact["view_at"]
                    it["view_date"] = exact["view_date"]
                    it["watch_count"] = max(int(it.get("watch_count") or 1), int(exact.get("watch_count") or 1))
                merged[key] = it

        for key, rest in hist_map.items():
            merged.setdefault(key, rest)

        all_items = sorted(merged.values(), key=lambda x: int(x.get("view_at") or 0), reverse=True)
        ingest = self.ingest_items(all_items, source=src)
        label = "油管" if plat == "youtube" else "抖音"
        msg = f"扩展同步{label} {ingest['fetched']} 条（新增 {ingest['new']} 条）"
        self.db.record_sync_run(started, "success", ingest["fetched"], ingest["new"], src, msg)
        return {"status": "success", "platform": plat, **ingest, "message": msg}

    def sync_platform_from_browser(self, platform: str, days: int = 180) -> dict[str, Any]:
        """无感扫描本机 Edge / Chrome 历史记录，一键提取抖音或油管观看足迹。"""
        plat = normalize_platform(platform)
        if plat not in {"douyin", "youtube"}:
            raise ValueError("仅支持无感同步 douyin 或 youtube")
        label = "油管" if plat == "youtube" else "抖音"
        started = now_iso()
        settings = self.db.get_settings()
        res = sync_from_local_browsers(plat, days=days, settings=settings)
        items = res["items"]
        if not items:
            msg = f"已扫描本机浏览器（{', '.join(res['browsers_scanned']) or '未检测到'}），近 {days} 天暂无{label}观看记录"
            self.db.record_sync_run(started, "success", 0, 0, f"{plat}_browser", msg)
            return {
                "status": "success",
                "platform": plat,
                "fetched": 0,
                "new": 0,
                "updated": 0,
                "browsers_scanned": res["browsers_scanned"],
                "message": msg,
            }
        ingest = self.ingest_items(items, source=f"{plat}_browser")
        msg = f"已无感同步{label} {ingest['fetched']} 条记录（新增 {ingest['new']} 条）"
        self.db.record_sync_run(started, "success", ingest["fetched"], ingest["new"], f"{plat}_browser", msg)
        return {
            "status": "success",
            "platform": plat,
            "browsers_scanned": res["browsers_scanned"],
            **ingest,
            "message": msg,
        }

    def seed_demo_data(self) -> dict[str, Any]:
        items, demo_toview, demo_favs = generate_demo_history()
        ingest = self.ingest_items(items, source="demo")
        self.db.replace_toview(demo_toview)
        self.db.replace_fav_folders(demo_favs)
        demo_notes = {
            "BV1DemoLearn01": (
                "mastered",
                "L1_SUBTITLE",
                "系统梳理了界面层次与去模板化设计：统一栅格间距、低饱和渐变面色分层、清晰图标与等宽数字。",
                ["用温和层次替代纯白纯黑硬块", "状态徽章与操作按钮清晰分开", "数字指标使用等宽字体对齐"],
                ["界面设计", "视觉层次"],
            ),
            "BV1DemoLearn02": (
                "mastered",
                "L1_SUBTITLE",
                "拆解了 FastAPI 异步路由与 httpx 连接池复用，重点讲解限速退避与 SQLite WAL 并发配置。",
                ["I/O 密集型接口使用 AsyncClient 复用连接池", "调用外部接口增加随机抖动与指数退避", "SQLite 开启 WAL 模式提升读写稳定性"],
                ["Python", "FastAPI"],
            ),
            "BV1DemoLearn03": (
                "review",
                "L2_BILI_AI_SUMMARY",
                "分析 Agent 工具调用循环与上下文精简策略，解释为什么结构化状态落盘比硬塞长对话更稳健。",
                ["工具边界清晰能显著降低误调用", "复杂任务靠外部状态文件接力而非无限堆叠历史"],
                ["AI Agent", "上下文工程"],
            ),
            "BV1DemoLearn04": (
                "inbox",
                "L2_BILI_AI_SUMMARY",
                "演示达芬奇基础节点树搭建顺序：曝光还原、白平衡校准、肤色隔离与风格化微调。",
                ["先完成色彩空间转换再微调局部肤色", "善用并行节点减少色彩裁切"],
                ["达芬奇", "调色"],
            ),
            "BV1DemoEnt02": (
                "review",
                "L3_DESC_PAGES",
                "盘点本年度多款剧情向新作的发售时间线与制作组背景，后半段含深度剧情对比。",
                ["前半段梳理新作时间轴", "后半段解析关键剧本结构与避坑建议"],
                ["剧情游戏", "游戏盘点"],
            ),
        }
        for key, (st, lvl, summary, takeaways, tags) in demo_notes.items():
            if self.db.get_item(key):
                self.db.upsert_knowledge_item(
                    key,
                    status=st,
                    confidence="high",
                    source_level=lvl,
                    ai_summary=summary,
                    takeaways=takeaways,
                    topic_tags=tags,
                )
        return {"status": "success", **ingest, "message": f"已加载 {ingest['fetched']} 条体验数据"}

    def clear_demo_data(self) -> dict[str, Any]:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM knowledge_items WHERE item_key IN (SELECT item_key FROM history_items WHERE source = 'demo')")
            conn.execute("DELETE FROM video_contents WHERE item_key IN (SELECT item_key FROM history_items WHERE source = 'demo')")
            conn.execute("DELETE FROM watch_events WHERE item_key IN (SELECT item_key FROM history_items WHERE source = 'demo')")
            conn.execute("DELETE FROM bili_toview WHERE bvid LIKE 'BV1Demo%'")
            conn.execute("DELETE FROM bili_fav_folders WHERE folder_id IN (1001, 1002, 1003)")
            cur = conn.execute("DELETE FROM history_items WHERE source = 'demo'")
            removed = cur.rowcount
        return {"status": "success", "removed": int(removed), "message": f"已清除 {removed} 条体验数据"}

    async def extract_and_summarize_video(self, item_key: str) -> dict[str, Any]:
        item = self.db.get_item(item_key)
        if not item:
            raise ValueError(f"未找到视频记录：{item_key}")

        plat = str(item.get("platform") or "bilibili")
        cached = self.db.get_video_content(item_key)
        if cached and cached.get("source_level") != "L4_META_ONLY":
            content = {
                "item_key": item_key,
                "bvid": cached.get("bvid", ""),
                "source_level": cached["source_level"],
                "description": cached.get("description", ""),
                "pages": json.loads(cached.get("pages_json") or "[]"),
                "tags": json.loads(cached.get("tags_json") or "[]"),
                "bili_summary": cached.get("bili_summary", ""),
                "bili_outline": json.loads(cached.get("bili_outline_json") or "[]"),
                "subtitle_excerpt": cached.get("subtitle_excerpt", ""),
            }
        elif plat != "bilibili":
            content = {
                "item_key": item_key,
                "bvid": str(item.get("bvid") or ""),
                "source_level": "L4_META_ONLY",
                "description": "",
                "pages": [],
                "tags": [t for t in [item.get("tname"), item.get("tag_name")] if t],
                "bili_summary": "",
                "bili_outline": [],
                "subtitle_excerpt": "",
                "interaction": {"is_fav": False, "is_coin": False, "is_like": False},
            }
            self.db.save_video_content(content)
        else:
            try:
                content = await self.extractor.extract_for_item(item)
            except Exception:
                content = {
                    "item_key": item_key,
                    "bvid": str(item.get("bvid") or ""),
                    "source_level": "L4_META_ONLY",
                    "description": "",
                    "pages": [],
                    "tags": [t for t in [item.get("tname"), item.get("tag_name")] if t],
                    "bili_summary": "",
                    "bili_outline": [],
                    "subtitle_excerpt": "",
                    "interaction": {"is_fav": False, "is_coin": False, "is_like": False},
                }
            self.db.save_video_content(content)
            inter = content.get("interaction") or {}
            if any(inter.values()):
                self.db.update_item_interaction(
                    item_key,
                    bool(inter.get("is_fav")),
                    bool(inter.get("is_coin")),
                    bool(inter.get("is_like")),
                )

        if self.ai_client.is_ready():
            ai_res = await self.ai_client.summarize_video(item, content)
            kb = self.db.upsert_knowledge_item(
                item_key,
                source_level=ai_res["source_level"],
                ai_summary=ai_res["summary"],
                takeaways=ai_res["takeaways"],
                topic_tags=ai_res["topic_tags"],
            )
            return {"mode": "ai", "result": ai_res, "knowledge_item": kb, "content_level": content["source_level"]}

        fallback_summary = (
            content.get("bili_summary")
            or (content.get("description") or "")[:160]
            or f"当前尚未配置 AI 密钥，已保存基础信息（内容层级：{content['source_level']}）。"
        )
        fallback_points = [str(sec["title"]) for sec in (content.get("bili_outline") or [])[:4] if sec.get("title")]
        kb = self.db.upsert_knowledge_item(
            item_key,
            source_level=content["source_level"],
            ai_summary=fallback_summary,
            takeaways=fallback_points,
        )
        return {
            "mode": "local_only",
            "result": {
                "summary": fallback_summary,
                "takeaways": fallback_points,
                "source_level": content["source_level"],
                "tokens_used": 0,
            },
            "knowledge_item": kb,
            "content_level": content["source_level"],
        }

    def save_ai_reflection(self, category: str, title: str, content: str) -> dict[str, Any]:
        """将 AI 生成或整理的反思按分类存入 data/ai_notes/<category>.json，避免散乱污染。"""
        safe_cat = _safe_filename(category, "reflection")
        self.paths.ai_notes_dir.mkdir(parents=True, exist_ok=True)
        file_path = self.paths.ai_notes_dir / f"{safe_cat}.json"
        existing: list[dict[str, Any]] = []
        if file_path.exists():
            try:
                loaded = json.loads(file_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    existing = loaded
            except ValueError:
                existing = []
        entry = {
            "id": uuid.uuid4().hex[:10],
            "category": safe_cat,
            "title": title or f"{self.today_str()} 复盘记录",
            "content": content,
            "created_at": now_iso(),
        }
        existing.insert(0, entry)
        file_path.write_text(json.dumps(existing[:200], ensure_ascii=False, indent=2), encoding="utf-8")
        return entry

    def list_ai_reflections(self) -> list[dict[str, Any]]:
        if not self.paths.ai_notes_dir.exists():
            return []
        out: list[dict[str, Any]] = []
        for p in sorted(self.paths.ai_notes_dir.glob("*.json")):
            try:
                rows = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(rows, list):
                    out.extend(rows)
            except ValueError:
                continue
        out.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        return out[:60]

    def apply_ai_review_actions(
        self,
        user_message: str,
        ai_reply: str,
        actions: list[dict[str, Any]],
    ) -> tuple[str, list[dict[str, Any]]]:
        """将 AI 返回的知识状态、分类/观看状态修正落盘，并保存完整撤销快照。"""
        batch_id = uuid.uuid4().hex[:12]
        applied: list[dict[str, Any]] = []
        undo_records: list[dict[str, Any]] = []

        for act in actions:
            item_key = act["item_key"]
            item = self.db.get_item(item_key)
            if not item:
                continue
            prev_kb = self.db.get_raw_knowledge_item(item_key)
            undo_rec: dict[str, Any] = {
                "item_key": item_key,
                "previous": (
                    {"status": prev_kb["status"], "user_note": prev_kb["user_note"]}
                    if prev_kb is not None
                    else None
                ),
            }

            cat_override = act.get("category_type") or None
            ws_override = act.get("watch_status") or None
            if cat_override or ws_override:
                undo_rec["previous_history"] = {
                    "category_type": item.get("category_type", "general"),
                    "watch_status": item.get("watch_status", "completed"),
                }
                self.db.update_history_overrides(item_key, category_type=cat_override, watch_status=ws_override)

            undo_records.append(undo_rec)

            new_status = act.get("status") or (prev_kb["status"] if prev_kb else "inbox")
            note_to_write = act.get("user_note") or None
            if note_to_write and prev_kb and prev_kb.get("user_note"):
                if note_to_write not in str(prev_kb["user_note"]):
                    note_to_write = f"{prev_kb['user_note']}；{note_to_write}"

            tags = act.get("topic_tags") or None
            if act.get("status") or note_to_write or tags:
                self.db.upsert_knowledge_item(
                    item_key,
                    status=new_status,
                    user_note=note_to_write,
                    topic_tags=tags,
                )

            applied.append(
                {
                    "item_key": item_key,
                    "title": item["title"],
                    "status": act.get("status") or (prev_kb["status"] if prev_kb else ""),
                    "category_type": cat_override or "",
                    "watch_status": ws_override or "",
                    "user_note": note_to_write or (prev_kb["user_note"] if prev_kb else ""),
                    "reason": act.get("reason", ""),
                }
            )

        if undo_records:
            self.db.save_ai_action_log(batch_id, user_message, ai_reply, undo_records)

        return batch_id, applied

    def _extract_target_dates(self, text: str) -> list[str]:
        today_dt = datetime.now(tz=CN_TZ).date()
        dates: list[str] = []

        def _add(d_str: str) -> None:
            if d_str not in dates:
                dates.append(d_str)

        if "今天" in text or "今日" in text:
            _add(today_dt.strftime("%Y-%m-%d"))
        if "昨天" in text or "昨日" in text:
            _add((today_dt - timedelta(days=1)).strftime("%Y-%m-%d"))
        if "前天" in text:
            _add((today_dt - timedelta(days=2)).strftime("%Y-%m-%d"))
        for y, m, d in re.findall(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})", text):
            try:
                dt = datetime(int(y), int(m), int(d)).date()
                if dt <= today_dt:
                    _add(dt.strftime("%Y-%m-%d"))
            except ValueError:
                pass
        for m, d in re.findall(r"(?<!\d)(\d{1,2})月(\d{1,2})[日号]?", text):
            try:
                dt = datetime(today_dt.year, int(m), int(d)).date()
                if dt > today_dt:
                    dt = datetime(today_dt.year - 1, int(m), int(d)).date()
                _add(dt.strftime("%Y-%m-%d"))
            except ValueError:
                pass
        return dates

    async def chat_review(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]] | None = None,
        platform: str = "all",
        conversation_id: str = "",
    ) -> dict[str, Any]:
        if not self.ai_client.is_ready():
            raise RuntimeError("请先配置并启用 AI 密钥，再开启复盘对话。")
        plat = normalize_platform(platform)
        target_dates = self._extract_target_dates(user_message)
        date_items = self.db.get_items_for_dates_ai(target_dates, limit=35, platform=plat) if target_dates else []
        recent = self.db.get_recent_items_for_ai(limit=45, platform=plat)

        merged_items: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for it in [*date_items, *recent]:
            k = str(it["item_key"])
            if k not in seen_keys:
                seen_keys.add(k)
                merged_items.append(it)
            if len(merged_items) >= 55:
                break

        stats_context = {
            "today": self.today_str(),
            "platform": plat,
            "overview_counts": self.db.get_overview_counts(platform=plat),
            "daily_counts_last_14d": self.db.get_daily_summary_for_ai(days=14, platform=plat),
            "user_notes": self.db.get_recent_user_notes_for_ai(limit=20, platform=plat),
        }

        conv_id = conversation_id.strip()
        conv_title = user_message.strip()[:28] or "新对话"
        history_turns = conversation_history or []
        if conv_id:
            existing_conv = self.db.get_ai_conversation(conv_id)
            if existing_conv:
                conv_title = existing_conv["title"]
                if not history_turns:
                    history_turns = [
                        {"role": str(m["role"]), "content": str(m["content"])}
                        for m in existing_conv.get("messages", [])[-8:]
                    ]
        else:
            created = self.db.create_ai_conversation(title=conv_title, platform=plat)
            conv_id = created["id"]

        res = await self.ai_client.chat_review(
            user_message,
            merged_items,
            history_turns,
            stats_context=stats_context,
        )
        batch_id, applied = self.apply_ai_review_actions(user_message, res["reply"], res["actions"])
        saved_reflections = [
            self.save_ai_reflection(rf.get("category", "reflection"), rf.get("title", ""), rf.get("content", ""))
            for rf in (res.get("reflections") or [])
        ]
        if not saved_reflections and len(user_message.strip()) >= 8 and (len(res["reply"]) >= 60 or len(applied) > 0):
            saved_reflections.append(
                self.save_ai_reflection("dialogue", user_message.strip()[:28], res["reply"][:600])
            )

        final_batch_id = batch_id if applied else ""
        self.db.append_ai_message(conv_id, "user", user_message)
        self.db.append_ai_message(
            conv_id,
            "assistant",
            res["reply"],
            batch_id=final_batch_id,
            changes=applied,
            reflections=saved_reflections,
            model=str(res.get("model") or ""),
            tokens_used=int(res.get("tokens_used") or 0),
        )
        return {
            "conversation_id": conv_id,
            "conversation_title": conv_title,
            "batch_id": final_batch_id,
            "reply": res["reply"],
            "applied_changes": applied,
            "saved_reflections": saved_reflections,
            "tokens_used": res["tokens_used"],
            "model": res["model"],
        }

    async def get_status_panel(self, *, include_balance: bool = True, platform: str = "all") -> dict[str, Any]:
        plat = normalize_platform(platform)
        overview = self.db.get_overview_counts(platform=plat)
        settings = self.db.get_settings()
        runs = self.db.list_sync_runs(limit=3)
        balance = await self.ai_client.fetch_balance() if include_balance else {
            "supported": bool(self.ai_client.build_deepseek_balance_url()),
            "is_available": False,
            "balance_infos": [],
            "message": "点击刷新获取实时余额",
        }
        return {
            "platform": plat,
            "auth": self.auth.get_public_status(),
            "ai": self.ai_config.get_public_config(),
            "balance": balance,
            "tokens": {
                "today": self.db.get_daily_token_usage(),
                "total": self.db.get_total_token_usage(),
                "daily_budget": int(settings.get("daily_token_budget", 120000)),
            },
            "overview": overview,
            "last_sync": runs[0] if runs else None,
            "fav_folders": self.db.list_fav_folders(),
        }

    def get_daily_view(self, report_date: str, platform: str = "all") -> dict[str, Any]:
        plat = normalize_platform(platform)
        safe_date = self.clamp_to_today(report_date)
        settings = self.db.get_settings()
        items = self.db.get_history_by_date(safe_date, platform=plat)
        stats = build_daily_stats(items, safe_date, settings)
        report_key = safe_date if plat == "all" else f"{safe_date}:{plat}"
        saved_report = self.db.get_daily_report(report_key) or (self.db.get_daily_report(safe_date) if plat == "bilibili" else None)
        if saved_report is None:
            saved_report = {
                "report_date": safe_date,
                "stats": stats,
                "ai_markdown": build_local_fallback_markdown(safe_date, stats, items),
                "ai_structured": {},
                "model_used": "local-deterministic",
                "tokens_used": 0,
                "generated_at": "",
            }
        runs = self.db.list_sync_runs(limit=1)
        return {
            "date": safe_date,
            "today": self.today_str(),
            "platform": plat,
            "stats": stats,
            "items": items,
            "report": saved_report,
            "ai_ready": self.ai_client.is_ready(),
            "ai_report_dates": self.db.list_daily_report_dates(limit=15),
            "last_sync_at": runs[0]["finished_at"] if runs else "",
        }

    async def generate_daily_report(
        self,
        report_date: str,
        *,
        enrich_content: bool = True,
        platform: str = "all",
    ) -> dict[str, Any]:
        plat = normalize_platform(platform)
        safe_date = self.clamp_to_today(report_date)
        report_key = safe_date if plat == "all" else f"{safe_date}:{plat}"
        settings = self.db.get_settings()
        items = self.db.get_history_by_date(safe_date, platform=plat)
        stats = build_daily_stats(items, safe_date, settings)

        if not items:
            md = f"## {safe_date} 今日回响\n\n这一天暂无本地观看记录。可以先同步账号或导入历史档案。"
            return self.db.save_daily_report(report_key, stats, md, {}, "local-empty", 0)

        max_extract = int(settings.get("max_videos_for_deep_extract_per_day", 12))
        if enrich_content and self.auth.load_session():
            extracted_count = 0
            for it in items:
                if extracted_count >= max_extract:
                    break
                if it.get("platform", "bilibili") != "bilibili":
                    continue
                if it.get("category_type") != "learning" or it.get("watch_status") == "skimmed":
                    continue
                if it.get("source") == "demo":
                    continue
                if not self.db.get_video_content(it["item_key"]):
                    content = await self.extractor.extract_for_item(it)
                    self.db.save_video_content(content)
                    extracted_count += 1

        refreshed_items = self.db.get_history_by_date(safe_date, platform=plat)
        if self.ai_client.is_ready():
            ai_res = await self.ai_client.generate_daily_digest(safe_date, stats, refreshed_items)
            return self.db.save_daily_report(
                report_key,
                stats,
                ai_res["markdown"],
                ai_res["structured"],
                ai_res["model"],
                ai_res["tokens_used"],
            )

        md = build_local_fallback_markdown(safe_date, stats, refreshed_items)
        return self.db.save_daily_report(report_key, stats, md, {}, "local-deterministic", 0)

    def get_anti_dust(self, *, platform: str = "all", folder_id: int = 0, query: str = "") -> dict[str, Any]:
        plat = normalize_platform(platform)
        settings = self.db.get_settings()
        all_items = self.db.get_all_history(platform=plat)
        kb_items = self.db.list_knowledge_items(status="all", limit=5000, platform=plat)
        kb_map = {str(k["item_key"]): k for k in kb_items}
        base = build_anti_dust_list(all_items, kb_map, settings)
        base["toview"] = self.db.list_toview(limit=60) if plat in {"all", "bilibili"} else []
        base["fav_folders"] = self.db.list_fav_folders() if plat in {"all", "bilibili"} else []
        base["fav_items"] = self.db.list_fav_items(folder_id=folder_id or None, query=query, limit=200) if plat in {"all", "bilibili"} else []
        for tv in base["toview"]:
            tv["topic_label"] = normalize_topic_name(str(tv.get("tname") or ""), "", str(tv.get("title") or ""))
        for fi in base["fav_items"]:
            fi["topic_label"] = normalize_topic_name(str(fi.get("tname") or ""), "", str(fi.get("title") or ""))
        return base

    def get_annual_view(self, year: int, platform: str = "all") -> dict[str, Any]:
        plat = normalize_platform(platform)
        settings = self.db.get_settings()
        items = self.db.get_all_history_for_year(year, platform=plat)
        kb_items = self.db.list_knowledge_items(status="all", limit=5000, platform=plat)
        avatars = self.db.get_creator_avatars(plat)
        popular = self.db.list_popular_videos() if plat in {"all", "bilibili"} else []
        report = build_annual_report(
            items,
            kb_items,
            year,
            settings,
            creator_avatars=avatars,
            popular_videos=popular,
            platform=plat,
        )
        report["fav_folders"] = self.db.list_fav_folders()
        report["toview_count"] = len(self.db.list_toview(limit=60))
        return report

    def export_annual_html(self, year: int, platform: str = "all") -> tuple[Path, str]:
        annual = self.get_annual_view(year, platform=platform)
        profile = (self.auth.get_public_status().get("profile") or {})
        user_name = str(profile.get("uname") or "观影人")
        html_str = render_standalone_annual_html(annual, user_name=user_name)
        self.paths.exports_dir.mkdir(parents=True, exist_ok=True)
        suffix = "" if platform == "all" else f"-{platform}"
        out_path = self.paths.exports_dir / f"echo-annual-{year}{suffix}.html"
        out_path.write_text(html_str, encoding="utf-8")
        return out_path, html_str

    def export_notes_markdown(self, *, status: str = "all", platform: str = "all") -> tuple[Path, str]:
        """生成结构化 Markdown 笔记文档，可直接拖入 Google NotebookLM / Obsidian / Notion 使用。"""
        plat = normalize_platform(platform)
        items = self.db.list_knowledge_items(status=status, limit=500, platform=plat)
        reflections = self.list_ai_reflections()
        status_zh = {"inbox": "待整理", "review": "需回看", "mastered": "已掌握", "dismissed": "已归档"}
        plat_zh = {"bilibili": "B站", "douyin": "抖音", "youtube": "油管"}

        lines = [
            f"# 回响学习笔记导出（{self.today_str()}）",
            "",
            f"> 导出时间：{now_iso()} · 共 {len(items)} 条视频笔记 · 可直接导入 NotebookLM / Obsidian",
            "",
        ]
        for idx, it in enumerate(items, 1):
            p_label = plat_zh.get(str(it.get("platform") or "bilibili"), "B站")
            st_label = status_zh.get(str(it.get("status") or "inbox"), "待整理")
            lines.append(f"## {idx}. {it['title']}")
            lines.append(
                f"- 来源：{p_label} · {it.get('author_name') or '未知创作者'} · {it.get('tname') or '未分类'} · "
                f"观看日期：{it.get('view_date') or '-'} · 状态：{st_label}"
            )
            if it.get("url"):
                lines.append(f"- 链接：{it['url']}")
            if it.get("ai_summary"):
                lines.append(f"- 核心摘要：{it['ai_summary']}")
            if it.get("takeaways"):
                lines.append("- 关键要点：")
                for pt in it["takeaways"]:
                    lines.append(f"  - {pt}")
            if it.get("user_note"):
                lines.append(f"- 个人心得：{it['user_note']}")
            if it.get("topic_tags"):
                lines.append(f"- 标签：{' / '.join(it['topic_tags'])}")
            lines.append("")

        if reflections:
            lines.extend(["---", "", "## AI 复盘反思沉淀", ""])
            for rf in reflections[:30]:
                lines.append(f"### [{rf.get('category', 'reflection')}] {rf.get('title', '复盘')}")
                lines.append(f"- 记录时间：{rf.get('created_at', '')}")
                lines.append(f"\n{rf.get('content', '')}\n")

        md_text = "\n".join(lines)
        self.paths.notes_md_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.paths.notes_md_dir / f"echo-notes-{self.today_str()}.md"
        out_path.write_text(md_text, encoding="utf-8")
        return out_path, md_text

    def run_local_backup(self, custom_dir: str | None = None) -> dict[str, Any]:
        """一键备份全部本地数据（SQLite 副本 + 全量 JSON 快照 + 分类 AI 笔记）到用户指定或默认备份目录。"""
        settings = self.db.get_settings()
        target_str = (custom_dir or settings.get("backup_dir") or "").strip()
        base_dir = Path(target_str).expanduser().resolve() if target_str else self.paths.backups_dir
        stamp = datetime.now(tz=CN_TZ).strftime("%Y%m%d-%H%M%S")
        dest_dir = base_dir / f"echo-backup-{stamp}"
        dest_dir.mkdir(parents=True, exist_ok=True)

        if self.paths.db_path.exists():
            shutil.copy2(self.paths.db_path, dest_dir / "bili_echo.db")
        snapshot = self.db.export_full_snapshot()
        (dest_dir / "full-snapshot.json").write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if self.paths.ai_notes_dir.exists() and any(self.paths.ai_notes_dir.iterdir()):
            shutil.copytree(self.paths.ai_notes_dir, dest_dir / "ai_notes", dirs_exist_ok=True)
        if self.paths.notes_md_dir.exists() and any(self.paths.notes_md_dir.iterdir()):
            shutil.copytree(self.paths.notes_md_dir, dest_dir / "notes_md", dirs_exist_ok=True)

        return {
            "status": "ok",
            "backup_path": str(dest_dir),
            "created_at": now_iso(),
            "message": f"已完成本地打包备份：{dest_dir}",
        }

    def open_local_folder(self, target: str, filename: str = "") -> dict[str, Any]:
        """白名单安全打开本地目录或按月 JSONL 文件（直接唤起系统文件管理器）。"""
        settings = self.db.get_settings()
        custom_backup = str(settings.get("backup_dir") or "").strip()
        backup_root = Path(custom_backup).expanduser().resolve() if custom_backup else self.paths.backups_dir

        mapping: dict[str, Path] = {
            "data": self.paths.data_dir,
            "history": self.paths.history_dir,
            "backups": backup_root,
            "notes": self.paths.notes_md_dir,
            "ai_notes": self.paths.ai_notes_dir,
            "exports": self.paths.exports_dir,
            "extension": self.paths.extension_dir,
        }
        base = mapping.get(target)
        if base is None:
            raise ValueError("不支持打开该路径类型")
        if target == "extension":
            if not base.exists():
                raise ValueError("未找到浏览器扩展目录，请确保使用完整发行版或源码仓库")
        else:
            base.mkdir(parents=True, exist_ok=True)
        final_path = base
        if filename:
            safe_name = Path(filename).name
            candidate = (base / safe_name).resolve()
            if str(candidate).startswith(str(base.resolve())) and candidate.exists():
                final_path = candidate
        ok = open_local_path(final_path)
        return {"ok": ok, "path": str(final_path)}

    def export_full_json_file(self) -> tuple[Path, dict[str, Any]]:
        snapshot = self.db.export_full_snapshot()
        self.paths.exports_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(tz=CN_TZ).strftime("%Y%m%d-%H%M%S")
        out_path = self.paths.exports_dir / f"echo-export-{stamp}.json"
        out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        return out_path, snapshot

    def destroy_everything(self) -> dict[str, Any]:
        self.auth.clear_session()
        self.ai_config.clear()
        self.archive.clear_all()
        self.db.destroy_all_data()
        return {"status": "destroyed", "message": "已彻底清空本地历史记录、账号登录态与 AI 密钥配置"}

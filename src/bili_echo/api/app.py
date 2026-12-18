"""FastAPI 后端应用：多平台分桶、协议门禁、封面代理、余额查询、AI 权限与撤销、本地打开目录与静态前端托管。"""

from __future__ import annotations

import hashlib
import html
import json
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from bili_echo import AGREEMENT_VERSION, __version__
from bili_echo.ai.client import BudgetExceededError
from bili_echo.bilibili.auth import DEFAULT_USER_AGENT
from bili_echo.net import resolve_httpx_proxy
from bili_echo.paths import AppPaths
from bili_echo.scheduler.jobs import BackgroundSchedulerService
from bili_echo.service import BiliEchoService, normalize_platform

ALLOWED_COVER_SUFFIXES = (
    ".hdslb.com",
    ".bilibili.com",
    ".bilivideo.com",
    ".ytimg.com",
    ".ggpht.com",
    ".douyinpic.com",
    ".byteimg.com",
    ".snssdk.com",
)


def is_allowed_cover_url(url: str) -> bool:
    """仅允许代理 B站 / 油管 / 抖音官方静态图床域名，防止 SSRF。"""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return any(host == s.lstrip(".") or host.endswith(s) for s in ALLOWED_COVER_SUFFIXES)


def render_demo_cover_svg(item_key: str, title: str, zone: str, category: str) -> str:
    """为本地体验数据或加载失败视频生成克制高质感的 16:9 封面占位图。"""
    digest = int(hashlib.md5(item_key.encode("utf-8")).hexdigest()[:6], 16)
    palettes = [
        ("#14253D", "#234672", "#58A6FF"),
        ("#1F2036", "#313659", "#8E9BFF"),
        ("#142B28", "#214A43", "#4CD9A4"),
        ("#2A1D33", "#432D52", "#C49BFF"),
        ("#2E2219", "#4B3829", "#F0B866"),
    ]
    c1, c2, accent = palettes[digest % len(palettes)]
    clean_title = (title or "示例视频").strip()
    line1 = html.escape(clean_title[:14])
    line2 = html.escape(clean_title[14:28] + ("…" if len(clean_title) > 28 else ""))
    tag = "充电学习" if category == "learning" else ("轻松解压" if category == "entertainment" else "精选内容")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" width="320" height="180">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{c1}" />
      <stop offset="100%" stop-color="{c2}" />
    </linearGradient>
  </defs>
  <rect width="320" height="180" fill="url(#g)" />
  <circle cx="276" cy="36" r="64" fill="{accent}" fill-opacity="0.16" />
  <circle cx="276" cy="36" r="34" fill="none" stroke="{accent}" stroke-opacity="0.32" stroke-width="1.5" />
  <text x="20" y="88" fill="#FFFFFF" font-size="16" font-weight="600" font-family="PingFang SC, Microsoft YaHei, sans-serif">{line1}</text>
  <text x="20" y="114" fill="rgba(245,245,247,0.82)" font-size="14" font-family="PingFang SC, Microsoft YaHei, sans-serif">{line2}</text>
  <text x="20" y="152" fill="{accent}" font-size="11" font-family="PingFang SC, Microsoft YaHei, sans-serif">{tag}</text>
</svg>"""


class ConsentAcceptRequest(BaseModel):
    accepted: bool = Field(default=True)


class ManualCredentialsRequest(BaseModel):
    sessdata: str = Field(..., min_length=8)
    bili_jct: str = Field(..., min_length=4)
    refresh_token: str = ""
    buvid3: str = ""


class AIConfigUpdateRequest(BaseModel):
    enabled: bool | None = None
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None


class AITestRequest(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None


class ChatReviewRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[dict[str, str]] = Field(default_factory=list)
    platform: str = "all"
    conversation_id: str = ""


class PlatformSessionStartRequest(BaseModel):
    mode: str = Field(default="auto", pattern="^(auto|qr|window)$")


class ExtensionIngestRequest(BaseModel):
    platform: str = Field(..., pattern="^(douyin|youtube)$")
    payloads: list[Any] = Field(default_factory=list)
    history_rows: list[dict[str, Any]] = Field(default_factory=list)


class KnowledgeUpdateRequest(BaseModel):
    status: str | None = Field(default=None, pattern="^(inbox|mastered|review|dismissed)$")
    user_note: str | None = None


class ImportJsonBody(BaseModel):
    content: str = Field(..., min_length=2)
    source: str = "infinite_history_json"
    platform: str = "bilibili"


class SyncRunRequest(BaseModel):
    full_backfill: bool = False
    async_mode: bool = False


class BrowserSyncRequest(BaseModel):
    platform: str = Field(..., pattern="^(douyin|youtube)$")
    days: int = Field(default=180, ge=7, le=365)


class BackupRequest(BaseModel):
    custom_dir: str | None = None


class OpenPathRequest(BaseModel):
    target: str = Field(..., min_length=1)
    filename: str = ""


class SettingsUpdateRequest(BaseModel):
    auto_sync_enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=1440)
    daily_report_hour: int | None = Field(default=None, ge=0, le=23)
    daily_report_minute: int | None = Field(default=None, ge=0, le=59)
    daily_token_budget: int | None = Field(default=None, ge=0, le=5_000_000)
    max_videos_for_deep_extract_per_day: int | None = Field(default=None, ge=1, le=50)
    long_video_min_seconds: int | None = Field(default=None, ge=120, le=7200)
    enable_dot_grid: bool | None = None
    backup_dir: str | None = None
    lan_access_enabled: bool | None = None


def create_app(
    paths: AppPaths | None = None,
    *,
    enable_scheduler: bool = True,
) -> FastAPI:
    service = BiliEchoService(paths=paths)
    scheduler = BackgroundSchedulerService(service) if enable_scheduler else None
    cover_cache: OrderedDict[str, tuple[bytes, str]] = OrderedDict()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if scheduler is not None:
            scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.stop()
            service.capture_mgr.stop_all()

    app = FastAPI(
        title="回响 (Echo)",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.service = service
    app.state.scheduler = scheduler

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:18765",
            "http://localhost:18765",
        ],
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$|^chrome-extension://[a-z0-9]+$|^extension://[a-z0-9]+$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def require_consent() -> None:
        consent = service.db.get_consent_status()
        if not consent["accepted"]:
            raise HTTPException(
                status_code=403,
                detail="请先阅读并勾选同意用户使用协议与隐私声明，再启用同步或 AI 功能。",
            )

    # ---------- 基础状态、状态板与协议门禁 ----------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "watch-echo",
            "version": __version__,
            "agreement_version": AGREEMENT_VERSION,
            "data_dir": str(service.paths.data_dir),
        }

    @app.get("/api/bootstrap")
    def bootstrap(platform: str = Query(default="all")) -> dict[str, Any]:
        plat = normalize_platform(platform)
        runs = service.db.list_sync_runs(limit=1)
        return {
            "version": __version__,
            "today": service.today_str(),
            "platform": plat,
            "consent": service.db.get_consent_status(),
            "auth": service.auth.get_public_status(),
            "ai": service.ai_config.get_public_config(),
            "settings": service.db.get_settings(),
            "overview": service.db.get_overview_counts(platform=plat),
            "last_sync": runs[0] if runs else None,
            "paths": {
                "data_dir": str(service.paths.data_dir),
                "backups_dir": str(service.paths.backups_dir),
                "notes_md_dir": str(service.paths.notes_md_dir),
            },
            "token_usage_today": service.db.get_daily_token_usage(),
            "token_usage_total": service.db.get_total_token_usage(),
        }

    @app.get("/api/status-panel")
    async def status_panel(include_balance: bool = True, platform: str = Query(default="all")) -> dict[str, Any]:
        return await service.get_status_panel(include_balance=include_balance, platform=platform)

    @app.get("/api/legal/documents")
    def legal_documents() -> dict[str, Any]:
        return {
            "version": AGREEMENT_VERSION,
            "consent": service.db.get_consent_status(),
            "documents": service.read_legal_documents(),
        }

    @app.post("/api/consent/accept")
    def accept_consent(body: ConsentAcceptRequest) -> dict[str, Any]:
        if not body.accepted:
            raise HTTPException(status_code=400, detail="必须勾选同意协议后方可继续")
        return service.db.accept_consent()

    # ---------- 封面与头像安全代理 ----------

    @app.get("/api/proxy/cover")
    async def proxy_cover(url: str = Query(..., min_length=10)) -> Response:
        if not is_allowed_cover_url(url):
            raise HTTPException(status_code=400, detail="仅允许代理支持的视频平台官方图片域名")
        if url in cover_cache:
            data, ctype = cover_cache[url]
            cover_cache.move_to_end(url)
            return Response(content=data, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})

        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        bin_path = service.paths.covers_cache_dir / f"{digest}.bin"
        meta_path = service.paths.covers_cache_dir / f"{digest}.meta"
        if bin_path.is_file() and meta_path.is_file():
            try:
                ctype = json.loads(meta_path.read_text(encoding="utf-8")).get("ctype", "image/jpeg")
                data = bin_path.read_bytes()
                cover_cache[url] = (data, ctype)
                return Response(content=data, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
            except Exception:
                pass

        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        referer = "https://www.bilibili.com/" if ("hdslb" in host or "bili" in host) else ""
        headers = {"User-Agent": DEFAULT_USER_AGENT}
        if referer:
            headers["Referer"] = referer

        try:
            proxy = resolve_httpx_proxy()
            async with httpx.AsyncClient(headers=headers, timeout=10.0, proxy=proxy, follow_redirects=True) as client:
                resp = await client.get(url)
                if resp.status_code != 200:
                    raise HTTPException(status_code=404, detail="图片暂不可用")
                ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0]
                if not ctype.startswith("image/"):
                    raise HTTPException(status_code=400, detail="非图片资源")
                data = resp.content
                if len(data) <= 2 * 1024 * 1024:
                    cover_cache[url] = (data, ctype)
                    while len(cover_cache) > 260:
                        cover_cache.popitem(last=False)
                    try:
                        service.paths.covers_cache_dir.mkdir(parents=True, exist_ok=True)
                        bin_path.write_bytes(data)
                        meta_path.write_text(json.dumps({"ctype": ctype}), encoding="utf-8")
                    except OSError:
                        pass
                return Response(content=data, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"加载图片失败：{exc}") from exc

    @app.get("/api/demo/cover/{item_key}.svg")
    def demo_cover_svg(item_key: str) -> Response:
        item = service.db.get_item(item_key)
        if item:
            svg = render_demo_cover_svg(
                item_key,
                str(item.get("title") or ""),
                str(item.get("tname") or item.get("tag_name") or ""),
                str(item.get("category_type") or "general"),
            )
        else:
            toview = next((x for x in service.db.list_toview(limit=60) if x["bvid"] == item_key), None)
            svg = render_demo_cover_svg(
                item_key,
                str((toview or {}).get("title") or "稍后再看精选"),
                str((toview or {}).get("tname") or "待看"),
                "learning",
            )
        return Response(content=svg.encode("utf-8"), media_type="image/svg+xml; charset=utf-8")

    # ---------- B站账号扫码、自动续期与官方注销退出 ----------

    @app.get("/api/auth/status")
    def auth_status() -> dict[str, Any]:
        return service.auth.get_public_status()

    @app.post("/api/auth/qrcode/generate", dependencies=[Depends(require_consent)])
    async def auth_qrcode_generate() -> dict[str, Any]:
        try:
            return await service.auth.generate_qrcode()
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/auth/qrcode/poll", dependencies=[Depends(require_consent)])
    async def auth_qrcode_poll(qrcode_key: str = Query(..., min_length=4)) -> dict[str, Any]:
        try:
            return await service.auth.poll_qrcode(qrcode_key)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/auth/refresh", dependencies=[Depends(require_consent)])
    async def auth_refresh(force: bool = False) -> dict[str, Any]:
        try:
            return await service.auth.check_and_refresh_cookie(force=force)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/auth/manual", dependencies=[Depends(require_consent)])
    async def auth_manual(body: ManualCredentialsRequest) -> dict[str, Any]:
        try:
            profile = await service.auth.save_manual_credentials(
                body.sessdata, body.bili_jct, body.refresh_token, body.buvid3
            )
            return {"status": "ok", "profile": profile}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/auth/logout")
    async def auth_logout() -> dict[str, Any]:
        res = await service.auth.revoke_and_clear_session()
        return {"status": "logged_out", **res}

    # ---------- 同步、多平台导入与体验数据 ----------

    @app.post("/api/sync/run", dependencies=[Depends(require_consent)])
    async def sync_run(body: SyncRunRequest | None = None) -> dict[str, Any]:
        req = body or SyncRunRequest()
        try:
            if req.async_mode:
                return service.start_bilibili_sync_async(full_backfill=req.full_backfill)
            return await service.run_bilibili_sync(full_backfill=req.full_backfill)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sync/status")
    def sync_status() -> dict[str, Any]:
        return service.get_sync_status()

    @app.post("/api/sync/browser", dependencies=[Depends(require_consent)])
    def sync_browser(body: BrowserSyncRequest) -> dict[str, Any]:
        try:
            return service.sync_platform_from_browser(body.platform, days=body.days)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sync/runs")
    def sync_runs(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return {
            "runs": service.db.list_sync_runs(limit=limit),
            "months": service.archive.list_months(),
        }

    @app.post("/api/sync/import-json", dependencies=[Depends(require_consent)])
    def sync_import_json_body(body: ImportJsonBody) -> dict[str, Any]:
        try:
            if body.platform in {"douyin", "youtube"}:
                return service.import_platform_history(body.platform, body.content)
            return service.import_external_json_text(body.content, source=body.source)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sync/import-file", dependencies=[Depends(require_consent)])
    async def sync_import_file(
        file: UploadFile = File(...),
        platform: str = Form(default="bilibili"),
    ) -> dict[str, Any]:
        raw_bytes = await file.read()
        if len(raw_bytes) > 60 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="单个导入文件超过 60MB 上限")
        fname = file.filename or ""
        try:
            if fname.lower().endswith(".zip") or raw_bytes[:2] == b"PK":
                return service.import_archive_zip(platform, raw_bytes, filename=fname)
            text = raw_bytes.decode("utf-8-sig")
            if platform in {"douyin", "youtube"}:
                return service.import_platform_history(platform, text, filename=fname)
            return service.import_external_json_text(text, source=f"file:{fname or 'upload.json'}")
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- 抖音 / 油管独立窗口登录直采 & 清理旧版网页脏数据 ----------

    @app.post("/api/platforms/{platform}/session/start", dependencies=[Depends(require_consent)])
    def platform_session_start(platform: str, body: PlatformSessionStartRequest | None = None) -> dict[str, Any]:
        if platform not in {"douyin", "youtube"}:
            raise HTTPException(status_code=400, detail="仅支持启动 douyin 或 youtube 登录采集窗口")
        try:
            mode = body.mode if body is not None else "auto"
            return service.capture_mgr.start_session(platform, mode=mode)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/platforms/{platform}/session/reveal", dependencies=[Depends(require_consent)])
    def platform_session_reveal(platform: str) -> dict[str, Any]:
        if platform not in {"douyin", "youtube"}:
            raise HTTPException(status_code=400, detail="不支持该平台")
        return service.capture_mgr.reveal_session(platform)

    @app.post("/api/platforms/extension/ingest", dependencies=[Depends(require_consent)])
    def platform_extension_ingest(body: ExtensionIngestRequest) -> dict[str, Any]:
        try:
            return service.ingest_extension_payload(
                body.platform,
                payloads=body.payloads,
                history_rows=body.history_rows,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/platforms/{platform}/session/status")
    def platform_session_status(platform: str) -> dict[str, Any]:
        if platform not in {"douyin", "youtube"}:
            raise HTTPException(status_code=400, detail="不支持该平台")
        return service.capture_mgr.get_status(platform)

    @app.post("/api/platforms/{platform}/session/stop")
    def platform_session_stop(platform: str) -> dict[str, Any]:
        if platform not in {"douyin", "youtube"}:
            raise HTTPException(status_code=400, detail="不支持该平台")
        return service.capture_mgr.stop_session(platform)

    @app.post("/api/platforms/douyin/purge-dirty")
    def platform_douyin_purge_dirty() -> dict[str, Any]:
        return service.purge_dirty_douyin()

    @app.post("/api/demo/seed", dependencies=[Depends(require_consent)])
    def demo_seed() -> dict[str, Any]:
        return service.seed_demo_data()

    @app.post("/api/demo/clear")
    def demo_clear() -> dict[str, Any]:
        return service.clear_demo_data()

    # ---------- AI（多厂家 BYOK）、实时余额与受控复盘对话 ----------

    @app.get("/api/ai/config")
    def ai_config_get() -> dict[str, Any]:
        return {
            **service.ai_config.get_public_config(),
            "token_usage_today": service.db.get_daily_token_usage(),
            "token_usage_total": service.db.get_total_token_usage(),
            "daily_token_budget": service.db.get_settings().get("daily_token_budget", 120000),
        }

    @app.put("/api/ai/config", dependencies=[Depends(require_consent)])
    def ai_config_put(body: AIConfigUpdateRequest) -> dict[str, Any]:
        return service.ai_config.save(body.model_dump(exclude_none=True))

    @app.get("/api/ai/balance")
    async def ai_balance() -> dict[str, Any]:
        return await service.ai_client.fetch_balance()

    @app.post("/api/ai/test", dependencies=[Depends(require_consent)])
    async def ai_test(body: AITestRequest | None = None) -> dict[str, Any]:
        try:
            override = body.model_dump(exclude_none=True) if body is not None else None
            return await service.ai_client.test_connection(override_cfg=override)
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/ai/chat-review", dependencies=[Depends(require_consent)])
    async def ai_chat_review(body: ChatReviewRequest) -> dict[str, Any]:
        try:
            return await service.chat_review(
                body.message,
                body.history,
                platform=body.platform,
                conversation_id=body.conversation_id,
            )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/ai/conversations")
    def ai_conversations() -> dict[str, Any]:
        return {"items": service.db.list_ai_conversations(limit=50)}

    @app.get("/api/ai/conversations/{conv_id}")
    def ai_conversation_detail(conv_id: str) -> dict[str, Any]:
        conv = service.db.get_ai_conversation(conv_id)
        if not conv:
            raise HTTPException(status_code=404, detail="对话记录不存在")
        return conv

    @app.delete("/api/ai/conversations/{conv_id}")
    def ai_conversation_delete(conv_id: str) -> dict[str, Any]:
        ok = service.db.delete_ai_conversation(conv_id)
        if not ok:
            raise HTTPException(status_code=404, detail="对话记录不存在")
        return {"status": "deleted", "id": conv_id}

    @app.post("/api/ai/chat-review/undo/{batch_id}", dependencies=[Depends(require_consent)])
    def ai_chat_review_undo(batch_id: str) -> dict[str, Any]:
        try:
            res = service.db.undo_ai_action_batch(batch_id)
            service.db.mark_ai_message_undone(batch_id)
            return res
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/ai/reflections")
    def ai_reflections() -> dict[str, Any]:
        return {"items": service.list_ai_reflections()}

    # ---------- 每日报告与活跃日历 ----------

    @app.get("/api/daily/calendar")
    def daily_calendar(days: int = Query(default=84, ge=14, le=180), platform: str = Query(default="all")) -> dict[str, Any]:
        today = service.today_str()
        return {
            "today": today,
            "platform": normalize_platform(platform),
            "days": service.db.get_recent_activity_calendar(today, days=days, platform=normalize_platform(platform)),
        }

    @app.get("/api/daily/dates")
    def daily_dates(platform: str = Query(default="all")) -> dict[str, Any]:
        today = service.today_str()
        plat = normalize_platform(platform)
        with service.db.connect() as conn:
            if plat != "all":
                rows = conn.execute(
                    "SELECT DISTINCT view_date FROM history_items WHERE view_date <= ? AND platform = ? ORDER BY view_date DESC LIMIT 90",
                    (today, plat),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT DISTINCT view_date FROM history_items WHERE view_date <= ? ORDER BY view_date DESC LIMIT 90",
                    (today,),
                ).fetchall()
        return {
            "today": today,
            "history_dates": [str(r["view_date"]) for r in rows],
            "report_dates": service.db.list_daily_report_dates(limit=90),
        }

    @app.get("/api/daily/{report_date}")
    def daily_get(report_date: str, platform: str = Query(default="all")) -> dict[str, Any]:
        return service.get_daily_view(report_date, platform=platform)

    @app.post("/api/daily/{report_date}/generate", dependencies=[Depends(require_consent)])
    async def daily_generate(
        report_date: str,
        enrich_content: bool = True,
        platform: str = Query(default="all"),
    ) -> dict[str, Any]:
        try:
            report = await service.generate_daily_report(report_date, enrich_content=enrich_content, platform=platform)
            view = service.get_daily_view(report_date, platform=platform)
            view["report"] = report
            return view
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- 待看（防吃灰 + 稍后再看 + 收藏夹明细）& 一键省流 ----------

    @app.get("/api/anti-dust")
    def anti_dust(
        platform: str = Query(default="all"),
        folder_id: int = Query(default=0),
        q: str = Query(default=""),
    ) -> dict[str, Any]:
        return service.get_anti_dust(platform=platform, folder_id=folder_id, query=q)

    @app.post("/api/videos/{item_key:path}/tldr", dependencies=[Depends(require_consent)])
    async def video_tldr(item_key: str) -> dict[str, Any]:
        try:
            return await service.extract_and_summarize_video(item_key)
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- 笔记收件箱与 Markdown 导出（兼容 NotebookLM / Obsidian） ----------

    @app.get("/api/knowledge")
    def knowledge_list(
        status: str = Query(default="all"),
        platform: str = Query(default="all"),
        zone: str = Query(default=""),
        q: str = Query(default=""),
    ) -> dict[str, Any]:
        plat = normalize_platform(platform)
        items = service.db.list_knowledge_items(status=status, limit=300, platform=plat)
        if zone.strip():
            z_low = zone.strip().lower()
            items = [
                x for x in items
                if z_low == str(x.get("topic_label") or "").lower()
                or z_low in f"{x.get('topic_label', '')} {x.get('tname', '')} {x.get('tag_name', '')}".lower()
            ]
        if q.strip():
            kw = q.strip().lower()
            items = [
                x for x in items
                if kw in f"{x.get('title', '')} {x.get('author_name', '')} {x.get('topic_label', '')} {x.get('ai_summary', '')} {x.get('user_note', '')} {' '.join(x.get('topic_tags') or [])}".lower()
            ]
        all_items = service.db.list_knowledge_items(status="active" if status == "active" else "all", limit=500, platform=plat)
        zones = sorted({str(x.get("topic_label") or x.get("tname") or "").strip() for x in all_items if (x.get("topic_label") or x.get("tname"))})
        return {
            "items": items,
            "zones": zones[:30],
            "counts": service.db.get_overview_counts(platform=plat)["knowledge_counts"],
        }

    @app.get("/api/knowledge/export-md")
    def knowledge_export_md(
        status: str = Query(default="all"),
        platform: str = Query(default="all"),
        download: bool = True,
    ) -> Response:
        out_path, md_text = service.export_notes_markdown(status=status, platform=platform)
        if download:
            return Response(
                content=md_text.encode("utf-8"),
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{out_path.name}"'},
            )
        return JSONResponse(content={"path": str(out_path), "filename": out_path.name, "markdown": md_text})

    @app.patch("/api/knowledge/{item_key:path}")
    def knowledge_update(
        item_key: str,
        body: KnowledgeUpdateRequest,
        platform: str = Query(default="all"),
    ) -> dict[str, Any]:
        if not service.db.get_item(item_key):
            raise HTTPException(status_code=404, detail="视频记录不存在")
        updated = service.db.upsert_knowledge_item(
            item_key,
            status=body.status,
            user_note=body.user_note,
        )
        return {"item": updated, "counts": service.db.get_overview_counts(platform=normalize_platform(platform))["knowledge_counts"]}

    # ---------- 历史模糊检索 ----------

    @app.get("/api/history/search")
    def history_search(
        q: str = "",
        category: str = "",
        watch_status: str = "",
        platform: str = "all",
        date_from: str = "",
        date_to: str = "",
        limit: int = Query(default=60, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return service.db.search_history(
            query=q,
            category=category,
            watch_status=watch_status,
            platform=normalize_platform(platform),
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )

    # ---------- 年度报告、灵魂 UP 头像补全与离线 HTML 导出 ----------

    @app.get("/api/annual/{year}")
    async def annual_get(year: int, platform: str = Query(default="all"), fetch_avatars: bool = True) -> dict[str, Any]:
        plat = normalize_platform(platform)
        if fetch_avatars and plat in {"all", "bilibili"} and service.auth.load_session():
            await service.refresh_missing_creator_avatars(year=year, limit=8)
        return service.get_annual_view(year, platform=plat)

    @app.get("/api/annual/{year}/export-html")
    def annual_export_html(year: int, platform: str = Query(default="all"), download: bool = False) -> Response:
        out_path, html_str = service.export_annual_html(year, platform=normalize_platform(platform))
        if download:
            return Response(
                content=html_str.encode("utf-8"),
                media_type="text/html; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{out_path.name}"'},
            )
        return HTMLResponse(content=html_str)

    # ---------- 设置、本地自定义备份、打开本地目录与数据主权 ----------

    @app.get("/api/settings")
    def settings_get() -> dict[str, Any]:
        return service.db.get_settings()

    @app.put("/api/settings")
    def settings_put(body: SettingsUpdateRequest) -> dict[str, Any]:
        updated = service.db.update_settings(body.model_dump(exclude_none=True))
        if scheduler is not None:
            scheduler.reschedule()
        return updated

    @app.post("/api/data/backup")
    def data_backup(body: BackupRequest | None = None) -> dict[str, Any]:
        try:
            return service.run_local_backup(custom_dir=body.custom_dir if body else None)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"备份失败：{exc}") from exc

    @app.get("/api/system/network-info")
    def system_network_info() -> dict[str, Any]:
        host = str(getattr(app.state, "listen_host", "127.0.0.1"))
        port = int(getattr(app.state, "listen_port", 18765))
        return service.get_network_info(listen_host=host, port=port)

    @app.post("/api/system/open-path")
    def system_open_path(body: OpenPathRequest) -> dict[str, Any]:
        try:
            return service.open_local_folder(body.target, body.filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/data/export-json")
    def data_export_json(download: bool = True) -> Response:
        out_path, snapshot = service.export_full_json_file()
        if download:
            return FileResponse(
                path=str(out_path),
                filename=out_path.name,
                media_type="application/json; charset=utf-8",
            )
        return JSONResponse(content=snapshot)

    @app.post("/api/data/destroy")
    def data_destroy() -> dict[str, Any]:
        return service.destroy_everything()

    # ---------- 托管前端静态资源 ----------

    static_dir = service.paths.static_dir
    assets_dir = static_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API 路径不存在")
        index_file = static_dir / "index.html"
        if index_file.exists():
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(index_file))
        return HTMLResponse(content="<html><body><h3>回响后端已运行，请先构建前端。</h3></body></html>", status_code=200)

    return app

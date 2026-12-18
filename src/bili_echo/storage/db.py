"""本地 SQLite 索引库：负责历史去重、设备/分P/二刷事件、稍后再看、收藏夹、知识库与 AI 撤销日志。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from bili_echo import AGREEMENT_VERSION

CN_TZ = timezone(timedelta(hours=8))

DEFAULT_SETTINGS: dict[str, Any] = {
    "auto_sync_enabled": True,
    "interval_minutes": 120,
    "daily_report_hour": 22,
    "daily_report_minute": 30,
    "request_delay_min_sec": 0.45,
    "request_delay_max_sec": 0.95,
    "max_pages_per_incremental_sync": 15,
    "daily_token_budget": 50000,
    "max_videos_for_deep_extract_per_day": 8,
    "long_video_min_seconds": 480,
    "skimmed_max_seconds": 30,
    "late_night_start_hour": 23,
    "late_night_end_hour": 5,
    "enable_dot_grid": False,
    "backup_dir": "",
    "lan_access_enabled": False,
}


def now_iso() -> str:
    return datetime.now(tz=CN_TZ).strftime("%Y-%m-%d %H:%M:%S")


def date_from_ts(ts: int) -> str:
    return datetime.fromtimestamp(max(0, int(ts)), tz=CN_TZ).strftime("%Y-%m-%d")


def _attach_topic_label(row: dict[str, Any]) -> dict[str, Any]:
    from bili_echo.analytics.reports import normalize_topic_name

    row["topic_label"] = normalize_topic_name(
        str(row.get("tname") or ""),
        str(row.get("tag_name") or ""),
        str(row.get("title") or ""),
    )
    return row


class LocalDatabase:
    """线程安全的轻量 SQLite 持久化管理器。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS history_items (
                    item_key TEXT PRIMARY KEY,
                    bvid TEXT DEFAULT '',
                    aid INTEGER DEFAULT 0,
                    cid INTEGER DEFAULT 0,
                    oid INTEGER DEFAULT 0,
                    business TEXT DEFAULT 'archive',
                    title TEXT NOT NULL,
                    author_name TEXT DEFAULT '',
                    author_mid INTEGER DEFAULT 0,
                    tag_name TEXT DEFAULT '',
                    tname TEXT DEFAULT '',
                    cover TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    duration INTEGER DEFAULT 0,
                    progress INTEGER DEFAULT 0,
                    view_at INTEGER NOT NULL,
                    view_date TEXT NOT NULL,
                    watch_status TEXT DEFAULT 'completed',
                    category_type TEXT DEFAULT 'general',
                    estimated_watch_seconds INTEGER DEFAULT 0,
                    watch_count INTEGER DEFAULT 1,
                    device_type TEXT DEFAULT 'unknown',
                    page_num INTEGER DEFAULT 1,
                    total_pages INTEGER DEFAULT 1,
                    part_title TEXT DEFAULT '',
                    is_fav INTEGER DEFAULT 0,
                    is_coin INTEGER DEFAULT 0,
                    is_like INTEGER DEFAULT 0,
                    source TEXT DEFAULT 'bilibili_api',
                    raw_json TEXT DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_history_view_at ON history_items(view_at DESC);
                CREATE INDEX IF NOT EXISTS idx_history_view_date ON history_items(view_date);
                CREATE INDEX IF NOT EXISTS idx_history_category ON history_items(category_type);
                CREATE INDEX IF NOT EXISTS idx_history_status ON history_items(watch_status);

                CREATE TABLE IF NOT EXISTS watch_events (
                    item_key TEXT NOT NULL,
                    view_at INTEGER NOT NULL,
                    view_date TEXT NOT NULL,
                    progress INTEGER DEFAULT 0,
                    device_type TEXT DEFAULT 'unknown',
                    PRIMARY KEY (item_key, view_at)
                );

                CREATE INDEX IF NOT EXISTS idx_events_date ON watch_events(view_date);

                CREATE TABLE IF NOT EXISTS video_contents (
                    item_key TEXT PRIMARY KEY,
                    bvid TEXT DEFAULT '',
                    source_level TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    pages_json TEXT DEFAULT '[]',
                    tags_json TEXT DEFAULT '[]',
                    bili_summary TEXT DEFAULT '',
                    bili_outline_json TEXT DEFAULT '[]',
                    subtitle_excerpt TEXT DEFAULT '',
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_items (
                    item_key TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'inbox',
                    confidence TEXT NOT NULL DEFAULT 'high',
                    source_level TEXT DEFAULT 'L4_META_ONLY',
                    ai_summary TEXT DEFAULT '',
                    takeaways_json TEXT DEFAULT '[]',
                    topic_tags_json TEXT DEFAULT '[]',
                    user_note TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_knowledge_status ON knowledge_items(status);

                CREATE TABLE IF NOT EXISTS daily_reports (
                    report_date TEXT PRIMARY KEY,
                    stats_json TEXT NOT NULL,
                    ai_markdown TEXT DEFAULT '',
                    ai_structured_json TEXT DEFAULT '{}',
                    model_used TEXT DEFAULT '',
                    tokens_used INTEGER DEFAULT 0,
                    generated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    fetched_count INTEGER DEFAULT 0,
                    new_count INTEGER DEFAULT 0,
                    source TEXT DEFAULT 'bilibili_api',
                    message TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS bili_toview (
                    bvid TEXT PRIMARY KEY,
                    aid INTEGER DEFAULT 0,
                    title TEXT NOT NULL,
                    author_name TEXT DEFAULT '',
                    tname TEXT DEFAULT '',
                    cover TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    duration INTEGER DEFAULT 0,
                    progress INTEGER DEFAULT 0,
                    add_at INTEGER DEFAULT 0,
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS bili_fav_folders (
                    folder_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    media_count INTEGER DEFAULT 0,
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS bili_fav_items (
                    folder_id INTEGER NOT NULL,
                    bvid TEXT NOT NULL,
                    title TEXT NOT NULL,
                    author_name TEXT DEFAULT '',
                    author_mid INTEGER DEFAULT 0,
                    tname TEXT DEFAULT '',
                    cover TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    duration INTEGER DEFAULT 0,
                    intro TEXT DEFAULT '',
                    fav_time INTEGER DEFAULT 0,
                    synced_at TEXT NOT NULL,
                    PRIMARY KEY (folder_id, bvid)
                );

                CREATE INDEX IF NOT EXISTS idx_fav_items_folder ON bili_fav_items(folder_id);

                CREATE TABLE IF NOT EXISTS creator_avatars (
                    platform TEXT NOT NULL,
                    author_key TEXT NOT NULL,
                    author_mid INTEGER DEFAULT 0,
                    author_name TEXT DEFAULT '',
                    face_url TEXT DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (platform, author_key)
                );

                CREATE TABLE IF NOT EXISTS popular_videos (
                    bvid TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    author_name TEXT DEFAULT '',
                    tname TEXT DEFAULT '',
                    cover TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    rank_pos INTEGER DEFAULT 0,
                    rcmd_reason TEXT DEFAULT '',
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_action_logs (
                    batch_id TEXT PRIMARY KEY,
                    user_message TEXT NOT NULL,
                    ai_reply TEXT NOT NULL,
                    changes_json TEXT NOT NULL,
                    undone INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    platform TEXT NOT NULL DEFAULT 'all',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    batch_id TEXT NOT NULL DEFAULT '',
                    changes_json TEXT NOT NULL DEFAULT '[]',
                    reflections_json TEXT NOT NULL DEFAULT '[]',
                    undone INTEGER NOT NULL DEFAULT 0,
                    model TEXT NOT NULL DEFAULT '',
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ai_messages_conv ON ai_messages(conversation_id, created_at);
                """
            )
            # 兼容旧库平滑补列
            self._ensure_columns(
                conn,
                "history_items",
                {
                    "platform": "TEXT DEFAULT 'bilibili'",
                    "author_face": "TEXT DEFAULT ''",
                    "device_type": "TEXT DEFAULT 'unknown'",
                    "page_num": "INTEGER DEFAULT 1",
                    "total_pages": "INTEGER DEFAULT 1",
                    "part_title": "TEXT DEFAULT ''",
                },
            )
            self._ensure_columns(
                conn,
                "watch_events",
                {"device_type": "TEXT DEFAULT 'unknown'"},
            )
            conn.execute("UPDATE history_items SET platform = 'bilibili' WHERE platform IS NULL OR platform = ''")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_history_platform ON history_items(platform)")

    @staticmethod
    def _ensure_columns(conn: sqlite3.Connection, table: str, cols: dict[str, str]) -> None:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col, col_def in cols.items():
            if col not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")

    # ---------- 应用状态、协议门禁与 Token 统计 ----------

    def get_state(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_state(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO app_state(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_consent_status(self) -> dict[str, Any]:
        accepted = self.get_state("agreement_accepted", "false") == "true"
        version = self.get_state("agreement_version", "")
        accepted_at = self.get_state("agreement_accepted_at", "")
        return {
            "accepted": accepted and version == AGREEMENT_VERSION,
            "version": version or AGREEMENT_VERSION,
            "required_version": AGREEMENT_VERSION,
            "accepted_at": accepted_at,
        }

    def accept_consent(self) -> dict[str, Any]:
        ts = now_iso()
        self.set_state("agreement_accepted", "true")
        self.set_state("agreement_version", AGREEMENT_VERSION)
        self.set_state("agreement_accepted_at", ts)
        return self.get_consent_status()

    def get_settings(self) -> dict[str, Any]:
        raw = self.get_state("settings_json")
        merged = dict(DEFAULT_SETTINGS)
        if raw:
            try:
                loaded = json.loads(raw)
                if isinstance(loaded, dict):
                    merged.update(loaded)
            except ValueError:
                pass
        return merged

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_settings()
        for k, v in patch.items():
            if k in DEFAULT_SETTINGS:
                current[k] = v
        self.set_state("settings_json", json.dumps(current, ensure_ascii=False))
        return current

    def get_daily_token_usage(self, today: str | None = None) -> int:
        day = today or datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")
        saved_day = self.get_state("token_usage_date", "")
        if saved_day != day:
            return 0
        return int(self.get_state("token_usage_count", "0") or 0)

    def get_total_token_usage(self) -> int:
        return int(self.get_state("token_usage_total", "0") or 0)

    def add_daily_token_usage(self, tokens: int, today: str | None = None) -> int:
        delta = max(0, int(tokens))
        day = today or datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")
        current = self.get_daily_token_usage(day)
        updated = current + delta
        self.set_state("token_usage_date", day)
        self.set_state("token_usage_count", str(updated))
        self.set_state("token_usage_total", str(self.get_total_token_usage() + delta))
        return updated

    # ---------- 历史记录与二刷观看事件 ----------

    def upsert_history_batch(self, items: list[dict[str, Any]]) -> dict[str, int]:
        """批量写入历史记录并维护重复观看计数，返回新增与更新条数。"""
        new_count = 0
        updated_count = 0
        now = now_iso()

        with self.connect() as conn:
            for item in items:
                item_key = str(item["item_key"])
                view_at = int(item["view_at"])
                view_date = str(item.get("view_date") or date_from_ts(view_at))
                progress = int(item.get("progress") or 0)
                device_type = str(item.get("device_type") or "unknown")
                page_num = max(1, int(item.get("page_num") or 1))
                total_pages = max(1, int(item.get("total_pages") or 1))
                part_title = str(item.get("part_title") or "")
                incoming_watch_count = max(1, int(item.get("watch_count") or 1))

                conn.execute(
                    "INSERT OR IGNORE INTO watch_events(item_key, view_at, view_date, progress, device_type) "
                    "VALUES(?, ?, ?, ?, ?)",
                    (item_key, view_at, view_date, progress, device_type),
                )

                existing = conn.execute(
                    "SELECT view_at, watch_count, is_fav, is_coin, is_like, progress, device_type "
                    "FROM history_items WHERE item_key = ?",
                    (item_key,),
                ).fetchone()

                if existing is None:
                    new_count += 1
                    conn.execute(
                        """
                        INSERT INTO history_items(
                            item_key, platform, bvid, aid, cid, oid, business, title, author_name,
                            author_mid, author_face, tag_name, tname, cover, url, duration, progress,
                            view_at, view_date, watch_status, category_type,
                            estimated_watch_seconds, watch_count, device_type,
                            page_num, total_pages, part_title,
                            is_fav, is_coin, is_like, source, raw_json, updated_at
                        ) VALUES (
                            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                        )
                        """,
                        (
                            item_key,
                            str(item.get("platform") or "bilibili"),
                            str(item.get("bvid") or ""),
                            int(item.get("aid") or 0),
                            int(item.get("cid") or 0),
                            int(item.get("oid") or 0),
                            str(item.get("business") or "archive"),
                            str(item.get("title") or "未命名视频"),
                            str(item.get("author_name") or ""),
                            int(item.get("author_mid") or 0),
                            str(item.get("author_face") or ""),
                            str(item.get("tag_name") or ""),
                            str(item.get("tname") or ""),
                            str(item.get("cover") or ""),
                            str(item.get("url") or ""),
                            int(item.get("duration") or 0),
                            progress,
                            view_at,
                            view_date,
                            str(item.get("watch_status") or "completed"),
                            str(item.get("category_type") or "general"),
                            int(item.get("estimated_watch_seconds") or 0),
                            incoming_watch_count,
                            device_type,
                            page_num,
                            total_pages,
                            part_title,
                            int(bool(item.get("is_fav"))),
                            int(bool(item.get("is_coin"))),
                            int(bool(item.get("is_like"))),
                            str(item.get("source") or "bilibili_api"),
                            json.dumps(item.get("raw") or {}, ensure_ascii=False),
                            now,
                        ),
                    )
                else:
                    updated_count += 1
                    event_cnt = conn.execute(
                        "SELECT COUNT(*) AS cnt FROM watch_events WHERE item_key = ?",
                        (item_key,),
                    ).fetchone()["cnt"]
                    watch_count = max(int(event_cnt), int(existing["watch_count"] or 1), incoming_watch_count)
                    newer_or_equal = view_at >= int(existing["view_at"])
                    keep_completed = int(existing["progress"]) == -1 and progress == 0
                    final_progress = -1 if keep_completed else (progress if newer_or_equal else int(existing["progress"]))
                    final_view_at = max(view_at, int(existing["view_at"]))
                    final_view_date = date_from_ts(final_view_at)

                    conn.execute(
                        """
                        UPDATE history_items SET
                            bvid = CASE WHEN ? != '' THEN ? ELSE bvid END,
                            cid = CASE WHEN ? > 0 THEN ? ELSE cid END,
                            title = CASE WHEN ? != '' THEN ? ELSE title END,
                            author_name = CASE WHEN ? != '' THEN ? ELSE author_name END,
                            tag_name = CASE WHEN ? != '' THEN ? ELSE tag_name END,
                            tname = CASE WHEN ? != '' THEN ? ELSE tname END,
                            cover = CASE WHEN ? != '' THEN ? ELSE cover END,
                            duration = CASE WHEN ? > 0 THEN ? ELSE duration END,
                            progress = ?,
                            view_at = ?,
                            view_date = ?,
                            watch_status = CASE WHEN ? THEN ? ELSE watch_status END,
                            category_type = CASE WHEN ? != '' THEN ? ELSE category_type END,
                            estimated_watch_seconds = MAX(estimated_watch_seconds, ?),
                            watch_count = ?,
                            device_type = CASE WHEN ? != 'unknown' THEN ? ELSE device_type END,
                            page_num = MAX(page_num, ?),
                            total_pages = MAX(total_pages, ?),
                            part_title = CASE WHEN ? != '' THEN ? ELSE part_title END,
                            is_fav = MAX(is_fav, ?),
                            is_coin = MAX(is_coin, ?),
                            is_like = MAX(is_like, ?),
                            updated_at = ?
                        WHERE item_key = ?
                        """,
                        (
                            str(item.get("bvid") or ""),
                            str(item.get("bvid") or ""),
                            int(item.get("cid") or 0),
                            int(item.get("cid") or 0),
                            str(item.get("title") or ""),
                            str(item.get("title") or ""),
                            str(item.get("author_name") or ""),
                            str(item.get("author_name") or ""),
                            str(item.get("tag_name") or ""),
                            str(item.get("tag_name") or ""),
                            str(item.get("tname") or ""),
                            str(item.get("tname") or ""),
                            str(item.get("cover") or ""),
                            str(item.get("cover") or ""),
                            int(item.get("duration") or 0),
                            int(item.get("duration") or 0),
                            final_progress,
                            final_view_at,
                            final_view_date,
                            int(newer_or_equal and not keep_completed),
                            str(item.get("watch_status") or "completed"),
                            str(item.get("category_type") or ""),
                            str(item.get("category_type") or ""),
                            int(item.get("estimated_watch_seconds") or 0),
                            watch_count,
                            device_type,
                            device_type,
                            page_num,
                            total_pages,
                            part_title,
                            part_title,
                            int(bool(item.get("is_fav"))),
                            int(bool(item.get("is_coin"))),
                            int(bool(item.get("is_like"))),
                            now,
                            item_key,
                        ),
                    )

        return {"new": new_count, "updated": updated_count}

    def get_latest_view_at(self, platform: str = "bilibili") -> int:
        with self.connect() as conn:
            if platform and platform != "all":
                row = conn.execute(
                    "SELECT MAX(view_at) AS ts FROM history_items WHERE platform = ?", (platform,)
                ).fetchone()
            else:
                row = conn.execute("SELECT MAX(view_at) AS ts FROM history_items").fetchone()
            return int(row["ts"] or 0) if row else 0

    def get_recent_activity_calendar(self, today_str: str, days: int = 91, platform: str = "all") -> list[dict[str, Any]]:
        """返回截至今日（严格不含未来日期）的每日活跃统计，用于 GitHub 贡献格日期选择器。"""
        end_dt = datetime.strptime(today_str, "%Y-%m-%d").date()
        start_dt = end_dt - timedelta(days=max(14, days) - 1)
        start_str = start_dt.strftime("%Y-%m-%d")

        p_clause = " AND platform = ?" if platform and platform != "all" else ""
        params: list[Any] = [start_str, today_str]
        if p_clause:
            params.append(platform)

        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT view_date,
                       COUNT(*) AS count,
                       ROUND(SUM(estimated_watch_seconds) / 60.0, 1) AS minutes,
                       ROUND(SUM(CASE WHEN category_type = 'learning' THEN estimated_watch_seconds ELSE 0 END) / 60.0, 1) AS learning_minutes
                FROM history_items
                WHERE view_date >= ? AND view_date <= ? {p_clause}
                GROUP BY view_date
                ORDER BY view_date ASC
                """,
                params,
            ).fetchall()

        by_date = {
            str(r["view_date"]): {
                "count": int(r["count"] or 0),
                "minutes": float(r["minutes"] or 0.0),
                "learning_minutes": float(r["learning_minutes"] or 0.0),
            }
            for r in rows
        }

        out: list[dict[str, Any]] = []
        cur = start_dt
        while cur <= end_dt:
            key = cur.strftime("%Y-%m-%d")
            info = by_date.get(key, {"count": 0, "minutes": 0.0, "learning_minutes": 0.0})
            out.append(
                {
                    "date": key,
                    "weekday": cur.weekday(),
                    "count": info["count"],
                    "minutes": info["minutes"],
                    "learning_minutes": info["learning_minutes"],
                }
            )
            cur += timedelta(days=1)
        return out

    def get_history_by_date(self, target_date: str, platform: str = "all") -> list[dict[str, Any]]:
        p_clause = " AND h.platform = ?" if platform and platform != "all" else ""
        params: list[Any] = [target_date, target_date]
        if p_clause:
            params.append(platform)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT h.*, k.status AS knowledge_status, k.ai_summary AS knowledge_summary,
                       k.takeaways_json, k.user_note, c.source_level AS content_source_level,
                       c.bili_summary, c.subtitle_excerpt, c.description AS content_desc
                FROM history_items h
                LEFT JOIN knowledge_items k ON h.item_key = k.item_key
                LEFT JOIN video_contents c ON h.item_key = c.item_key
                WHERE (h.view_date = ?
                   OR h.item_key IN (SELECT item_key FROM watch_events WHERE view_date = ?))
                  {p_clause}
                ORDER BY h.view_at DESC
                """,
                params,
            ).fetchall()
            return [_attach_topic_label(dict(r)) for r in rows]

    def get_recent_items_for_ai(self, limit: int = 45, platform: str = "all") -> list[dict[str, Any]]:
        p_clause = "WHERE h.platform = ?" if platform and platform != "all" else ""
        params: list[Any] = [platform, limit] if p_clause else [limit]
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT h.item_key, h.platform, h.bvid, h.title, h.author_name, h.tname, h.tag_name,
                       h.duration, h.progress, h.view_date, h.watch_status, h.watch_count,
                       h.category_type, h.device_type,
                       k.status AS knowledge_status, k.ai_summary AS knowledge_summary,
                       k.user_note, c.bili_summary, c.subtitle_excerpt, c.description AS content_desc
                FROM history_items h
                LEFT JOIN knowledge_items k ON h.item_key = k.item_key
                LEFT JOIN video_contents c ON h.item_key = c.item_key
                {p_clause}
                ORDER BY h.view_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [_attach_topic_label(dict(r)) for r in rows]

    def get_daily_summary_for_ai(self, days: int = 14, platform: str = "all") -> list[dict[str, Any]]:
        today_str = datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")
        start_str = (datetime.now(tz=CN_TZ).date() - timedelta(days=max(1, days) - 1)).strftime("%Y-%m-%d")
        p_clause = " AND platform = ?" if platform and platform != "all" else ""
        params: list[Any] = [start_str, today_str]
        if p_clause:
            params.append(platform)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT view_date,
                       COUNT(*) AS total,
                       ROUND(COALESCE(SUM(estimated_watch_seconds), 0) / 60.0, 1) AS minutes,
                       SUM(CASE WHEN category_type = 'learning' THEN 1 ELSE 0 END) AS learning,
                       SUM(CASE WHEN category_type = 'entertainment' THEN 1 ELSE 0 END) AS entertainment,
                       SUM(CASE WHEN watch_status = 'completed' THEN 1 ELSE 0 END) AS completed,
                       SUM(CASE WHEN watch_status = 'viewed' THEN 1 ELSE 0 END) AS viewed,
                       SUM(CASE WHEN watch_status IN ('in_progress', 'suspected_reset') THEN 1 ELSE 0 END) AS in_progress
                FROM history_items
                WHERE view_date >= ? AND view_date <= ? {p_clause}
                GROUP BY view_date
                ORDER BY view_date DESC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_items_for_dates_ai(self, dates: list[str], limit: int = 40, platform: str = "all") -> list[dict[str, Any]]:
        clean_dates = [d for d in dates if d]
        if not clean_dates:
            return []
        placeholders = ",".join("?" for _ in clean_dates)
        p_clause = " AND h.platform = ?" if platform and platform != "all" else ""
        params: list[Any] = [*clean_dates]
        if p_clause:
            params.append(platform)
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT h.item_key, h.platform, h.bvid, h.title, h.author_name, h.tname, h.tag_name,
                       h.duration, h.progress, h.view_date, h.watch_status, h.watch_count,
                       h.category_type, h.device_type,
                       k.status AS knowledge_status, k.ai_summary AS knowledge_summary,
                       k.user_note, c.bili_summary, c.subtitle_excerpt, c.description AS content_desc
                FROM history_items h
                LEFT JOIN knowledge_items k ON h.item_key = k.item_key
                LEFT JOIN video_contents c ON h.item_key = c.item_key
                WHERE h.view_date IN ({placeholders}) {p_clause}
                ORDER BY h.view_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [_attach_topic_label(dict(r)) for r in rows]

    def get_recent_user_notes_for_ai(self, limit: int = 20, platform: str = "all") -> list[dict[str, Any]]:
        p_clause = " AND h.platform = ?" if platform and platform != "all" else ""
        params: list[Any] = [platform, limit] if p_clause else [limit]
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT k.item_key, h.title, h.platform, k.status, k.user_note, h.view_date
                FROM knowledge_items k
                JOIN history_items h ON k.item_key = h.item_key
                WHERE TRIM(COALESCE(k.user_note, '')) != '' {p_clause}
                ORDER BY k.updated_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def search_history(
        self,
        query: str = "",
        category: str = "",
        watch_status: str = "",
        date_from: str = "",
        date_to: str = "",
        platform: str = "all",
        limit: int = 80,
        offset: int = 0,
    ) -> dict[str, Any]:
        clauses = ["1=1"]
        params: list[Any] = []
        if platform and platform != "all":
            clauses.append("h.platform = ?")
            params.append(platform)
        if query.strip():
            like = f"%{query.strip()}%"
            clauses.append(
                "(h.title LIKE ? OR h.author_name LIKE ? OR h.tag_name LIKE ? OR h.tname LIKE ? "
                "OR COALESCE(k.ai_summary, '') LIKE ? OR COALESCE(k.user_note, '') LIKE ? "
                "OR COALESCE(c.bili_summary, '') LIKE ? OR COALESCE(c.description, '') LIKE ?)"
            )
            params.extend([like] * 8)
        if category:
            clauses.append("h.category_type = ?")
            params.append(category)
        if watch_status:
            clauses.append("h.watch_status = ?")
            params.append(watch_status)
        if date_from:
            clauses.append("h.view_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("h.view_date <= ?")
            params.append(date_to)

        where_sql = " AND ".join(clauses)
        with self.connect() as conn:
            total = conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                FROM history_items h
                LEFT JOIN knowledge_items k ON h.item_key = k.item_key
                LEFT JOIN video_contents c ON h.item_key = c.item_key
                WHERE {where_sql}
                """,
                params,
            ).fetchone()["cnt"]
            rows = conn.execute(
                f"""
                SELECT h.*, k.status AS knowledge_status, k.ai_summary AS knowledge_summary,
                       k.takeaways_json, k.user_note, c.source_level AS content_source_level
                FROM history_items h
                LEFT JOIN knowledge_items k ON h.item_key = k.item_key
                LEFT JOIN video_contents c ON h.item_key = c.item_key
                WHERE {where_sql}
                ORDER BY h.view_at DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return {"total": int(total), "items": [_attach_topic_label(dict(r)) for r in rows]}

    def get_item(self, item_key: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT h.*, k.status AS knowledge_status, k.ai_summary AS knowledge_summary,
                       k.takeaways_json, k.topic_tags_json, k.user_note,
                       c.source_level AS content_source_level, c.description AS content_desc,
                       c.bili_summary, c.subtitle_excerpt, c.pages_json
                FROM history_items h
                LEFT JOIN knowledge_items k ON h.item_key = k.item_key
                LEFT JOIN video_contents c ON h.item_key = c.item_key
                WHERE h.item_key = ?
                """,
                (item_key,),
            ).fetchone()
            return dict(row) if row else None

    def get_all_history_for_year(self, year: int, platform: str = "all") -> list[dict[str, Any]]:
        prefix = f"{year:04d}-%"
        with self.connect() as conn:
            if platform and platform != "all":
                rows = conn.execute(
                    "SELECT * FROM history_items WHERE view_date LIKE ? AND platform = ? ORDER BY view_at DESC",
                    (prefix, platform),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM history_items WHERE view_date LIKE ? ORDER BY view_at DESC",
                    (prefix,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_all_history(self, platform: str = "all") -> list[dict[str, Any]]:
        with self.connect() as conn:
            if platform and platform != "all":
                rows = conn.execute(
                    "SELECT * FROM history_items WHERE platform = ? ORDER BY view_at DESC", (platform,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM history_items ORDER BY view_at DESC").fetchall()
            return [dict(r) for r in rows]

    def update_history_overrides(
        self,
        item_key: str,
        *,
        category_type: str | None = None,
        watch_status: str | None = None,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE history_items SET category_type = COALESCE(?, category_type), "
                "watch_status = COALESCE(?, watch_status), updated_at = ? WHERE item_key = ?",
                (category_type, watch_status, now_iso(), item_key),
            )

    def update_item_interaction(self, item_key: str, is_fav: bool, is_coin: bool, is_like: bool) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE history_items SET is_fav = MAX(is_fav, ?), is_coin = MAX(is_coin, ?), "
                "is_like = MAX(is_like, ?), updated_at = ? WHERE item_key = ?",
                (int(is_fav), int(is_coin), int(is_like), now_iso(), item_key),
            )

    # ---------- 稍后再看与收藏夹同步 ----------

    def replace_toview(self, items: list[dict[str, Any]]) -> int:
        now = now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM bili_toview")
            for it in items:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO bili_toview(
                        bvid, aid, title, author_name, tname, cover, url, duration, progress, add_at, synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(it["bvid"]),
                        int(it.get("aid") or 0),
                        str(it.get("title") or "未命名视频"),
                        str(it.get("author_name") or ""),
                        str(it.get("tname") or ""),
                        str(it.get("cover") or ""),
                        str(it.get("url") or ""),
                        int(it.get("duration") or 0),
                        int(it.get("progress") or 0),
                        int(it.get("add_at") or 0),
                        now,
                    ),
                )
        return len(items)

    def list_toview(self, limit: int = 40) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM bili_toview ORDER BY add_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def replace_fav_folders(self, folders: list[dict[str, Any]]) -> int:
        now = now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM bili_fav_folders")
            for f in folders:
                conn.execute(
                    "INSERT OR REPLACE INTO bili_fav_folders(folder_id, title, media_count, synced_at) VALUES (?, ?, ?, ?)",
                    (int(f["id"]), str(f["title"]), int(f.get("media_count") or 0), now),
                )
        return len(folders)

    def list_fav_folders(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM bili_fav_folders ORDER BY media_count DESC").fetchall()
            return [dict(r) for r in rows]

    def replace_fav_items(self, items: list[dict[str, Any]]) -> int:
        now = now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM bili_fav_items")
            for it in items:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO bili_fav_items(
                        folder_id, bvid, title, author_name, author_mid, tname, cover, url,
                        duration, intro, fav_time, synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(it["folder_id"]),
                        str(it["bvid"]),
                        str(it.get("title") or "未命名视频"),
                        str(it.get("author_name") or ""),
                        int(it.get("author_mid") or 0),
                        str(it.get("tname") or ""),
                        str(it.get("cover") or ""),
                        str(it.get("url") or ""),
                        int(it.get("duration") or 0),
                        str(it.get("intro") or ""),
                        int(it.get("fav_time") or 0),
                        now,
                    ),
                )
        return len(items)

    def list_fav_items(self, folder_id: int | None = None, query: str = "", limit: int = 160) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if folder_id is not None and folder_id > 0:
            clauses.append("fi.folder_id = ?")
            params.append(folder_id)
        if query.strip():
            like = f"%{query.strip()}%"
            clauses.append("(fi.title LIKE ? OR fi.author_name LIKE ? OR fi.tname LIKE ? OR fi.intro LIKE ?)")
            params.extend([like] * 4)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT fi.*, f.title AS folder_title
                FROM bili_fav_items fi
                LEFT JOIN bili_fav_folders f ON fi.folder_id = f.folder_id
                WHERE {' AND '.join(clauses)}
                ORDER BY fi.fav_time DESC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
            return [dict(r) for r in rows]

    def save_creator_avatars(self, entries: list[dict[str, Any]]) -> None:
        now = now_iso()
        with self.connect() as conn:
            for e in entries:
                face = str(e.get("face_url") or "").strip()
                if not face:
                    continue
                platform = str(e.get("platform") or "bilibili")
                key = str(e.get("author_key") or e.get("author_mid") or e.get("author_name") or "").strip()
                if not key:
                    continue
                conn.execute(
                    """
                    INSERT OR REPLACE INTO creator_avatars(platform, author_key, author_mid, author_name, face_url, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (platform, key, int(e.get("author_mid") or 0), str(e.get("author_name") or ""), face, now),
                )
                if e.get("author_mid"):
                    conn.execute(
                        "UPDATE history_items SET author_face = ? WHERE author_mid = ? AND platform = ?",
                        (face, int(e["author_mid"]), platform),
                    )

    def get_creator_avatars(self, platform: str = "all") -> dict[str, str]:
        with self.connect() as conn:
            if platform and platform != "all":
                rows = conn.execute(
                    "SELECT author_key, author_name, author_mid, face_url FROM creator_avatars WHERE platform = ?",
                    (platform,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT author_key, author_name, author_mid, face_url FROM creator_avatars").fetchall()
        out: dict[str, str] = {}
        for r in rows:
            face = str(r["face_url"] or "")
            if not face:
                continue
            if r["author_key"]:
                out[str(r["author_key"])] = face
            if r["author_name"]:
                out[str(r["author_name"])] = face
            if r["author_mid"]:
                out[str(r["author_mid"])] = face
        return out

    def replace_popular_videos(self, items: list[dict[str, Any]]) -> int:
        now = now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM popular_videos")
            for idx, it in enumerate(items, 1):
                bvid = str(it.get("bvid") or "").strip()
                if not bvid:
                    continue
                conn.execute(
                    """
                    INSERT OR REPLACE INTO popular_videos(
                        bvid, title, author_name, tname, cover, url, rank_pos, rcmd_reason, synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bvid,
                        str(it.get("title") or ""),
                        str(it.get("author_name") or ""),
                        str(it.get("tname") or ""),
                        str(it.get("cover") or ""),
                        str(it.get("url") or f"https://www.bilibili.com/video/{bvid}"),
                        int(it.get("rank_pos") or idx),
                        str(it.get("rcmd_reason") or ""),
                        now,
                    ),
                )
        return len(items)

    def list_popular_videos(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM popular_videos ORDER BY rank_pos ASC").fetchall()
            return [dict(r) for r in rows]

    # ---------- 视频深度内容缓存 ----------

    def save_video_content(self, content: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO video_contents(
                    item_key, bvid, source_level, description, pages_json, tags_json,
                    bili_summary, bili_outline_json, subtitle_excerpt, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_key) DO UPDATE SET
                    source_level = excluded.source_level,
                    description = excluded.description,
                    pages_json = excluded.pages_json,
                    tags_json = excluded.tags_json,
                    bili_summary = excluded.bili_summary,
                    bili_outline_json = excluded.bili_outline_json,
                    subtitle_excerpt = excluded.subtitle_excerpt,
                    fetched_at = excluded.fetched_at
                """,
                (
                    str(content["item_key"]),
                    str(content.get("bvid") or ""),
                    str(content.get("source_level") or "L4_META_ONLY"),
                    str(content.get("description") or ""),
                    json.dumps(content.get("pages") or [], ensure_ascii=False),
                    json.dumps(content.get("tags") or [], ensure_ascii=False),
                    str(content.get("bili_summary") or ""),
                    json.dumps(content.get("bili_outline") or [], ensure_ascii=False),
                    str(content.get("subtitle_excerpt") or ""),
                    now_iso(),
                ),
            )

    def get_video_content(self, item_key: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM video_contents WHERE item_key = ?", (item_key,)).fetchone()
            return dict(row) if row else None

    # ---------- 知识收件箱（Inbox）与 AI 自动标注撤销 ----------

    def get_raw_knowledge_item(self, item_key: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM knowledge_items WHERE item_key = ?", (item_key,)).fetchone()
            return dict(row) if row else None

    def upsert_knowledge_item(
        self,
        item_key: str,
        *,
        status: str | None = None,
        confidence: str | None = None,
        source_level: str | None = None,
        ai_summary: str | None = None,
        takeaways: list[str] | None = None,
        topic_tags: list[str] | None = None,
        user_note: str | None = None,
    ) -> dict[str, Any]:
        now = now_iso()
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM knowledge_items WHERE item_key = ?", (item_key,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO knowledge_items(
                        item_key, status, confidence, source_level, ai_summary,
                        takeaways_json, topic_tags_json, user_note, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item_key,
                        status or "inbox",
                        confidence or "high",
                        source_level or "L4_META_ONLY",
                        ai_summary or "",
                        json.dumps(takeaways or [], ensure_ascii=False),
                        json.dumps(topic_tags or [], ensure_ascii=False),
                        user_note or "",
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE knowledge_items SET
                        status = COALESCE(?, status),
                        confidence = COALESCE(?, confidence),
                        source_level = COALESCE(?, source_level),
                        ai_summary = COALESCE(?, ai_summary),
                        takeaways_json = COALESCE(?, takeaways_json),
                        topic_tags_json = COALESCE(?, topic_tags_json),
                        user_note = COALESCE(?, user_note),
                        updated_at = ?
                    WHERE item_key = ?
                    """,
                    (
                        status,
                        confidence,
                        source_level,
                        ai_summary,
                        json.dumps(takeaways, ensure_ascii=False) if takeaways is not None else None,
                        json.dumps(topic_tags, ensure_ascii=False) if topic_tags is not None else None,
                        user_note,
                        now,
                        item_key,
                    ),
                )
            row = conn.execute(
                """
                SELECT k.*, h.platform, h.title, h.author_name, h.tag_name, h.tname, h.url, h.cover,
                       h.duration, h.progress, h.view_at, h.view_date, h.watch_status,
                       h.watch_count, h.device_type, h.category_type, h.is_fav, h.is_coin
                FROM knowledge_items k
                JOIN history_items h ON k.item_key = h.item_key
                WHERE k.item_key = ?
                """,
                (item_key,),
            ).fetchone()
            if not row:
                return {"item_key": item_key}
            d = dict(row)
            d["takeaways"] = json.loads(d.get("takeaways_json") or "[]")
            d["topic_tags"] = json.loads(d.get("topic_tags_json") or "[]")
            return _attach_topic_label(d)

    def list_knowledge_items(self, status: str = "", limit: int = 100, platform: str = "all") -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if status == "active":
            clauses.append("k.status != 'dismissed'")
        elif status and status != "all":
            clauses.append("k.status = ?")
            params.append(status)
        if platform and platform != "all":
            clauses.append("h.platform = ?")
            params.append(platform)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT k.*, h.platform, h.title, h.author_name, h.tag_name, h.tname, h.url,
                       h.cover, h.duration, h.progress, h.view_at, h.view_date,
                       h.watch_status, h.watch_count, h.device_type, h.category_type, h.is_fav, h.is_coin
                FROM knowledge_items k
                JOIN history_items h ON k.item_key = h.item_key
                WHERE {' AND '.join(clauses)}
                ORDER BY h.view_at DESC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["takeaways"] = json.loads(d.pop("takeaways_json") or "[]")
                d["topic_tags"] = json.loads(d.pop("topic_tags_json") or "[]")
                out.append(_attach_topic_label(d))
            return out

    def save_ai_action_log(
        self,
        batch_id: str,
        user_message: str,
        ai_reply: str,
        changes: list[dict[str, Any]],
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_action_logs(batch_id, user_message, ai_reply, changes_json, undone, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (batch_id, user_message, ai_reply, json.dumps(changes, ensure_ascii=False), now_iso()),
            )

    def undo_ai_action_batch(self, batch_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM ai_action_logs WHERE batch_id = ?", (batch_id,)).fetchone()
            if not row:
                raise ValueError("未找到对应的 AI 操作记录")
            if int(row["undone"]) == 1:
                return {"batch_id": batch_id, "restored": 0, "message": "该批次操作已经撤销"}

            changes = json.loads(row["changes_json"] or "[]")
            restored = 0
            for ch in changes:
                item_key = str(ch["item_key"])
                prev = ch.get("previous")
                if prev is None:
                    conn.execute("DELETE FROM knowledge_items WHERE item_key = ?", (item_key,))
                else:
                    conn.execute(
                        "UPDATE knowledge_items SET status = ?, user_note = ?, updated_at = ? WHERE item_key = ?",
                        (str(prev.get("status") or "inbox"), str(prev.get("user_note") or ""), now_iso(), item_key),
                    )
                prev_hist = ch.get("previous_history")
                if isinstance(prev_hist, dict):
                    conn.execute(
                        "UPDATE history_items SET category_type = ?, watch_status = ?, updated_at = ? WHERE item_key = ?",
                        (
                            str(prev_hist.get("category_type") or "general"),
                            str(prev_hist.get("watch_status") or "completed"),
                            now_iso(),
                            item_key,
                        ),
                    )
                restored += 1

            conn.execute("UPDATE ai_action_logs SET undone = 1 WHERE batch_id = ?", (batch_id,))
        return {"batch_id": batch_id, "restored": restored, "message": f"已撤销 {restored} 条 AI 自动标注"}

    # ---------- AI 对话会话持久化 ----------

    def create_ai_conversation(self, title: str = "新对话", platform: str = "all") -> dict[str, Any]:
        cid = uuid.uuid4().hex[:12]
        now = now_iso()
        clean_title = (title or "新对话").strip()[:48] or "新对话"
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO ai_conversations(id, title, platform, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (cid, clean_title, platform or "all", now, now),
            )
        return {"id": cid, "title": clean_title, "platform": platform or "all", "created_at": now, "updated_at": now}

    def list_ai_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.id) AS message_count
                FROM ai_conversations c
                LEFT JOIN ai_messages m ON c.id = m.conversation_id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_ai_conversation(self, conv_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            conv = conn.execute("SELECT * FROM ai_conversations WHERE id = ?", (conv_id,)).fetchone()
            if not conv:
                return None
            msgs = conn.execute(
                "SELECT * FROM ai_messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
                (conv_id,),
            ).fetchall()
            out_msgs = []
            for m in msgs:
                d = dict(m)
                d["changes"] = json.loads(d.pop("changes_json") or "[]")
                d["reflections"] = json.loads(d.pop("reflections_json") or "[]")
                d["undone"] = bool(d.get("undone"))
                out_msgs.append(d)
            res = dict(conv)
            res["messages"] = out_msgs
            return res

    def append_ai_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        batch_id: str = "",
        changes: list[dict[str, Any]] | None = None,
        reflections: list[dict[str, Any]] | None = None,
        model: str = "",
        tokens_used: int = 0,
    ) -> dict[str, Any]:
        mid = uuid.uuid4().hex[:14]
        now = now_iso()
        with self.connect() as conn:
            conv = conn.execute("SELECT id, title FROM ai_conversations WHERE id = ?", (conversation_id,)).fetchone()
            if conv is None:
                title_init = content.strip()[:28] if role == "user" else "新对话"
                conn.execute(
                    "INSERT INTO ai_conversations(id, title, platform, created_at, updated_at) VALUES (?, ?, 'all', ?, ?)",
                    (conversation_id, title_init or "新对话", now, now),
                )
            elif role == "user" and str(conv["title"]) in {"", "新对话"}:
                conn.execute(
                    "UPDATE ai_conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (content.strip()[:28] or "新对话", now, conversation_id),
                )
            else:
                conn.execute("UPDATE ai_conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))

            conn.execute(
                """
                INSERT INTO ai_messages(
                    id, conversation_id, role, content, batch_id, changes_json,
                    reflections_json, undone, model, tokens_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    mid,
                    conversation_id,
                    role,
                    content,
                    batch_id,
                    json.dumps(changes or [], ensure_ascii=False),
                    json.dumps(reflections or [], ensure_ascii=False),
                    model,
                    int(tokens_used or 0),
                    now,
                ),
            )
        return {"id": mid, "conversation_id": conversation_id, "role": role, "content": content, "created_at": now}

    def mark_ai_message_undone(self, batch_id: str) -> None:
        if not batch_id:
            return
        with self.connect() as conn:
            conn.execute("UPDATE ai_messages SET undone = 1 WHERE batch_id = ?", (batch_id,))

    def delete_ai_conversation(self, conv_id: str) -> bool:
        with self.connect() as conn:
            conn.execute("DELETE FROM ai_messages WHERE conversation_id = ?", (conv_id,))
            cur = conn.execute("DELETE FROM ai_conversations WHERE id = ?", (conv_id,))
            return int(cur.rowcount or 0) > 0

    # ---------- 日报与同步记录 ----------

    def save_daily_report(
        self,
        report_date: str,
        stats: dict[str, Any],
        ai_markdown: str,
        ai_structured: dict[str, Any],
        model_used: str,
        tokens_used: int,
    ) -> dict[str, Any]:
        now = now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_reports(
                    report_date, stats_json, ai_markdown, ai_structured_json,
                    model_used, tokens_used, generated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(report_date) DO UPDATE SET
                    stats_json = excluded.stats_json,
                    ai_markdown = excluded.ai_markdown,
                    ai_structured_json = excluded.ai_structured_json,
                    model_used = excluded.model_used,
                    tokens_used = excluded.tokens_used,
                    generated_at = excluded.generated_at
                """,
                (
                    report_date,
                    json.dumps(stats, ensure_ascii=False),
                    ai_markdown,
                    json.dumps(ai_structured, ensure_ascii=False),
                    model_used,
                    int(tokens_used),
                    now,
                ),
            )
        return self.get_daily_report(report_date) or {}

    def get_daily_report(self, report_date: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM daily_reports WHERE report_date = ?", (report_date,)).fetchone()
            if not row:
                return None
            return {
                "report_date": row["report_date"],
                "stats": json.loads(row["stats_json"] or "{}"),
                "ai_markdown": row["ai_markdown"],
                "ai_structured": json.loads(row["ai_structured_json"] or "{}"),
                "model_used": row["model_used"],
                "tokens_used": int(row["tokens_used"] or 0),
                "generated_at": row["generated_at"],
            }

    def list_daily_report_dates(self, limit: int = 60) -> list[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT report_date FROM daily_reports ORDER BY report_date DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [str(r["report_date"]) for r in rows]

    def record_sync_run(
        self,
        started_at: str,
        status: str,
        fetched_count: int,
        new_count: int,
        source: str,
        message: str,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_runs(started_at, finished_at, status, fetched_count, new_count, source, message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (started_at, now_iso(), status, fetched_count, new_count, source, message),
            )

    def list_sync_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def get_overview_counts(self, platform: str = "all") -> dict[str, Any]:
        p_where = "WHERE platform = ?" if platform and platform != "all" else ""
        p_and = "AND platform = ?" if platform and platform != "all" else ""
        p_args: tuple[Any, ...] = (platform,) if platform and platform != "all" else ()
        with self.connect() as conn:
            total_items = conn.execute(f"SELECT COUNT(*) AS c FROM history_items {p_where}", p_args).fetchone()["c"]
            total_watch_sum = conn.execute(f"SELECT COALESCE(SUM(watch_count), 0) AS s FROM history_items {p_where}", p_args).fetchone()["s"]
            rewatch_items = conn.execute(f"SELECT COUNT(*) AS c FROM history_items WHERE watch_count > 1 {p_and}", p_args).fetchone()["c"]
            total_days = conn.execute(f"SELECT COUNT(DISTINCT view_date) AS c FROM history_items {p_where}", p_args).fetchone()["c"]
            total_hours = conn.execute(f"SELECT COALESCE(SUM(estimated_watch_seconds), 0) AS s FROM history_items {p_where}", p_args).fetchone()["s"]
            toview_count = conn.execute("SELECT COUNT(*) AS c FROM bili_toview").fetchone()["c"]
            fav_total = conn.execute("SELECT COALESCE(SUM(media_count), 0) AS s FROM bili_fav_folders").fetchone()["s"]
            if platform and platform != "all":
                inbox_counts = conn.execute(
                    "SELECT k.status, COUNT(*) AS c FROM knowledge_items k JOIN history_items h ON k.item_key = h.item_key WHERE h.platform = ? GROUP BY k.status",
                    (platform,),
                ).fetchall()
            else:
                inbox_counts = conn.execute("SELECT status, COUNT(*) AS c FROM knowledge_items GROUP BY status").fetchall()
            dev_rows = conn.execute(f"SELECT device_type, COUNT(*) AS c FROM history_items {p_where} GROUP BY device_type", p_args).fetchall()
            plat_rows = conn.execute("SELECT platform, COUNT(*) AS c FROM history_items GROUP BY platform").fetchall()
            years = conn.execute(
                f"SELECT DISTINCT substr(view_date, 1, 4) AS y FROM history_items {p_where} ORDER BY y DESC", p_args
            ).fetchall()
        kb = {str(r["status"]): int(r["c"]) for r in inbox_counts}
        devices = {str(r["device_type"] or "unknown"): int(r["c"]) for r in dev_rows}
        platforms = {str(r["platform"] or "bilibili"): int(r["c"]) for r in plat_rows}
        return {
            "total_items": int(total_items),
            "total_events": int(total_watch_sum),
            "rewatch_items": int(rewatch_items),
            "total_days": int(total_days),
            "total_hours": round(float(total_hours) / 3600, 1),
            "toview_count": int(toview_count),
            "fav_total": int(fav_total),
            "device_counts": devices,
            "platform_counts": platforms,
            "knowledge_counts": {
                "inbox": kb.get("inbox", 0),
                "mastered": kb.get("mastered", 0),
                "review": kb.get("review", 0),
                "dismissed": kb.get("dismissed", 0),
            },
            "available_years": [int(r["y"]) for r in years if r["y"] and str(r["y"]).isdigit()],
        }

    def export_full_snapshot(self) -> dict[str, Any]:
        with self.connect() as conn:
            history = [dict(r) for r in conn.execute("SELECT * FROM history_items ORDER BY view_at DESC").fetchall()]
            knowledge = [dict(r) for r in conn.execute("SELECT * FROM knowledge_items ORDER BY updated_at DESC").fetchall()]
            reports = [dict(r) for r in conn.execute("SELECT * FROM daily_reports ORDER BY report_date DESC").fetchall()]
            toview = [dict(r) for r in conn.execute("SELECT * FROM bili_toview ORDER BY add_at DESC").fetchall()]
        return {
            "exported_at": now_iso(),
            "schema": "bili-echo-v2",
            "history": history,
            "knowledge_items": knowledge,
            "daily_reports": reports,
            "toview": toview,
        }

    def purge_dirty_douyin(self) -> int:
        """清理早期浏览器标题抓取产生的无标题/通用标题抖音脏记录，保留真实记录。"""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT item_key FROM history_items
                WHERE platform = 'douyin' AND (
                    source = 'douyin_browser_sync'
                    OR title IN ('发现更多精彩视频', '抖音-记录美好生活', '抖音网页版', '抖音')
                )
                """
            ).fetchall()
            keys = [str(r["item_key"]) for r in rows]
            if not keys:
                return 0
            placeholders = ",".join("?" for _ in keys)
            conn.execute(f"DELETE FROM watch_events WHERE item_key IN ({placeholders})", keys)
            conn.execute(f"DELETE FROM knowledge_items WHERE item_key IN ({placeholders})", keys)
            conn.execute(f"DELETE FROM video_contents WHERE item_key IN ({placeholders})", keys)
            cur = conn.execute(f"DELETE FROM history_items WHERE item_key IN ({placeholders})", keys)
            return int(cur.rowcount or 0)

    def destroy_all_data(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                DELETE FROM history_items;
                DELETE FROM watch_events;
                DELETE FROM video_contents;
                DELETE FROM knowledge_items;
                DELETE FROM daily_reports;
                DELETE FROM sync_runs;
                DELETE FROM bili_toview;
                DELETE FROM bili_fav_folders;
                DELETE FROM bili_fav_items;
                DELETE FROM creator_avatars;
                DELETE FROM popular_videos;
                DELETE FROM ai_action_logs;
                DELETE FROM ai_messages;
                DELETE FROM ai_conversations;
                DELETE FROM app_state;
                """
            )

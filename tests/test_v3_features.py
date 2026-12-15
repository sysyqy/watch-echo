"""V3 核心能力自动化测试：多平台分桶隔离（B站/抖音/油管）、AI 权限改分类与撤销、Markdown 导出、自定义备份与防 401 直测。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from bili_echo.api.app import create_app
from bili_echo.paths import resolve_paths


def test_v3_multi_platform_isolation_and_combined_annual(tmp_path: Path) -> None:
    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    client = TestClient(app)

    client.post("/api/consent/accept", json={"accepted": True})
    client.post("/api/demo/seed")

    # 导入油管 Google Takeout JSON
    yt_payload = json.dumps(
        [
            {
                "title": "Watched Deep Learning Fundamentals",
                "titleUrl": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "subtitles": [{"name": "3Blue1Brown"}],
                "time": "2026-12-12T08:30:00Z",
            }
        ],
        ensure_ascii=False,
    )
    r_yt = client.post(
        "/api/sync/import-file",
        data={"platform": "youtube"},
        files={"file": ("watch-history.json", yt_payload.encode("utf-8"), "application/json")},
    )
    assert r_yt.status_code == 200
    assert r_yt.json()["new"] == 1

    # 导入抖音 JSON
    dy_payload = json.dumps(
        [
            {
                "aweme_id": "7412345678901234567",
                "desc": "一分钟看懂 Python 异步原理教程",
                "author": {"nickname": "技术小哥"},
                "duration": 62000,
                "watch_time": "2026-12-12 10:15:00",
            }
        ],
        ensure_ascii=False,
    )
    r_dy = client.post(
        "/api/sync/import-file",
        data={"platform": "douyin"},
        files={"file": ("douyin.json", dy_payload.encode("utf-8"), "application/json")},
    )
    assert r_dy.status_code == 200
    assert r_dy.json()["new"] == 1

    # 严格平台分桶验证：油管视图仅见油管、抖音视图仅见抖音、全部视图合并呈现
    yt_annual = client.get("/api/annual/2026?platform=youtube&fetch_avatars=false").json()
    dy_annual = client.get("/api/annual/2026?platform=douyin&fetch_avatars=false").json()
    all_annual = client.get("/api/annual/2026?platform=all&fetch_avatars=false").json()

    assert yt_annual["summary"]["total_videos"] == 1
    assert dy_annual["summary"]["total_videos"] == 1
    assert all_annual["summary"]["total_videos"] > 2
    assert len(all_annual["platform_breakdown"]) == 3


def test_v3_ai_override_permissions_undo_backup_and_md_export(tmp_path: Path) -> None:
    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    service = app.state.service
    client = TestClient(app)

    client.post("/api/consent/accept", json={"accepted": True})
    client.post("/api/demo/seed")

    # 1. 未填 API Key 时直测必须给出友好提示而非发送 ollama 令牌
    test_empty = client.post("/api/ai/test", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"})
    assert test_empty.status_code == 400
    assert "API Key" in test_empty.json()["detail"]

    # 2. 验证 AI 修改分类 + 观看状态 + 笔记 + 分类反思 JSON + 一键撤销完整回滚
    raw = json.dumps(
        {
            "reply": "已帮你把该视频改为娱乐分类，并存下今日反思。",
            "actions": [
                {
                    "item_key": "BV1DemoLearn01",
                    "status": "review",
                    "category_type": "entertainment",
                    "watch_status": "in_progress",
                    "user_note": "其实还没看完",
                    "reason": "用户说明没看完",
                }
            ],
            "reflections": [
                {"category": "reflection", "title": "今日自省", "content": "少刷碎片短视频，多看完整长视频。"}
            ],
        },
        ensure_ascii=False,
    )
    parsed = service.ai_client.parse_chat_review_output(raw, {"BV1DemoLearn01"})
    batch_id, applied = service.apply_ai_review_actions("没看完", parsed["reply"], parsed["actions"])
    assert len(applied) == 1
    assert service.db.get_item("BV1DemoLearn01")["category_type"] == "entertainment"
    assert service.db.get_item("BV1DemoLearn01")["watch_status"] == "in_progress"

    service.save_ai_reflection("reflection", "今日自省", "少刷碎片短视频。")
    assert len(service.list_ai_reflections()) == 1
    assert (paths.ai_notes_dir / "reflection.json").exists()

    # 撤销后 category_type 应恢复为 learning
    undo_resp = client.post(f"/api/ai/chat-review/undo/{batch_id}")
    assert undo_resp.status_code == 200
    assert service.db.get_item("BV1DemoLearn01")["category_type"] == "learning"

    # 3. Markdown 笔记导出（兼容 NotebookLM）
    md_resp = client.get("/api/knowledge/export-md?download=true")
    assert md_resp.status_code == 200
    assert "NotebookLM" in md_resp.text

    # 4. 自定义目录本地打包备份
    custom_backup = tmp_path / "my_custom_backups"
    bak_resp = client.post("/api/data/backup", json={"custom_dir": str(custom_backup)})
    assert bak_resp.status_code == 200
    bak_path = Path(bak_resp.json()["backup_path"])
    assert (bak_path / "full-snapshot.json").exists()


def test_v35_per_provider_keys_and_browser_history_parser(tmp_path: Path) -> None:
    from bili_echo.platforms.browser_sync import CHROME_EPOCH_OFFSET_SEC, parse_browser_history_rows

    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    service = app.state.service
    client = TestClient(app)

    client.post("/api/consent/accept", json={"accepted": True})

    # 1. 分厂商独立保存 API Key：先存 DeepSeek，再切硅基流动，切回 DeepSeek 时原 Key 必须完整保留
    client.put(
        "/api/ai/config",
        json={"provider": "deepseek", "api_key": "sk-deepseek-12345678", "model": "deepseek-chat"},
    )
    client.put(
        "/api/ai/config",
        json={"provider": "siliconflow", "api_key": "sk-silicon-87654321", "model": "deepseek-ai/DeepSeek-V3"},
    )
    cfg_pub = client.get("/api/ai/config").json()
    assert cfg_pub["saved_providers"]["deepseek"]["has_api_key"] is True
    assert cfg_pub["saved_providers"]["siliconflow"]["has_api_key"] is True

    client.put("/api/ai/config", json={"provider": "deepseek"})
    loaded = service.ai_config.load()
    assert loaded["api_key"] == "sk-deepseek-12345678"

    # 2. 浏览器历史只读解析（油管 & 抖音 URL 识别 + Chromium 时间戳换算）
    sample_ts_us = (1797070000 + CHROME_EPOCH_OFFSET_SEC) * 1_000_000
    yt_rows = parse_browser_history_rows(
        [
            {
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "title": "(2) Deep Learning Visualized - YouTube",
                "visit_count": 2,
                "last_visit_time": sample_ts_us,
            }
        ],
        "youtube",
    )
    assert len(yt_rows) == 1
    assert yt_rows[0]["item_key"] == "yt:dQw4w9WgXcQ"
    assert yt_rows[0]["title"] == "Deep Learning Visualized"
    assert yt_rows[0]["watch_count"] == 2

    dy_rows = parse_browser_history_rows(
        [
            {
                "url": "https://www.douyin.com/video/7412345678901234567",
                "title": "Python 异步编程精讲 - 抖音",
                "visit_count": 1,
                "last_visit_time": sample_ts_us,
            }
        ],
        "douyin",
    )
    assert len(dy_rows) == 1
    assert dy_rows[0]["item_key"] == "dy:7412345678901234567"
    assert dy_rows[0]["title"] == "Python 异步编程精讲"

    # 3. 验证自然主题词映射与结构化概览（不暴露野生技能协会/local-deterministic）
    from bili_echo.analytics.reports import build_daily_stats, normalize_topic_name

    assert normalize_topic_name("野生技能协会", "", "") == "效率技巧"
    assert normalize_topic_name("计算机技术", "", "") == "编程开发"

    stats = build_daily_stats(dy_rows, dy_rows[0]["view_date"])
    assert stats["top_topics"][0]["name"] == "编程开发"
    assert stats["focus_score"] > 0
    assert stats["highlights"]["headline"]

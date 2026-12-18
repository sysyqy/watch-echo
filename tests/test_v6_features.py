"""V6 核心能力测试：抖音真实 aweme_date、viewed=-2 防假完播、YouTube 分组日期、扩展回传、AI 会话持久化与反思沉淀。"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from bili_echo.analytics.classifier import classify_watch_status
from bili_echo.analytics.reports import build_annual_report, build_daily_stats, render_standalone_annual_html
from bili_echo.api.app import create_app
from bili_echo.paths import resolve_paths
from bili_echo.platforms.browser_sync import CHROME_EPOCH_OFFSET_SEC
from bili_echo.platforms.edge_cdp import parse_douyin_api_payload, parse_youtube_innertube_payload


def test_douyin_aweme_date_and_viewed_status_protection() -> None:
    # 1. progress == -2 映射为 viewed，而非 completed
    st, est = classify_watch_status(duration=120, progress=-2, category_type="learning")
    assert st == "viewed"
    assert est == 48

    # 2. 抖音载荷存在 aweme_date 时优先使用真实时间戳；watch_time=15（秒级观看时长）不得被当成 1970 年时间戳
    payload = {
        "has_more": 1,
        "max_cursor": 1765400000,
        "aweme_date": {
            "7488888888888888888": 1765450000,
        },
        "aweme_list": [
            {
                "aweme_id": "7488888888888888888",
                "desc": "实测抖音真实时间戳解析",
                "author": {"nickname": "测试作者"},
                "video": {"duration": 55000, "cover": {"url_list": ["https://p3-pc.douyinpic.com/a.jpg"]}},
                "watch_time": 15,
            },
            {
                "aweme_id": "7477777777777777777",
                "desc": "仅含游标时间戳的记录",
                "author": {"nickname": "测试作者2"},
                "video": {"duration": 40000},
            },
        ],
    }
    items = parse_douyin_api_payload(payload, base_ts=1797070000)
    assert len(items) == 2
    assert items[0]["view_at"] == 1765450000
    assert items[0]["progress"] == -2
    assert items[0]["watch_status"] == "viewed"
    # 第二条应回退到 max_cursor 而非误用 base_ts
    assert 1765399000 <= items[1]["view_at"] <= 1765400000

    # 3. viewed 记录不应拉低或拉偏完播率统计，年报导出不含旧 bili-echo 文案
    daily = build_daily_stats(items, items[0]["view_date"])
    assert daily["viewed_count"] == 2
    annual = build_annual_report(items, [], int(items[0]["view_date"][:4]), platform="douyin")
    assert annual["summary"]["viewed_count"] == 2
    assert annual["summary"]["completion_rate"] == 0.0
    html_text = render_standalone_annual_html(annual, user_name="测试人")
    assert "bili-echo" not in html_text
    assert "BILI-ECHO" not in html_text


def test_youtube_section_date_parsing_and_extension_ingest(tmp_path: Path) -> None:
    yt_payload = {
        "contents": {
            "twoColumnBrowseResultsRenderer": {
                "items": [
                    {
                        "itemSectionRenderer": {
                            "header": {
                                "itemSectionHeaderRenderer": {
                                    "title": {"runs": [{"text": "2026年11月18日"}]}
                                }
                            },
                            "contents": [
                                {
                                    "videoRenderer": {
                                        "videoId": "vidExt11223",
                                        "title": {"runs": [{"text": "TypeScript Architecture"}]},
                                        "ownerText": {"runs": [{"text": "TechChannel"}]},
                                        "lengthText": {"simpleText": "10:00"},
                                    }
                                }
                            ],
                        }
                    }
                ]
            }
        }
    }
    parsed = parse_youtube_innertube_payload(yt_payload)
    assert len(parsed) == 1
    assert parsed[0]["view_date"] == "2026-11-18"
    assert parsed[0]["progress"] == -2
    assert parsed[0]["watch_status"] == "viewed"

    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    client = TestClient(app)
    client.post("/api/consent/accept", json={"accepted": True})

    exact_ts = 1795000000
    chrome_us = (exact_ts + CHROME_EPOCH_OFFSET_SEC) * 1_000_000
    resp = client.post(
        "/api/platforms/extension/ingest",
        json={
            "platform": "youtube",
            "payloads": [yt_payload],
            "history_rows": [
                {
                    "url": "https://www.youtube.com/watch?v=vidExt11223",
                    "title": "TypeScript Architecture - YouTube",
                    "visit_count": 3,
                    "last_visit_time": chrome_us,
                }
            ],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["new"] == 1
    saved = app.state.service.db.get_item("yt:vidExt11223")
    assert saved is not None
    assert saved["view_at"] == exact_ts
    assert saved["watch_count"] == 3


def test_ai_conversation_persistence_stats_context_and_active_knowledge(tmp_path: Path, monkeypatch) -> None:
    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    service = app.state.service
    client = TestClient(app)

    client.post("/api/consent/accept", json={"accepted": True})
    client.post("/api/demo/seed")
    client.put(
        "/api/ai/config",
        json={"enabled": True, "provider": "deepseek", "api_key": "sk-test-v6-12345678", "model": "deepseek-chat"},
    )

    captured_payloads = []

    async def fake_chat_completion(messages, max_tokens=1400, temperature=0.25, override_cfg=None):
        captured_payloads.append(messages)
        return {
            "content": json.dumps(
                {
                    "reply": "今天你一共观看了多条技术与设计视频，整体学习投入占比较高，建议把还没看完的长视频标记为需回看，明天抽空把实战环节补完并记录笔记。",
                    "actions": [],
                    "reflections": [],
                },
                ensure_ascii=False,
            ),
            "tokens_used": 180,
            "model": "deepseek-chat",
        }

    monkeypatch.setattr(service.ai_client, "chat_completion", fake_chat_completion)

    # 1. 对话应持久化并自动沉淀对话反思
    chat_resp = client.post(
        "/api/ai/chat-review",
        json={"message": "帮我盘点一下今天时间都花在哪里了？", "platform": "all"},
    )
    assert chat_resp.status_code == 200
    cdata = chat_resp.json()
    assert cdata["conversation_id"]
    assert len(cdata["saved_reflections"]) == 1

    # 注入的上下文必须包含精确每日统计与用户笔记键
    sys_texts = "\n".join(m["content"] for m in captured_payloads[0] if m["role"] == "system")
    assert "daily_counts_last_14d" in sys_texts
    assert "user_notes" in sys_texts

    convs = client.get("/api/ai/conversations").json()["items"]
    assert len(convs) == 1
    detail = client.get(f"/api/ai/conversations/{cdata['conversation_id']}").json()
    assert len(detail["messages"]) == 2
    assert len(client.get("/api/ai/reflections").json()["items"]) == 1

    # 2. 知识库 status=active 应隐藏已归档条目，并附带归一化 topic_label
    kb_active = client.get("/api/knowledge?status=active").json()["items"]
    assert len(kb_active) > 0
    assert "topic_label" in kb_active[0]
    first_key = kb_active[0]["item_key"]

    client.patch(f"/api/knowledge/{first_key}", json={"status": "dismissed"})
    kb_after = client.get("/api/knowledge?status=active").json()["items"]
    assert all(x["item_key"] != first_key for x in kb_after)
    kb_dismissed = client.get("/api/knowledge?status=dismissed").json()["items"]
    assert any(x["item_key"] == first_key for x in kb_dismissed)

    # 3. 异步同步状态接口可用
    monkeypatch.setattr(service, "run_bilibili_sync", AsyncMock(return_value={"pages_fetched": 1, "fetched": 2, "new": 1, "message": "同步完成"}))
    st_resp = client.get("/api/sync/status")
    assert st_resp.status_code == 200
    assert "running" in st_resp.json()

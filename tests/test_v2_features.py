"""V2 新增能力自动化测试：封面代理白名单、禁止未来日期、设备/二刷、DeepSeek 余额 URL 与 AI 自动标注+撤销。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from bili_echo.api.app import create_app, is_allowed_cover_url
from bili_echo.bilibili.history import map_device_type
from bili_echo.paths import resolve_paths


def test_cover_proxy_allowlist_and_device_mapping() -> None:
    assert is_allowed_cover_url("https://i0.hdslb.com/bfs/archive/test.jpg") is True
    assert is_allowed_cover_url("https://i1.hdslb.com/bfs/face/avatar.jpg") is True
    assert is_allowed_cover_url("https://evil.example.com/pic.jpg") is False
    assert is_allowed_cover_url("http://127.0.0.1:8000/secret") is False

    assert map_device_type(2) == "web"
    assert map_device_type(1) == "mobile"
    assert map_device_type(4) == "pad"
    assert map_device_type(33) == "tv"


def test_v2_calendar_status_panel_and_ai_auto_apply_undo(tmp_path: Path) -> None:
    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    service = app.state.service
    client = TestClient(app)

    client.post("/api/consent/accept", json={"accepted": True})
    client.post("/api/demo/seed")

    # 1. 禁止查询未来日期：传入 2099-12-31 应自动收敛至今日
    boot = client.get("/api/bootstrap").json()
    today = boot["today"]
    future_daily = client.get("/api/daily/2099-12-31")
    assert future_daily.status_code == 200
    assert future_daily.json()["date"] == today

    # 2. GitHub 风格活跃日历最后一天必须等于 today，不含未来日期
    cal = client.get("/api/daily/calendar?days=84")
    assert cal.status_code == 200
    days = cal.json()["days"]
    assert len(days) == 84
    assert days[-1]["date"] == today

    # 3. 演示 SVG 封面可正常返回
    svg_resp = client.get("/api/demo/cover/BV1DemoLearn01.svg")
    assert svg_resp.status_code == 200
    assert "image/svg+xml" in svg_resp.headers["content-type"]

    # 4. 封面代理拦截非法域名
    bad_proxy = client.get("/api/proxy/cover", params={"url": "https://evil.example.com/a.jpg"})
    assert bad_proxy.status_code == 400

    # 5. 状态板接口返回完整概览、设备分布、稍后再看与余额结构
    panel = client.get("/api/status-panel?include_balance=false")
    assert panel.status_code == 200
    pdata = panel.json()
    assert pdata["overview"]["rewatch_items"] >= 1
    assert pdata["overview"]["toview_count"] >= 1
    assert "today" in pdata["tokens"] and "total" in pdata["tokens"]

    # 6. 测试 AI 复盘对话解析 + 自动落库 + 一键撤销闭环
    raw_ai_json = (
        '{"reply":"已帮你把 UI 实战标为已掌握，并把 Galgame 巡礼标为待二刷。",'
        '"actions":['
        '{"item_key":"BV1DemoLearn01","status":"mastered","user_note":"已学完并实战应用","reason":"用户确认掌握"},'
        '{"item_key":"BV1DemoEnt02","status":"review","user_note":"后半段没看懂，待二刷","reason":"用户反馈未懂"},'
        '{"item_key":"BV_NOT_EXIST","status":"mastered","user_note":"应被过滤"}'
        ']}'
    )
    parsed = service.ai_client.parse_chat_review_output(raw_ai_json, {"BV1DemoLearn01", "BV1DemoEnt02"})
    assert len(parsed["actions"]) == 2

    batch_id, applied = service.apply_ai_review_actions("测试复盘", parsed["reply"], parsed["actions"])
    assert len(applied) == 2
    assert service.db.get_raw_knowledge_item("BV1DemoEnt02")["status"] == "review"
    assert "后半段没看懂" in service.db.get_raw_knowledge_item("BV1DemoEnt02")["user_note"]

    # 一键撤销
    undo_resp = client.post(f"/api/ai/chat-review/undo/{batch_id}")
    assert undo_resp.status_code == 200
    assert undo_resp.json()["restored"] == 2

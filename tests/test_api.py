"""FastAPI 端到端集成测试：协议门禁拦截、演示数据、日报、防吃灰、知识收件箱、年报导出与一键销毁。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from bili_echo.api.app import create_app
from bili_echo.paths import resolve_paths


def test_full_api_lifecycle_and_consent_gate(tmp_path: Path) -> None:
    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    client = TestClient(app)

    # 1. 健康检查
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # 2. 协议门禁：未同意前必须拦截扫码、AI 配置保存、同步与导入
    assert client.get("/api/bootstrap").json()["consent"]["accepted"] is False
    assert client.post("/api/auth/qrcode/generate").status_code == 403
    assert client.put("/api/ai/config", json={"enabled": True, "api_key": "sk-xxx"}).status_code == 403
    assert client.post("/api/sync/run").status_code == 403
    assert client.post("/api/demo/seed").status_code == 403

    # 3. 勾选同意《用户协议与隐私声明》后放行
    acc = client.post("/api/consent/accept", json={"accepted": True})
    assert acc.status_code == 200
    assert acc.json()["accepted"] is True

    # 4. 载入演示数据并核验每日复盘、防吃灰、知识收件箱、检索、年度报告
    seed = client.post("/api/demo/seed")
    assert seed.status_code == 200
    assert seed.json()["fetched"] > 10

    boot = client.get("/api/bootstrap").json()
    today = boot["today"]
    assert boot["overview"]["total_items"] > 10

    daily = client.get(f"/api/daily/{today}")
    assert daily.status_code == 200
    assert daily.json()["stats"]["total_videos"] > 0

    gen = client.post(f"/api/daily/{today}/generate", params={"enrich_content": False})
    assert gen.status_code == 200
    assert "每日" in gen.json()["report"]["ai_markdown"] or "简报" in gen.json()["report"]["ai_markdown"]

    dust = client.get("/api/anti-dust")
    assert dust.status_code == 200
    dust_data = dust.json()
    assert len(dust_data["half_watched"]) > 0 or len(dust_data["suspected_reset"]) > 0

    kb = client.get("/api/knowledge?status=all").json()
    assert len(kb["items"]) > 0
    first_key = kb["items"][0]["item_key"]
    patch = client.patch(f"/api/knowledge/{first_key}", json={"status": "mastered", "user_note": "已亲手复现一遍"})
    assert patch.status_code == 200
    assert patch.json()["item"]["status"] == "mastered"
    assert patch.json()["item"]["user_note"] == "已亲手复现一遍"

    search = client.get("/api/history/search", params={"q": "Python"})
    assert search.status_code == 200
    assert search.json()["total"] >= 1

    year = int(today[:4])
    annual = client.get(f"/api/annual/{year}")
    assert annual.status_code == 200
    assert annual.json()["summary"]["total_videos"] > 0

    html_export = client.get(f"/api/annual/{year}/export-html")
    assert html_export.status_code == 200
    assert "年度报告" in html_export.text

    # 5. 全量 JSON 导出
    export_json = client.get("/api/data/export-json?download=false")
    assert export_json.status_code == 200
    assert export_json.json()["schema"] == "bili-echo-v2"
    assert len(export_json.json()["history"]) > 0

    # 6. 静态前端 SPA 托管返回 200
    spa = client.get("/")
    assert spa.status_code == 200
    assert "回响" in spa.text

    # 7. 一键彻底销毁数据并复位协议状态
    destroyed = client.post("/api/data/destroy")
    assert destroyed.status_code == 200
    boot_after = client.get("/api/bootstrap").json()
    assert boot_after["consent"]["accepted"] is False
    assert boot_after["overview"]["total_items"] == 0

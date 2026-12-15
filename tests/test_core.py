"""核心模块单元测试：WBI、RSA-OAEP 续期、进度防误杀、无限历史导入、防吃灰、年报与预算控制。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bili_echo.ai.client import AIConfigManager, BudgetExceededError, BYOKAIClient
from bili_echo.analytics.classifier import classify_watch_status, enrich_classification
from bili_echo.analytics.reports import build_annual_report, build_anti_dust_list, render_standalone_annual_html
from bili_echo.bilibili.auth import compute_correspond_path, extract_refresh_csrf
from bili_echo.bilibili.history import parse_external_history_json
from bili_echo.bilibili.wbi import MIXIN_KEY_ENC_TAB, build_mixin_key, sign_wbi_params
from bili_echo.paths import resolve_paths
from bili_echo.storage.archive import MonthlyJsonArchive
from bili_echo.storage.crypto import LocalVault
from bili_echo.storage.db import LocalDatabase


def test_wbi_mixin_tab_and_signing() -> None:
    assert len(MIXIN_KEY_ENC_TAB) == 64
    assert set(MIXIN_KEY_ENC_TAB) == set(range(64))

    img_key = "7cd084941338484aae1ad9425b84077c"
    sub_key = "4932caff0ff746eab6f01bf08b70ac45"
    mixin = build_mixin_key(img_key, sub_key)
    assert len(mixin) == 32

    signed = sign_wbi_params({"bvid": "BV1xx411c7m9", "cid": 12345}, img_key, sub_key, wts=1700000000)
    assert signed["wts"] == "1700000000"
    assert len(signed["w_rid"]) == 32
    assert all(c in "0123456789abcdef" for c in signed["w_rid"])


def test_correspond_path_and_csrf_extraction() -> None:
    path_hex = compute_correspond_path(1733990400000)
    assert len(path_hex) == 256
    assert all(c in "0123456789abcdef" for c in path_hex)

    html_sample = '<html><body><div id="1-name">abc123def456refreshcsrf</div></body></html>'
    assert extract_refresh_csrf(html_sample) == "abc123def456refreshcsrf"


def test_progress_zero_anti_false_negative_and_completed_protection(tmp_path: Path) -> None:
    # progress == -1 明确已看完
    st, est = classify_watch_status(duration=1800, progress=-1, category_type="learning")
    assert st == "completed"
    assert est == 1800

    # progress == 0 的知识类视频不被当路过误杀，应标为 suspected_reset
    st_zero, est_zero = classify_watch_status(duration=1800, progress=0, category_type="learning")
    assert st_zero == "suspected_reset"
    assert est_zero > 0

    # 数据库保护：已看完(-1)的记录后续被回零(0)时不覆盖已完成状态
    db = LocalDatabase(tmp_path / "test.db")
    rec_done = enrich_classification(
        {
            "item_key": "BV1Protect01",
            "bvid": "BV1Protect01",
            "title": "Python 架构教程",
            "tname": "计算机技术",
            "duration": 1200,
            "progress": -1,
            "view_at": 1765500000,
            "view_date": "2026-12-12",
        }
    )
    db.upsert_history_batch([rec_done])

    rec_reset = enrich_classification(
        {
            "item_key": "BV1Protect01",
            "bvid": "BV1Protect01",
            "title": "Python 架构教程",
            "tname": "计算机技术",
            "duration": 1200,
            "progress": 0,
            "view_at": 1765503600,
            "view_date": "2026-12-12",
        }
    )
    db.upsert_history_batch([rec_reset])
    saved = db.get_item("BV1Protect01")
    assert saved is not None
    assert saved["progress"] == -1
    assert saved["watch_status"] == "completed"
    assert saved["watch_count"] == 2


def test_external_infinite_history_json_import_and_monthly_archive(tmp_path: Path) -> None:
    # 模拟 Edge 扩展「哔哩哔哩无限历史记录」混合风格 JSON（毫秒时间戳 + 嵌套 history 对象）
    sample = {
        "records": [
            {
                "title": "Docker 实战完全指南",
                "authorName": "极客实验室",
                "tagName": "软件应用",
                "duration": 2000,
                "progress": 900,
                "viewAt": 1765500000000,
                "history": {"bvid": "BV1ExtTest01", "business": "archive", "oid": 12345},
            },
            {
                "title": "深夜烤冷面教程",
                "author_name": "美食老王",
                "tname": "美食",
                "duration": 600,
                "progress": -1,
                "view_at": 1762900000,
                "bvid": "BV1ExtTest02",
            },
        ]
    }
    items = parse_external_history_json(json.dumps(sample, ensure_ascii=False))
    assert len(items) == 2
    assert items[0]["bvid"] == "BV1ExtTest01"
    assert items[0]["category_type"] == "learning"
    assert items[0]["watch_status"] == "in_progress"
    assert items[1]["category_type"] == "entertainment"
    assert items[1]["watch_status"] == "completed"

    archive = MonthlyJsonArchive(tmp_path / "history")
    months = archive.upsert_records(items)
    assert len(months) >= 1
    # 重复写入保持去重
    months_again = archive.upsert_records(items)
    assert months_again == months


def test_anti_dust_and_annual_standalone_html() -> None:
    items = [
        enrich_classification(
            {
                "item_key": "BV1Half01",
                "bvid": "BV1Half01",
                "title": "Rust 异步运行时深度源码精讲",
                "author_name": "底层学院",
                "tname": "计算机技术",
                "url": "https://www.bilibili.com/video/BV1Half01",
                "duration": 2400,
                "progress": 800,
                "view_at": 1765500000,
                "view_date": "2026-12-12",
                "is_fav": True,
            }
        ),
        enrich_classification(
            {
                "item_key": "BV1Zero01",
                "bvid": "BV1Zero01",
                "title": "达芬奇节点调色全流程教程",
                "author_name": "后期工坊",
                "tname": "设计·创意",
                "url": "https://www.bilibili.com/video/BV1Zero01",
                "duration": 1800,
                "progress": 0,
                "view_at": 1765400000,
                "view_date": "2026-12-11",
                "is_coin": True,
            }
        ),
    ]
    dust = build_anti_dust_list(items, {})
    assert len(dust["half_watched"]) == 1
    assert len(dust["suspected_reset"]) == 1

    # 标记已掌握后应自动移出防吃灰提醒
    dust_after = build_anti_dust_list(items, {"BV1Half01": {"status": "mastered"}})
    assert len(dust_after["half_watched"]) == 0

    annual = build_annual_report(items, [], 2026)
    assert annual["summary"]["total_videos"] == 2
    html_out = render_standalone_annual_html(annual, user_name="测试用户")
    assert "测试用户" in html_out
    assert "年度兴趣漂移时间轴" in html_out


@pytest.mark.asyncio
async def test_ai_config_encryption_and_budget_guard(tmp_path: Path) -> None:
    paths = resolve_paths(tmp_path)
    paths.ensure_runtime_dirs()
    vault = LocalVault(paths.key_path)
    db = LocalDatabase(paths.db_path)
    cfg_mgr = AIConfigManager(paths, vault)

    pub = cfg_mgr.save(
        {
            "enabled": True,
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-chat",
            "api_key": "sk-test-secret-1234567890",
        }
    )
    assert pub["has_api_key"] is True
    assert "1234567890" not in pub["api_key_masked"]
    # 确认磁盘密文不泄露明文 Key
    assert b"sk-test-secret-1234567890" not in paths.ai_config_path.read_bytes()

    client = BYOKAIClient(cfg_mgr, db)
    endpoint, headers, payload = client.build_chat_request([{"role": "user", "content": "hi"}])
    assert endpoint == "https://api.deepseek.com/v1/chat/completions"
    assert headers["Authorization"] == "Bearer sk-test-secret-1234567890"
    assert payload["model"] == "deepseek-chat"

    # 触发每日 Token 预算上限拦截
    db.update_settings({"daily_token_budget": 100})
    db.add_daily_token_usage(120)
    with pytest.raises(BudgetExceededError):
        await client.chat_completion([{"role": "user", "content": "hello"}])

"""v0.7.0 深度同步修复测试：多浏览器发现、YouTube 变体域名解析与抖音分页游标容错。"""

from __future__ import annotations

from pathlib import Path

from bili_echo.platforms.browser_sync import _discover_browser_history_dbs, _extract_yt_id, parse_browser_history_rows
from bili_echo.platforms.edge_cdp import extract_douyin_pagination


def test_youtube_variant_hosts_and_browser_discovery(monkeypatch, tmp_path: Path) -> None:
    assert _extract_yt_id("https://music.youtube.com/watch?v=abcDEF12345&list=RD") == "abcDEF12345"
    assert _extract_yt_id("https://m.youtube.com/watch?v=xyz98765432") == "xyz98765432"
    assert _extract_yt_id("https://www.youtube.com/shorts/shortVid99") == "shortVid99"

    rows = [
        {
            "url": "https://music.youtube.com/watch?v=musicVid01",
            "title": "Focus Beats - YouTube",
            "visit_count": 2,
            "last_visit_time": 13400000000000000,
        },
        {
            "url": "https://m.youtube.com/watch?v=mobileVid02",
            "title": "(3) Mobile Talk - YouTube",
            "visit_count": 1,
            "last_visit_time": 13400000010000000,
        },
    ]
    parsed = parse_browser_history_rows(rows, "youtube")
    keys = {it["item_key"] for it in parsed}
    assert keys == {"yt:musicVid01", "yt:mobileVid02"}

    local_app = tmp_path / "Local"
    roaming_app = tmp_path / "Roaming"
    brave_hist = local_app / "BraveSoftware" / "Brave-Browser" / "User Data" / "Default" / "History"
    opera_hist = roaming_app / "Opera Software" / "Opera GX Stable" / "History"
    brave_hist.parent.mkdir(parents=True, exist_ok=True)
    opera_hist.parent.mkdir(parents=True, exist_ok=True)
    brave_hist.write_bytes(b"")
    opera_hist.write_bytes(b"")

    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setenv("APPDATA", str(roaming_app))
    found = dict(_discover_browser_history_dbs())
    assert "Brave (Default)" in found
    assert "Opera GX" in found


def test_douyin_pagination_helper_handles_cursor_and_has_more() -> None:
    hm1, cur1 = extract_douyin_pagination(
        {"has_more": 1, "max_cursor": 1797580000000, "aweme_list": [{"aweme_id": "1"}]}
    )
    assert hm1 is True
    assert cur1 == 1797580000

    hm2, cur2 = extract_douyin_pagination(
        {"data": {"has_more": False, "max_cursor": 1797570000, "aweme_list": []}}
    )
    assert hm2 is False
    assert cur2 == 1797570000

    # 未显式给 has_more 时，只要列表非空则继续翻页
    hm3, _ = extract_douyin_pagination({"aweme_list": [{"aweme_id": "2"}], "max_cursor": 0})
    assert hm3 is True

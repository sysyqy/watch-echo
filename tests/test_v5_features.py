"""V5 核心能力测试：抖音/油管 CDP 载荷解析、ZIP 导入、脏记录清理、离线封面盘缓存与局域网接口。"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from bili_echo.api.app import create_app
from bili_echo.paths import resolve_paths
from bili_echo.platforms.edge_cdp import parse_douyin_api_payload, parse_youtube_innertube_payload


def test_cdp_payload_parsers() -> None:
    dy_raw = {
        "aweme_list": [
            {
                "aweme_id": "7499999999999999999",
                "desc": "两分钟讲清 Transformer 注意力机制",
                "author": {
                    "nickname": "科普课代表",
                    "avatar_thumb": {"url_list": ["https://p3-pc.douyinpic.com/avatar.jpg"]},
                },
                "video": {
                    "duration": 124000,
                    "cover": {"url_list": ["https://p3-pc.douyinpic.com/cover.jpg"]},
                },
                "watch_time": 1797070000,
            }
        ]
    }
    dy_items = parse_douyin_api_payload(dy_raw)
    assert len(dy_items) == 1
    assert dy_items[0]["item_key"] == "dy:7499999999999999999"
    assert dy_items[0]["title"] == "两分钟讲清 Transformer 注意力机制"
    assert dy_items[0]["author_name"] == "科普课代表"
    assert dy_items[0]["duration"] == 124
    assert dy_items[0]["source"] == "douyin_cdp"

    yt_raw = {
        "contents": {
            "twoColumnBrowseResultsRenderer": {
                "items": [
                    {
                        "videoRenderer": {
                            "videoId": "dQw4w9WgXcQ",
                            "title": {"runs": [{"text": "Linear Algebra Essence"}]},
                            "ownerText": {"runs": [{"text": "3Blue1Brown"}]},
                            "lengthText": {"simpleText": "15:20"},
                            "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}]},
                            "thumbnailOverlays": [
                                {"thumbnailOverlayResumePlaybackRenderer": {"percentDurationWatched": 50}}
                            ],
                        }
                    }
                ]
            }
        }
    }
    yt_items = parse_youtube_innertube_payload(yt_raw, base_ts=1797070000)
    assert len(yt_items) == 1
    assert yt_items[0]["item_key"] == "yt:dQw4w9WgXcQ"
    assert yt_items[0]["author_name"] == "3Blue1Brown"
    assert yt_items[0]["duration"] == 920
    assert yt_items[0]["progress"] == 460
    assert yt_items[0]["source"] == "youtube_cdp"


def test_zip_import_purge_dirty_douyin_cover_cache_and_network_info(tmp_path: Path) -> None:
    paths = resolve_paths(tmp_path)
    app = create_app(paths=paths, enable_scheduler=False)
    client = TestClient(app)

    client.post("/api/consent/accept", json={"accepted": True})

    # 1. ZIP Takeout 直传
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "Takeout/YouTube and YouTube Music/history/watch-history.json",
            json.dumps(
                [
                    {
                        "title": "Watched Distributed Systems Lecture 1",
                        "titleUrl": "https://www.youtube.com/watch?v=abc12345678",
                        "subtitles": [{"name": "MIT OCW"}],
                        "time": "2026-12-10T10:00:00Z",
                    }
                ],
                ensure_ascii=False,
            ),
        )
    r_zip = client.post(
        "/api/sync/import-file",
        data={"platform": "youtube"},
        files={"file": ("takeout.zip", buf.getvalue(), "application/zip")},
    )
    assert r_zip.status_code == 200
    assert r_zip.json()["new"] == 1

    # 非 B站视频提炼要点不依赖 B站接口
    r_tldr = client.post("/api/videos/yt:abc12345678/tldr")
    assert r_tldr.status_code == 200
    assert r_tldr.json()["mode"] == "local_only"

    # 2. 清理脏抖音记录（保留真实 douyin_cdp 记录）
    dirty = {
        "platform": "douyin",
        "item_key": "dy:1111111111111111111",
        "bvid": "1111111111111111111",
        "business": "douyin",
        "title": "发现更多精彩视频",
        "author_name": "",
        "tag_name": "抖音",
        "tname": "抖音",
        "cover": "",
        "url": "https://www.douyin.com/video/1111111111111111111",
        "duration": 60,
        "progress": -1,
        "view_at": 1797070000,
        "view_date": "2026-12-12",
        "watch_count": 1,
        "category_type": "general",
        "watch_status": "completed",
        "estimated_watch_seconds": 60,
        "source": "douyin_browser_sync",
    }
    clean_dy = parse_douyin_api_payload(
        {
            "aweme_list": [
                {
                    "aweme_id": "2222222222222222222",
                    "desc": "真实抖音教程",
                    "author": {"nickname": "讲师A"},
                    "video": {"duration": 45000},
                    "watch_time": 1797070100,
                }
            ]
        }
    )
    app.state.service.ingest_items([dirty, *clean_dy], source="test")

    r_purge = client.post("/api/platforms/douyin/purge-dirty")
    assert r_purge.status_code == 200
    assert r_purge.json()["removed"] == 1
    assert app.state.service.db.get_item("dy:2222222222222222222") is not None
    assert app.state.service.db.get_item("dy:1111111111111111111") is None

    # 3. 封面磁盘缓存直接命中
    test_url = "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"
    digest = hashlib.sha256(test_url.encode("utf-8")).hexdigest()[:24]
    paths.covers_cache_dir.mkdir(parents=True, exist_ok=True)
    (paths.covers_cache_dir / f"{digest}.bin").write_bytes(b"FAKEJPEG")
    (paths.covers_cache_dir / f"{digest}.meta").write_text(json.dumps({"ctype": "image/jpeg"}), encoding="utf-8")
    r_cov = client.get("/api/proxy/cover", params={"url": test_url})
    assert r_cov.status_code == 200
    assert r_cov.content == b"FAKEJPEG"

    # 4. 局域网网络信息接口与设置联动
    client.put("/api/settings", json={"lan_access_enabled": True})
    r_net = client.get("/api/system/network-info")
    assert r_net.status_code == 200
    net_data = r_net.json()
    assert net_data["lan_enabled"] is True
    assert net_data["qr_data_uri"].startswith("data:image/png;base64,")

"""本地示例数据生成器：含多端设备、重复回看次数、分P与本地极简封面图，方便开箱体验。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from bili_echo.analytics.classifier import enrich_classification
from bili_echo.storage.db import date_from_ts

CN_TZ = timezone(timedelta(hours=8))


def generate_demo_history(
    year: int | None = None,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """生成演示历史记录、演示稍后再看与演示收藏夹汇总（全部标记 source='demo'）。"""
    now = now or datetime.now(tz=CN_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=CN_TZ)
    target_year = year or now.year

    # (bvid, title, author, zone, dur, prog, fav, coin, like, device, watch_count, page, total_pages)
    templates = [
        ("BV1DemoLearn01", "告别 AI 生成 UI 塑料味：Apple 栅格与视觉降噪实战", "设计沉思录", "设计·创意", 1680, -1, True, True, True, "web", 3, 1, 1),
        ("BV1DemoLearn02", "Python 异步并发与 FastAPI 工程架构完整拆解", "技术胖的实验室", "计算机技术", 2460, -1, True, True, True, "web", 4, 2, 4),
        ("BV1DemoLearn03", "从零理解大模型 Agent 工具调用与上下文工程原理", "AI架构笔记", "人工智能", 1980, 740, True, False, True, "pad", 2, 1, 3),
        ("BV1DemoLearn04", "达芬奇调色从入门到进阶：电影感肤色与节点逻辑", "后期观察室", "设计·创意", 2820, 0, True, True, False, "web", 1, 1, 5),
        ("BV1DemoLearn05", "一小时读懂公司财报：现金流、ROE 与估值避坑指南", "理性复利社", "财经商业", 3420, 1480, True, False, True, "mobile", 2, 1, 2),
        ("BV1DemoLearn06", "Docker Compose 家庭 NAS 自托管完整部署教程", "极客折腾志", "软件应用", 1620, -1, True, True, True, "web", 2, 1, 1),
        ("BV1DemoLearn07", "Rust 所有权与生命周期底层内存模型可视化科普", "底层探秘者", "计算机技术", 1840, 620, False, False, True, "web", 1, 1, 2),
        ("BV1DemoLearn08", "英语听力精听方法论：如何告别字幕直听原生播客", "语言实验室", "校园学习", 1180, -1, True, False, True, "mobile", 2, 1, 1),
        ("BV1DemoEnt01", "深夜食堂：复刻街头炭火烤冷面与秘制蒜蓉酱", "阿强爱做饭", "美食", 680, -1, False, False, True, "mobile", 3, 1, 1),
        ("BV1DemoEnt02", "年度 Galgame 发售地图与剧情向神作完全巡礼", "游研老司机", "单机游戏", 2140, 690, False, True, True, "web", 1, 1, 1),
        ("BV1DemoEnt03", "周末独行川西：4K 延时记录贡嘎雪山日照金山", "行摄在路上", "生活", 540, -1, True, False, True, "tv", 2, 1, 1),
        ("BV1DemoEnt04", "三分钟看懂最新数码发布会：哪些升级纯属挤牙膏", "科技快评君", "数码", 240, 22, False, False, False, "mobile", 1, 1, 1),
        ("BV1DemoEnt05", "年度爆笑动物合集：修勾今天的迷惑行为大赏", "萌宠放映厅", "动物圈", 490, -1, False, False, True, "mobile", 2, 1, 1),
        ("BV1DemoEnt06", "那些年陪我们熬夜的经典电影配乐交响现场", "声画档案馆", "音乐", 920, -1, True, True, True, "pad", 5, 1, 1),
    ]

    records: list[dict[str, Any]] = []

    # 1. 最近 14 天与今日数据（确保 GitHub 贡献格日期选择器和今日视图直接好看）
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_base = now.replace(hour=9, minute=30, second=0, microsecond=0)
    today_indices = [0, 2, 3, 9, 8, 11, 13]
    before_demo_window = now < today_base
    for i, tpl_idx in enumerate(today_indices):
        bvid, title, author, zone, dur, prog, fav, coin, like, dev, wcnt, pg, tpg = templates[tpl_idx]
        if before_demo_window:
            elapsed_seconds = max(0.0, (now - today_start).total_seconds())
            dt = today_start + timedelta(
                seconds=elapsed_seconds * (i + 1) / (len(today_indices) + 1)
            )
        else:
            dt = today_base + timedelta(hours=i * 1.4)
            if dt > now:
                dt = now - timedelta(minutes=(i + 1) * 22)
        ts = int(dt.timestamp())
        rec = {
            "item_key": bvid,
            "bvid": bvid,
            "aid": 100000 + tpl_idx,
            "cid": 200000 + tpl_idx,
            "oid": 100000 + tpl_idx,
            "business": "archive",
            "title": title,
            "author_name": author,
            "author_mid": 5000 + tpl_idx,
            "tag_name": zone,
            "tname": zone,
            "cover": f"/api/demo/cover/{bvid}.svg",
            "url": f"https://www.bilibili.com/video/{bvid}",
            "duration": dur,
            "progress": prog,
            "view_at": ts,
            "view_date": date_from_ts(ts),
            "watch_count": wcnt,
            "device_type": dev,
            "page_num": pg,
            "total_pages": tpg,
            "part_title": f"P{pg}" if tpg > 1 else "",
            "is_fav": fav,
            "is_coin": coin,
            "is_like": like,
            "source": "demo",
            "raw": {"demo": True},
        }
        records.append(enrich_classification(rec))

    # 最近 30 天内随机均匀分布活跃日，让贡献格有层次感
    for delta in range(1, 35):
        if delta % 3 == 0:
            continue
        day_dt = now - timedelta(days=delta)
        pick_count = 1 + (delta % 4)
        for j in range(pick_count):
            tpl_idx = (delta * 3 + j) % len(templates)
            bvid_base, title, author, zone, dur, prog, fav, coin, like, dev, wcnt, pg, tpg = templates[tpl_idx]
            dt = day_dt.replace(hour=(11 + j * 4) % 23, minute=(10 + j * 13) % 55)
            ts = int(dt.timestamp())
            bvid = f"{bvid_base}D{delta:02d}{j}"
            rec = {
                "item_key": bvid,
                "bvid": bvid,
                "aid": 500000 + delta * 10 + j,
                "cid": 600000 + delta * 10 + j,
                "oid": 500000 + delta * 10 + j,
                "business": "archive",
                "title": title if j == 0 else f"{title}（精选回顾）",
                "author_name": author,
                "author_mid": 5000 + tpl_idx,
                "tag_name": zone,
                "tname": zone,
                "cover": f"/api/demo/cover/{bvid}.svg",
                "url": f"https://www.bilibili.com/video/{bvid}",
                "duration": dur,
                "progress": prog,
                "view_at": ts,
                "view_date": date_from_ts(ts),
                "watch_count": 1 if j > 0 else wcnt,
                "device_type": dev,
                "page_num": pg,
                "total_pages": tpg,
                "part_title": "",
                "is_fav": fav,
                "is_coin": coin,
                "is_like": like,
                "source": "demo",
                "raw": {"demo": True},
            }
            records.append(enrich_classification(rec))

    # 2. 全年 12 个月兴趣漂移数据
    month_themes = [
        (1, [3, 10, 0, 8]),
        (2, [8, 12, 9, 13]),
        (3, [1, 5, 0, 11]),
        (4, [2, 1, 6, 9]),
        (5, [4, 0, 8, 13]),
        (6, [0, 3, 10, 12]),
        (7, [9, 12, 13, 8]),
        (8, [5, 1, 2, 10]),
        (9, [7, 2, 0, 8]),
        (10, [6, 1, 4, 9]),
        (11, [2, 4, 5, 13]),
        (12, [0, 1, 2, 4, 9, 13]),
    ]

    for m_num, indices in month_themes:
        for seq, tpl_idx in enumerate(indices):
            bvid_base, title, author, zone, dur, prog, fav, coin, like, dev, wcnt, pg, tpg = templates[tpl_idx]
            day = min(25, 4 + seq * 5)
            hour = 23 if tpl_idx in {8, 9, 13} else (10 + seq * 3) % 22
            dt = datetime(target_year, m_num, day, hour, 20, tzinfo=CN_TZ)
            if dt > now:
                continue
            ts = int(dt.timestamp())
            bvid = f"{bvid_base}M{m_num:02d}{seq}"
            rec = {
                "item_key": bvid,
                "bvid": bvid,
                "aid": 300000 + m_num * 100 + seq,
                "cid": 400000 + m_num * 100 + seq,
                "oid": 300000 + m_num * 100 + seq,
                "business": "archive",
                "title": f"{title}" if seq == 0 else f"{title}（{m_num}月专题）",
                "author_name": author,
                "author_mid": 5000 + tpl_idx,
                "tag_name": zone,
                "tname": zone,
                "cover": f"/api/demo/cover/{bvid}.svg",
                "url": f"https://www.bilibili.com/video/{bvid}",
                "duration": dur,
                "progress": prog,
                "view_at": ts,
                "view_date": date_from_ts(ts),
                "watch_count": wcnt if seq == 0 else 1,
                "device_type": dev,
                "page_num": pg,
                "total_pages": tpg,
                "part_title": "",
                "is_fav": fav,
                "is_coin": coin,
                "is_like": like,
                "source": "demo",
                "raw": {"demo": True},
            }
            records.append(enrich_classification(rec))

    demo_toview = [
        {
            "bvid": "BV1DemoToView01",
            "aid": 900001,
            "title": "两小时从底层看懂浏览器渲染管线与重排重绘优化",
            "author_name": "前端匠人",
            "tname": "计算机技术",
            "cover": "/api/demo/cover/BV1DemoToView01.svg",
            "url": "https://www.bilibili.com/video/BV1DemoToView01",
            "duration": 6800,
            "progress": 0,
            "add_at": int((now - timedelta(days=5)).timestamp()),
        },
        {
            "bvid": "BV1DemoToView02",
            "aid": 900002,
            "title": "个人知识库架构指南：如何让收藏夹不再吃灰",
            "author_name": "效率观察局",
            "tname": "职业职场",
            "cover": "/api/demo/cover/BV1DemoToView02.svg",
            "url": "https://www.bilibili.com/video/BV1DemoToView02",
            "duration": 1440,
            "progress": 210,
            "add_at": int((now - timedelta(days=2)).timestamp()),
        },
    ]

    demo_favs = [
        {"id": 1001, "title": "默认收藏夹", "media_count": 146},
        {"id": 1002, "title": "编程与 AI 干货", "media_count": 68},
        {"id": 1003, "title": "设计灵感与调色", "media_count": 34},
    ]

    return records, demo_toview, demo_favs

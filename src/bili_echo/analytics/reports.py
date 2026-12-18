"""确定性数据分析引擎：每日统计、防吃灰筛选、年度报告建模与单文件 HTML 导出。"""

from __future__ import annotations

import html
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

CN_TZ = timezone(timedelta(hours=8))


TOPIC_RULES: list[tuple[tuple[str, ...], str]] = [
    (("野生技能协会", "生产力", "效率", "办公", "剪辑", "设计·创意", "设计", "摄影"), "效率技巧"),
    (("人工智能", "ai", "llm", "agent", "深度学习", "机器学习"), "AI 前沿"),
    (("计算机技术", "软件应用", "编程", "python", "代码", "开发", "rust", "linux", "前端"), "编程开发"),
    (("数码", "极客diy", "硬件", "手机", "电脑", "评测"), "数码硬件"),
    (("科学科普", "科学", "物理", "数学", "科普", "天文", "生物"), "科普新知"),
    (("社科·法律·心理", "人文历史", "历史", "心理学", "哲学", "社科"), "人文社科"),
    (("财经商业", "金融", "商业", "经济", "理财"), "财经商业"),
    (("校园学习", "职业职场", "公开课", "课程", "英语", "考研"), "成长学习"),
    (("单机游戏", "电子竞技", "网络游戏", "手机游戏", "游戏", "实况"), "游戏娱乐"),
    (("美食", "探店", "做饭", "烘焙"), "美食日常"),
    (("影视", "番剧", "国创", "动画", "电影", "剧集", "纪录片"), "影视番剧"),
    (("音乐", "舞蹈", "翻唱", "演奏", "mv"), "音乐现场"),
    (("搞笑", "日常", "生活", "vlog", "动物圈", "沙雕"), "生活日常"),
]


def normalize_topic_name(tname: str = "", tag_name: str = "", title: str = "") -> str:
    """将生硬的原始二级分区名映射为直观易懂的自然主题词。"""
    combined = f"{tname} {tag_name}".strip().lower()
    title_l = title.strip().lower()
    for keys, label in TOPIC_RULES:
        if any(k in combined for k in keys):
            return label
    for keys, label in TOPIC_RULES:
        if any(k in title_l for k in keys):
            return label
    raw = (tname or tag_name or "").strip()
    if raw and len(raw) <= 6:
        return raw
    return "综合内容"


def _hour_from_ts(ts: int) -> int:
    return datetime.fromtimestamp(max(0, int(ts)), tz=CN_TZ).hour


def _is_late_night(hour: int, start_h: int = 23, end_h: int = 5) -> bool:
    if start_h > end_h:
        return hour >= start_h or hour < end_h
    return start_h <= hour < end_h


def build_daily_stats(
    items: list[dict[str, Any]],
    report_date: str,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """计算某一天的完整观影与学习统计指标（0 Token 确定性计算，含自然主题与结构化概览）。"""
    cfg = settings or {}
    ln_start = int(cfg.get("late_night_start_hour", 23))
    ln_end = int(cfg.get("late_night_end_hour", 5))

    hourly = [0] * 24
    learning_sec = 0
    entertainment_sec = 0
    general_sec = 0
    learning_count = 0
    entertainment_count = 0
    general_count = 0
    completed_count = 0
    viewed_count = 0
    in_progress_count = 0
    suspected_reset_count = 0
    skimmed_count = 0
    late_night_videos = 0
    late_night_sec = 0

    zone_counter: Counter[str] = Counter()
    topic_counter: Counter[str] = Counter()
    topic_seconds: Counter[str] = Counter()
    creator_counter: Counter[str] = Counter()
    creator_seconds: Counter[str] = Counter()
    creator_mids: dict[str, int] = {}

    for it in items:
        est = int(it.get("estimated_watch_seconds") or 0)
        cat = str(it.get("category_type") or "general")
        status = str(it.get("watch_status") or "skimmed")
        hr = _hour_from_ts(int(it.get("view_at") or 0))
        hourly[hr] += 1

        if _is_late_night(hr, ln_start, ln_end):
            late_night_videos += 1
            late_night_sec += est

        if cat == "learning":
            learning_count += 1
            learning_sec += est
        elif cat == "entertainment":
            entertainment_count += 1
            entertainment_sec += est
        else:
            general_count += 1
            general_sec += est

        if status == "completed":
            completed_count += 1
        elif status == "viewed":
            viewed_count += 1
        elif status == "in_progress":
            in_progress_count += 1
        elif status == "suspected_reset":
            suspected_reset_count += 1
        else:
            skimmed_count += 1

        zone = str(it.get("tname") or it.get("tag_name") or "未分类")
        zone_counter[zone] += 1
        topic = normalize_topic_name(
            str(it.get("tname") or ""),
            str(it.get("tag_name") or ""),
            str(it.get("title") or ""),
        )
        topic_counter[topic] += 1
        topic_seconds[topic] += est

        author = str(it.get("author_name") or "").strip()
        if author:
            creator_counter[author] += 1
            creator_seconds[author] += est
            if author not in creator_mids and int(it.get("author_mid") or 0) > 0:
                creator_mids[author] = int(it.get("author_mid") or 0)

    total_sec = learning_sec + entertainment_sec + general_sec
    learning_ratio = round((learning_sec / total_sec) * 100, 1) if total_sec > 0 else 0.0
    total_videos = len(items)
    non_skimmed_ratio = ((total_videos - skimmed_count) / total_videos) if total_videos > 0 else 0.0
    daytime_ratio = ((total_videos - late_night_videos) / total_videos) if total_videos > 0 else 1.0
    focus_score = (
        min(100, max(5, round((learning_ratio / 100) * 55 + non_skimmed_ratio * 30 + daytime_ratio * 15)))
        if total_videos > 0
        else 0
    )
    peak_hour = hourly.index(max(hourly)) if any(hourly) else -1

    top_topics = [
        {
            "name": name,
            "count": topic_counter[name],
            "minutes": round(sec / 60, 1),
            "ratio": round((sec / total_sec) * 100, 1) if total_sec > 0 else 0.0,
        }
        for name, sec in topic_seconds.most_common(6)
    ]

    top_creators = [
        {
            "name": name,
            "count": creator_counter[name],
            "minutes": round(creator_seconds[name] / 60, 1),
            "author_mid": creator_mids.get(name, 0),
        }
        for name, _ in creator_seconds.most_common(5)
    ]

    learning_picks = [
        {
            "item_key": it.get("item_key", ""),
            "title": it.get("title", ""),
            "author": it.get("author_name") or "未知创作者",
            "url": it.get("url", ""),
            "minutes": round(int(it.get("estimated_watch_seconds") or 0) / 60, 1),
            "watch_status": it.get("watch_status", ""),
        }
        for it in items
        if it.get("category_type") == "learning" and it.get("watch_status") != "skimmed"
    ][:4]

    half_picks = [
        {
            "item_key": it.get("item_key", ""),
            "title": it.get("title", ""),
            "url": it.get("url", ""),
            "pct": min(99, round(max(0, int(it.get("progress") or 0)) / max(1, int(it.get("duration") or 1)) * 100)),
        }
        for it in items
        if it.get("watch_status") == "in_progress" and int(it.get("duration") or 0) >= 480
    ][:3]

    if total_videos == 0:
        headline = f"{report_date} 暂无本地观看记录"
        reflection = "今天屏幕之外的时间留给了真实生活。"
    elif learning_ratio >= 50:
        headline = f"今日主动学习占主导（{learning_ratio}%），共吸收 {len(learning_picks)} 个重点内容"
        reflection = "输入节奏很稳，记得顺手把学会的条目移出待看清单。"
    elif late_night_videos >= 3:
        headline = f"今天看了 {total_videos} 条视频，其中深夜刷了 {late_night_videos} 条"
        reflection = "夜深时容易被连续推荐带走，早点放下手机会更轻松。"
    elif skimmed_count > completed_count and total_videos >= 5:
        headline = f"今天划过 {skimmed_count} 条短看内容，真正看完 {completed_count} 条"
        reflection = "快速划走的视频多半没留下印象，挑一条长视频静心看完吧。"
    else:
        headline = f"今天一共看了 {total_videos} 条内容，累计约 {round(total_sec / 60, 1)} 分钟"
        reflection = "保持好奇与节制，看清时间去了哪里就已经赢过盲目滑动。"

    return {
        "date": report_date,
        "total_videos": total_videos,
        "total_minutes": round(total_sec / 60, 1),
        "learning_videos": learning_count,
        "learning_minutes": round(learning_sec / 60, 1),
        "entertainment_videos": entertainment_count,
        "entertainment_minutes": round(entertainment_sec / 60, 1),
        "general_videos": general_count,
        "general_minutes": round(general_sec / 60, 1),
        "learning_ratio": learning_ratio,
        "completed_count": completed_count,
        "viewed_count": viewed_count,
        "in_progress_count": in_progress_count,
        "suspected_reset_count": suspected_reset_count,
        "skimmed_count": skimmed_count,
        "late_night_videos": late_night_videos,
        "late_night_minutes": round(late_night_sec / 60, 1),
        "focus_score": focus_score,
        "peak_hour": peak_hour,
        "hourly_distribution": hourly,
        "top_topics": top_topics,
        "top_zones": [{"name": k, "count": v} for k, v in zone_counter.most_common(6)],
        "top_creators": top_creators,
        "highlights": {
            "headline": headline,
            "learning_picks": learning_picks,
            "half_picks": half_picks,
            "reflection": reflection,
        },
    }


def build_local_fallback_markdown(report_date: str, stats: dict[str, Any], items: list[dict[str, Any]]) -> str:
    """未配置 AI Key 时生成的简洁本地确定性日报（零外部调用）。"""
    learning_items = [
        it for it in items
        if it.get("category_type") == "learning" and it.get("watch_status") != "skimmed"
    ]
    half_items = [
        it for it in items
        if it.get("watch_status") == "in_progress" and int(it.get("duration") or 0) >= 480
    ]

    lines = [
        f"## {report_date} 观影与学习简报（本地统计版）",
        "",
        f"- 当日共记录 **{stats['total_videos']}** 条内容，估算有效观看 **{stats['total_minutes']}** 分钟。",
        f"- 精力配比：充电学习 **{stats['learning_minutes']}** 分钟（占比 **{stats['learning_ratio']}%**），放松娱乐 **{stats['entertainment_minutes']}** 分钟。",
    ]
    if stats["late_night_videos"] > 0:
        lines.append(f"- 深夜时段（23:00–05:00）观看了 **{stats['late_night_videos']}** 条内容（约 {stats['late_night_minutes']} 分钟）。")

    lines.extend(["", "### 重点学习输入"])
    if learning_items:
        for it in learning_items[:6]:
            tag = "疑似已看/回零" if it.get("watch_status") == "suspected_reset" else "有效输入"
            lines.append(f"- [{it['title']}]({it['url']})（{it.get('author_name') or '未知UP'}，{tag}）")
    else:
        lines.append("- 当日暂无判定为硬核学习的视频记录。")

    lines.extend(["", "### 防吃灰续看提示"])
    if half_items:
        for it in half_items[:4]:
            dur = max(1, int(it.get("duration") or 1))
            pct = min(99, round(max(0, int(it.get("progress") or 0)) / dur * 100))
            lines.append(f"- 《{it['title']}》已看到 {pct}%，建议抽空续看或点击「省流看要点」。")
    else:
        lines.append("- 今日暂无看到一半停下的长视频。")

    lines.extend(["", "> 提示：在「设置」中填入 DeepSeek API Key 后，可自动结合字幕与 B站官方总结提炼核心知识点。"])
    return "\n".join(lines)


def build_anti_dust_list(
    all_items: list[dict[str, Any]],
    knowledge_map: dict[str, dict[str, Any]],
    settings: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """
    生成防吃灰提醒清单：
    1. half_watched: 看到一半停下的优质长视频（>= 8 分钟且进度 10%-79%）
    2. suspected_reset: 进度显示为 0 但疑似已看/未归档的知识类视频
    3. dusty_favorites: 已收藏/投币但仍留在待吸收/待二刷中的干货
    """
    cfg = settings or {}
    long_min = int(cfg.get("long_video_min_seconds", 480))

    half_watched: list[dict[str, Any]] = []
    suspected_reset: list[dict[str, Any]] = []
    dusty_favorites: list[dict[str, Any]] = []

    for it in all_items:
        kb = knowledge_map.get(str(it["item_key"]))
        if kb and kb.get("status") in {"mastered", "dismissed"}:
            continue

        dur = int(it.get("duration") or 0)
        prog = int(it.get("progress") or 0)
        status = str(it.get("watch_status") or "")
        cat = str(it.get("category_type") or "general")
        pct = 100 if prog == -1 else (round(min(max(0, prog), dur) / dur * 100) if dur > 0 else 0)

        entry = {
            "item_key": it["item_key"],
            "bvid": it.get("bvid", ""),
            "title": it["title"],
            "author_name": it.get("author_name", ""),
            "tname": it.get("tname") or it.get("tag_name") or "",
            "topic_label": normalize_topic_name(
                str(it.get("tname") or ""),
                str(it.get("tag_name") or ""),
                str(it.get("title") or ""),
            ),
            "cover": it.get("cover", ""),
            "url": it.get("url", ""),
            "duration": dur,
            "progress": prog,
            "progress_pct": pct,
            "view_date": it.get("view_date", ""),
            "view_at": int(it.get("view_at") or 0),
            "category_type": cat,
            "watch_status": status,
            "is_fav": bool(it.get("is_fav")),
            "is_coin": bool(it.get("is_coin")),
            "knowledge_status": kb.get("status") if kb else "",
            "ai_summary": kb.get("ai_summary", "") if kb else "",
        }

        if status == "in_progress" and dur >= long_min:
            entry["reason"] = f"长视频看到 {pct}% 停下，剩余约 {max(1, round((dur - max(0, prog)) / 60))} 分钟"
            half_watched.append(entry)
        elif status == "suspected_reset" and (cat == "learning" or entry["is_fav"] or entry["is_coin"]):
            entry["reason"] = "进度显示为 0（可能看完回零或刚点开），建议确认是否已学完"
            suspected_reset.append(entry)
        elif (entry["is_fav"] or entry["is_coin"]) and cat == "learning":
            entry["reason"] = "已投币/收藏的高价值干货，尚未标记为「已掌握」"
            dusty_favorites.append(entry)

    # 优先展示知识类与近期视频
    half_watched.sort(key=lambda x: (x["category_type"] != "learning", -x["view_at"]))
    suspected_reset.sort(key=lambda x: (not (x["is_fav"] or x["is_coin"]), -x["view_at"]))
    dusty_favorites.sort(key=lambda x: -x["view_at"])

    return {
        "half_watched": half_watched[:30],
        "suspected_reset": suspected_reset[:30],
        "dusty_favorites": dusty_favorites[:30],
    }


def _calc_longest_streak(dates: set[str]) -> int:
    if not dates:
        return 0
    parsed = sorted(datetime.strptime(d, "%Y-%m-%d").date() for d in dates)
    best = 1
    cur = 1
    for i in range(1, len(parsed)):
        if (parsed[i] - parsed[i - 1]).days == 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    return best


def build_annual_report(
    items: list[dict[str, Any]],
    knowledge_items: list[dict[str, Any]],
    year: int,
    settings: dict[str, Any] | None = None,
    *,
    creator_avatars: dict[str, str] | None = None,
    popular_videos: list[dict[str, Any]] | None = None,
    platform: str = "all",
) -> dict[str, Any]:
    """构建年度可视化完整数据结构（兴趣漂移、双榜单、灵魂UP头像、热力图、热门交叉与多平台分布）。"""
    cfg = settings or {}
    avatars = creator_avatars or {}
    pop_map = {str(p.get("bvid") or ""): p for p in (popular_videos or []) if p.get("bvid")}
    ln_start = int(cfg.get("late_night_start_hour", 23))
    ln_end = int(cfg.get("late_night_end_hour", 5))

    active_dates: set[str] = set()
    daily_heatmap: dict[str, dict[str, Any]] = defaultdict(lambda: {"count": 0, "minutes": 0.0})
    hourly_counts = [0] * 24

    monthly_buckets: dict[int, dict[str, Any]] = {
        m: {
            "month": f"{m:02d}月",
            "month_num": m,
            "total_videos": 0,
            "learning_minutes": 0.0,
            "entertainment_minutes": 0.0,
            "general_minutes": 0.0,
            "zones": Counter(),
            "creators": Counter(),
        }
        for m in range(1, 13)
    }

    creator_stats: dict[str, dict[str, Any]] = {}
    zone_seconds: Counter[str] = Counter()
    zone_counts: Counter[str] = Counter()
    device_counts: Counter[str] = Counter()
    platform_counts: Counter[str] = Counter()
    platform_seconds: Counter[str] = Counter()

    total_sec = 0
    learning_sec = 0
    entertainment_sec = 0
    general_sec = 0
    late_night_count = 0
    late_night_sec = 0
    completed_count = 0
    viewed_count = 0
    total_events = 0

    spirit_food: list[dict[str, Any]] = []
    electronic_pickles: list[dict[str, Any]] = []
    rewatched: list[dict[str, Any]] = []
    popular_crossover: list[dict[str, Any]] = []

    for it in items:
        vdate = str(it.get("view_date") or "")
        if not vdate.startswith(f"{year:04d}-"):
            continue
        active_dates.add(vdate)
        est = int(it.get("estimated_watch_seconds") or 0)
        cat = str(it.get("category_type") or "general")
        status = str(it.get("watch_status") or "skimmed")
        wcount = max(1, int(it.get("watch_count") or 1))
        total_events += wcount
        device_counts[str(it.get("device_type") or "unknown")] += 1
        plat = str(it.get("platform") or "bilibili")
        platform_counts[plat] += 1
        platform_seconds[plat] += est

        hr = _hour_from_ts(int(it.get("view_at") or 0))
        hourly_counts[hr] += 1
        is_ln = _is_late_night(hr, ln_start, ln_end)
        if is_ln:
            late_night_count += 1
            late_night_sec += est

        total_sec += est
        if cat == "learning":
            learning_sec += est
        elif cat == "entertainment":
            entertainment_sec += est
        else:
            general_sec += est

        if status == "completed":
            completed_count += 1
        elif status == "viewed":
            viewed_count += 1

        daily_heatmap[vdate]["count"] += 1
        daily_heatmap[vdate]["minutes"] = round(daily_heatmap[vdate]["minutes"] + est / 60, 1)

        month_num = int(vdate[5:7])
        mb = monthly_buckets[month_num]
        mb["total_videos"] += 1
        if cat == "learning":
            mb["learning_minutes"] += est / 60
        elif cat == "entertainment":
            mb["entertainment_minutes"] += est / 60
        else:
            mb["general_minutes"] += est / 60

        zone = str(it.get("tname") or it.get("tag_name") or "未分类")
        mb["zones"][zone] += 1
        zone_counts[zone] += 1
        zone_seconds[zone] += est

        author = str(it.get("author_name") or "").strip()
        if author:
            mb["creators"][author] += 1
            author_mid = int(it.get("author_mid") or 0)
            face = str(it.get("author_face") or "") or avatars.get(str(author_mid), "") or avatars.get(author, "")
            cs = creator_stats.setdefault(
                author,
                {
                    "author_name": author,
                    "author_mid": author_mid,
                    "author_face": face,
                    "platform": plat,
                    "videos": 0,
                    "minutes": 0.0,
                    "late_night_videos": 0,
                    "coins_or_favs": 0,
                    "learning_videos": 0,
                },
            )
            if not cs["author_face"] and face:
                cs["author_face"] = face
            cs["videos"] += 1
            cs["minutes"] += est / 60
            if is_ln:
                cs["late_night_videos"] += 1
            if it.get("is_coin") or it.get("is_fav"):
                cs["coins_or_favs"] += 1
            if cat == "learning":
                cs["learning_videos"] += 1

        card = {
            "item_key": it["item_key"],
            "platform": plat,
            "bvid": str(it.get("bvid") or ""),
            "title": it["title"],
            "author_name": author,
            "tname": zone,
            "topic_label": normalize_topic_name(
                zone,
                str(it.get("tag_name") or ""),
                str(it.get("title") or ""),
            ),
            "cover": it.get("cover", ""),
            "url": it.get("url", ""),
            "view_date": vdate,
            "view_at": int(it.get("view_at") or 0),
            "duration_min": round(int(it.get("duration") or 0) / 60, 1),
            "estimated_min": round(est / 60, 1),
            "watch_count": wcount,
            "device_type": str(it.get("device_type") or "unknown"),
            "watch_status": status,
            "is_fav": bool(it.get("is_fav")),
            "is_coin": bool(it.get("is_coin")),
            "score": est + (600 if it.get("is_coin") else 0) + (600 if it.get("is_fav") else 0) + (wcount - 1) * 400,
        }
        if cat == "learning" and status != "skimmed":
            spirit_food.append(card)
        elif cat == "entertainment" and status != "skimmed":
            electronic_pickles.append(card)

        if wcount > 1:
            rewatched.append(card)

        bvid_key = str(it.get("bvid") or "")
        if bvid_key and bvid_key in pop_map:
            pinfo = pop_map[bvid_key]
            popular_crossover.append(
                {
                    **card,
                    "rank_pos": int(pinfo.get("rank_pos") or 0),
                    "rcmd_reason": str(pinfo.get("rcmd_reason") or "B站热门"),
                }
            )

    monthly_drift = []
    for m in range(1, 13):
        mb = monthly_buckets[m]
        top_zone = mb["zones"].most_common(1)[0][0] if mb["zones"] else "暂无"
        top_creator = mb["creators"].most_common(1)[0][0] if mb["creators"] else "暂无"
        monthly_drift.append(
            {
                "month": mb["month"],
                "month_num": m,
                "total_videos": mb["total_videos"],
                "learning_minutes": round(mb["learning_minutes"], 1),
                "entertainment_minutes": round(mb["entertainment_minutes"], 1),
                "general_minutes": round(mb["general_minutes"], 1),
                "top_zone": top_zone,
                "top_creator": top_creator,
            }
        )

    soul_creators = sorted(
        (
            {
                **c,
                "minutes": round(c["minutes"], 1),
            }
            for c in creator_stats.values()
        ),
        key=lambda x: (x["minutes"], x["videos"]),
        reverse=True,
    )[:12]

    spirit_food.sort(key=lambda x: x["score"], reverse=True)
    electronic_pickles.sort(key=lambda x: x["score"], reverse=True)
    rewatched.sort(key=lambda x: (x["watch_count"], x["estimated_min"]), reverse=True)

    mastered_year = [
        k for k in knowledge_items
        if k.get("status") == "mastered" and str(k.get("view_date") or "").startswith(f"{year:04d}-")
    ]
    year_kb = [k for k in knowledge_items if str(k.get("view_date") or "").startswith(f"{year:04d}-")]

    peak_hour = hourly_counts.index(max(hourly_counts)) if any(hourly_counts) else 21
    learning_ratio = round(learning_sec / total_sec * 100, 1) if total_sec > 0 else 0.0
    late_night_ratio = round(late_night_count / len(items) * 100, 1) if items else 0.0
    trackable_count = max(0, len(items) - viewed_count)
    completion_rate = round(completed_count / trackable_count * 100, 1) if trackable_count > 0 else 0.0
    device_labels = {"web": "电脑网页", "mobile": "手机 App", "pad": "平板", "tv": "电视端", "unknown": "其他终端"}
    total_dev = sum(device_counts.values()) or 1
    device_breakdown = [
        {
            "key": k,
            "label": device_labels.get(k, "其他终端"),
            "count": v,
            "ratio": round(v / total_dev * 100, 1),
        }
        for k, v in device_counts.most_common()
        if v > 0
    ]

    # 基于真实指标生成客观画像标签（不胡编）
    persona_tags: list[str] = []
    if learning_ratio >= 50:
        persona_tags.append("硬核充电型观众")
    elif learning_ratio >= 25:
        persona_tags.append("学玩平衡派")
    else:
        persona_tags.append("轻松解压下饭派")

    if late_night_ratio >= 25:
        persona_tags.append("深夜常驻夜猫子")
    elif 6 <= peak_hour <= 11:
        persona_tags.append("晨间清醒输入")
    else:
        persona_tags.append(f"{peak_hour:02d}:00 黄金档观众")

    if len(mastered_year) >= 10:
        persona_tags.append("知识闭环践行者")
    elif rewatched:
        persona_tags.append("好内容反复二刷党")

    top_zones = [
        {
            "name": name,
            "count": zone_counts[name],
            "hours": round(sec / 3600, 1),
        }
        for name, sec in zone_seconds.most_common(10)
    ]

    platform_labels = {"bilibili": "B站", "douyin": "抖音", "youtube": "油管"}
    total_plat = sum(platform_counts.values()) or 1
    platform_breakdown = [
        {
            "key": k,
            "label": platform_labels.get(k, k),
            "count": v,
            "hours": round(platform_seconds[k] / 3600, 1),
            "ratio": round(v / total_plat * 100, 1),
        }
        for k, v in platform_counts.most_common()
        if v > 0
    ]

    sorted_dates = sorted(active_dates)
    data_range = {
        "first_date": sorted_dates[0] if sorted_dates else "",
        "last_date": sorted_dates[-1] if sorted_dates else "",
    }

    return {
        "year": year,
        "platform": platform,
        "data_range": data_range,
        "summary": {
            "total_videos": len(items),
            "total_events": total_events,
            "active_days": len(active_dates),
            "longest_streak": _calc_longest_streak(active_dates),
            "total_hours": round(total_sec / 3600, 1),
            "learning_hours": round(learning_sec / 3600, 1),
            "entertainment_hours": round(entertainment_sec / 3600, 1),
            "general_hours": round(general_sec / 3600, 1),
            "learning_ratio": learning_ratio,
            "completion_rate": completion_rate,
            "completed_count": completed_count,
            "viewed_count": viewed_count,
            "rewatch_count": len(rewatched),
            "late_night_count": late_night_count,
            "late_night_ratio": late_night_ratio,
            "late_night_hours": round(late_night_sec / 3600, 1),
            "peak_hour": peak_hour,
            "knowledge_total": len(year_kb),
            "knowledge_mastered": len(mastered_year),
            "persona_tags": persona_tags,
        },
        "monthly_drift": monthly_drift,
        "top_zones": top_zones,
        "soul_creators": soul_creators,
        "spirit_food": spirit_food[:30],
        "electronic_pickles": electronic_pickles[:30],
        "rewatched": rewatched[:24],
        "popular_crossover": sorted(popular_crossover, key=lambda x: x["rank_pos"])[:15],
        "device_breakdown": device_breakdown,
        "platform_breakdown": platform_breakdown,
        "hourly_counts": hourly_counts,
        "daily_heatmap": [
            {"date": d, "count": v["count"], "minutes": v["minutes"]}
            for d, v in sorted(daily_heatmap.items())
        ],
    }


def render_standalone_annual_html(annual: dict[str, Any], user_name: str = "观影人") -> str:
    """生成离线可双击打开的单文件交互式年度报告 HTML。"""
    year = annual["year"]
    plat = str(annual.get("platform") or "all")
    plat_brand = {"all": "回响", "bilibili": "哔哩回响", "douyin": "抖音回响", "youtube": "油管回响"}.get(plat, "回响")
    s = annual["summary"]
    safe_user = html.escape(user_name or "观影人")

    max_month_min = max(
        [m["learning_minutes"] + m["entertainment_minutes"] + m["general_minutes"] for m in annual["monthly_drift"]]
        or [1.0]
    )

    month_bars_html = []
    for m in annual["monthly_drift"]:
        total_m = m["learning_minutes"] + m["entertainment_minutes"] + m["general_minutes"]
        learn_h = round((m["learning_minutes"] / max_month_min) * 140) if max_month_min > 0 else 0
        ent_h = round(((m["entertainment_minutes"] + m["general_minutes"]) / max_month_min) * 140) if max_month_min > 0 else 0
        month_bars_html.append(
            f"""
            <div class="m-col" title="{m['month']}：充电 {m['learning_minutes']} 分钟 / 放松 {round(m['entertainment_minutes'] + m['general_minutes'], 1)} 分钟｜最常看：{html.escape(m['top_zone'])}">
              <div class="m-stack">
                <div class="m-bar ent" style="height:{ent_h}px"></div>
                <div class="m-bar learn" style="height:{learn_h}px"></div>
              </div>
              <div class="m-label">{m['month']}</div>
              <div class="m-zone">{html.escape(m['top_zone'][:4])}</div>
            </div>
            """
        )

    def _render_rank_list(rows: list[dict[str, Any]], empty_text: str) -> str:
        if not rows:
            return f'<p class="muted">{html.escape(empty_text)}</p>'
        out = []
        for idx, r in enumerate(rows, 1):
            title = html.escape(str(r["title"]))
            author = html.escape(str(r.get("author_name") or "未知 UP 主"))
            url = html.escape(str(r.get("url") or "#"))
            mins = r.get("estimated_min", 0)
            out.append(
                f"""
                <li class="rank-row">
                  <span class="rank-idx">{idx:02d}</span>
                  <div class="rank-main">
                    <a href="{url}" target="_blank" rel="noreferrer">{title}</a>
                    <div class="rank-sub">{author} · {html.escape(str(r.get('tname') or ''))}</div>
                  </div>
                  <span class="rank-num">{mins} 分钟</span>
                </li>
                """
            )
        return "<ol class='rank-list'>" + "".join(out) + "</ol>"

    creator_rows = []
    for idx, c in enumerate(annual["soul_creators"][:8], 1):
        creator_rows.append(
            f"""
            <div class="creator-card">
              <div class="creator-top">
                <span class="rank-idx">{idx:02d}</span>
                <strong>{html.escape(c['author_name'])}</strong>
              </div>
              <div class="creator-meta">
                <span>{c['videos']} 个视频</span>
                <span>{c['minutes']} 分钟</span>
                <span>深夜 {c['late_night_videos']} 次</span>
              </div>
            </div>
            """
        )

    tags_html = "".join(f"<span class='tag'>{html.escape(t)}</span>" for t in s["persona_tags"])

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{plat_brand} · {year} 年度报告（{safe_user}）</title>
  <style>
    :root {{
      --bg: #F5F5F7;
      --surface: #FFFFFF;
      --text: #1D1D1F;
      --muted: #6E6E73;
      --line: rgba(0, 0, 0, 0.06);
      --accent: #0071E3;
      --ent: #A1A1A6;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0A0A0D;
        --surface: #141418;
        --text: #F5F5F7;
        --muted: #8E8E93;
        --line: rgba(255, 255, 255, 0.08);
        --accent: #2997FF;
        --ent: #48484A;
      }}
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
      padding: 48px 24px 64px;
      font-variant-numeric: tabular-nums;
    }}
    .wrap {{ max-width: 1080px; margin: 0 auto; display: grid; gap: 24px; }}
    .hero {{
      background: var(--surface);
      border-radius: 20px;
      padding: 36px 32px;
      border: 1px solid var(--line);
    }}
    .eyebrow {{ font-size: 13px; letter-spacing: 0.06em; color: var(--muted); text-transform: uppercase; }}
    h1 {{ font-size: 36px; font-weight: 600; letter-spacing: -0.02em; margin-top: 8px; }}
    .sub {{ color: var(--muted); margin-top: 8px; font-size: 15px; }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }}
    .tag {{
      font-size: 13px; padding: 4px 12px; border-radius: 999px;
      background: var(--bg); color: var(--text); border: 1px solid var(--line);
    }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }}
    .card {{
      background: var(--surface); border-radius: 16px; padding: 24px;
      border: 1px solid var(--line);
    }}
    .kpi-label {{ font-size: 13px; color: var(--muted); }}
    .kpi-val {{ font-size: 30px; font-weight: 600; margin-top: 8px; letter-spacing: -0.02em; }}
    .kpi-sub {{ font-size: 13px; color: var(--muted); margin-top: 4px; }}
    h2 {{ font-size: 20px; font-weight: 600; margin-bottom: 16px; letter-spacing: -0.01em; }}
    .drift-chart {{
      display: grid; grid-template-columns: repeat(12, 1fr); gap: 8px; align-items: end;
      padding-top: 16px;
    }}
    .m-col {{ display: flex; flex-direction: column; align-items: center; gap: 6px; }}
    .m-stack {{ height: 150px; display: flex; flex-direction: column; justify-content: flex-end; gap: 2px; width: 100%; max-width: 32px; }}
    .m-bar {{ border-radius: 4px; width: 100%; transition: opacity 0.2s; }}
    .m-bar.learn {{ background: var(--accent); }}
    .m-bar.ent {{ background: var(--ent); }}
    .m-label {{ font-size: 12px; color: var(--text); }}
    .m-zone {{ font-size: 11px; color: var(--muted); }}
    .legend {{ display: flex; gap: 16px; font-size: 13px; color: var(--muted); margin-bottom: 8px; }}
    .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }}
    .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
    .rank-list {{ list-style: none; display: grid; gap: 12px; }}
    .rank-row {{
      display: grid; grid-template-columns: 28px 1fr auto; gap: 12px; align-items: baseline;
      padding-bottom: 12px; border-bottom: 1px solid var(--line);
    }}
    .rank-row:last-child {{ border-bottom: none; padding-bottom: 0; }}
    .rank-idx {{ font-family: ui-monospace, Consolas, monospace; font-size: 12px; color: var(--muted); }}
    .rank-main a {{ color: var(--text); text-decoration: none; font-weight: 500; font-size: 14px; }}
    .rank-main a:hover {{ color: var(--accent); }}
    .rank-sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
    .rank-num {{ font-size: 13px; color: var(--muted); white-space: nowrap; }}
    .creators-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}
    .creator-card {{ background: var(--bg); border-radius: 12px; padding: 16px; }}
    .creator-top {{ display: flex; gap: 8px; align-items: baseline; font-size: 14px; }}
    .creator-meta {{ display: flex; flex-wrap: wrap; gap: 8px; font-size: 12px; color: var(--muted); margin-top: 8px; }}
    .muted {{ color: var(--muted); font-size: 14px; }}
    footer {{ text-align: center; font-size: 12px; color: var(--muted); padding-top: 16px; }}
    @media (max-width: 860px) {{
      .kpi-grid, .creators-grid {{ grid-template-columns: repeat(2, 1fr); }}
      .two-col {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <main class="wrap">
    <section class="hero">
      <div class="eyebrow">WATCH-ECHO · {year} ANNUAL REPORT</div>
      <h1>{safe_user} 的 {year} 年{plat_brand}</h1>
      <p class="sub">由本地历史记录档案离线生成，共跨越 {s['active_days']} 个活跃日，最长连续陪伴 {s['longest_streak']} 天。</p>
      <div class="tags">{tags_html}</div>
    </section>

    <section class="kpi-grid">
      <div class="card">
        <div class="kpi-label">年度观看总量</div>
        <div class="kpi-val">{s['total_videos']}</div>
        <div class="kpi-sub">累计观看事件 {s['total_events']} 次 · 完播 {s['completed_count']} 条</div>
      </div>
      <div class="card">
        <div class="kpi-label">估算投入时长</div>
        <div class="kpi-val">{s['total_hours']} 小时</div>
        <div class="kpi-sub">充电 {s['learning_hours']}h · 放松 {s['entertainment_hours']}h</div>
      </div>
      <div class="card">
        <div class="kpi-label">充电学习占比</div>
        <div class="kpi-val">{s['learning_ratio']}%</div>
        <div class="kpi-sub">知识库沉淀 {s['knowledge_total']} 条 · 已掌握 {s['knowledge_mastered']} 条</div>
      </div>
      <div class="card">
        <div class="kpi-label">黄金观看时段</div>
        <div class="kpi-val">{s['peak_hour']:02d}:00</div>
        <div class="kpi-sub">深夜（23:00–05:00）占比 {s['late_night_ratio']}%</div>
      </div>
    </section>

    <section class="card">
      <h2>年度兴趣漂移时间轴</h2>
      <div class="legend">
        <span><i class="dot" style="background:var(--accent)"></i>充电学习</span>
        <span><i class="dot" style="background:var(--ent)"></i>娱乐与日常</span>
      </div>
      <div class="drift-chart">{"".join(month_bars_html)}</div>
    </section>

    <section class="two-col">
      <div class="card">
        <h2>年度精神食粮（学习输入 Top 10）</h2>
        {_render_rank_list(annual["spirit_food"], "本年度暂无学习分类记录。")}
      </div>
      <div class="card">
        <h2>年度电子榨菜（解压放松 Top 10）</h2>
        {_render_rank_list(annual["electronic_pickles"], "本年度暂无娱乐分类记录。")}
      </div>
    </section>

    <section class="card">
      <h2>年度灵魂创作者</h2>
      <div class="creators-grid">{"".join(creator_rows) if creator_rows else "<p class='muted'>暂无创作者数据</p>"}</div>
    </section>

    <footer>
      本页面由开源工具 回响（watch-echo）纯本地离线生成，不包含任何网络追踪脚本。
    </footer>
  </main>
</body>
</html>
"""

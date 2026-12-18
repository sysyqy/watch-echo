"""观看状态分级与分类引擎：妥善处理 progress=-1 已看完与 progress=0 回零防误杀。"""

from __future__ import annotations

from typing import Any

# 知识/学习类常见分区与标题关键词
LEARNING_ZONES = {
    "知识", "科技", "数码", "科学科普", "社科·法律·心理", "人文历史", "财经商业",
    "校园学习", "职业职场", "设计·创意", "野生技能协会", "计算机技术", "软件应用",
    "人工智能", "极客DIY", "纪录片", "公开课", "课程", "科学", "技术", "编程",
    "物理", "数学", "英语", "金融", "历史", "心理学", "商业", "生产力", "效率",
}

LEARNING_TITLE_KEYWORDS = (
    "教程", "入门", "实战", "原理", "解析", "精讲", "源码", "架构", "算法", "课程",
    "指南", "手册", "复盘", "方法论", "深度", "科普", "论文", "全流程", "从零",
    "python", "rust", "typescript", "react", "fastapi", "docker", "linux", "git",
    "llm", "agent", "ai", "deepseek", "prompt", "workflow", "数学", "英语", "经济学",
    "财报", "剪辑", "摄影", "调色", "达芬奇", "blender", "figma", "sql",
)

ENTERTAINMENT_ZONES = {
    "游戏", "鬼畜", "娱乐", "影视", "番剧", "国创", "搞笑", "日常", "生活",
    "美食", "动物圈", "音乐", "舞蹈", "运动", "时尚", "汽车", "动画", "综艺",
    "单机游戏", "电子竞技", "网络游戏", "手机游戏", "Vlog", "沙雕", "直播",
}


def classify_category(title: str, tname: str = "", tag_name: str = "", business: str = "archive") -> str:
    """将视频分为 learning（精神食粮/硬核输入）、entertainment（电子榨菜/娱乐）或 general。"""
    if business in {"live", "pgc"}:
        return "entertainment"

    combined_zone = f"{tname} {tag_name}".strip()
    for z in LEARNING_ZONES:
        if z in combined_zone:
            return "learning"

    # 明确落在娱乐/美食/游戏/生活等分区时优先归为 entertainment，避免“烤冷面教程/游戏攻略指南”误判为硬核学习
    for z in ENTERTAINMENT_ZONES:
        if z in combined_zone:
            return "entertainment"

    lower_title = title.lower()
    if any(kw in lower_title for kw in LEARNING_TITLE_KEYWORDS):
        return "learning"

    return "general"


def classify_watch_status(
    *,
    duration: int,
    progress: int,
    category_type: str,
    is_fav: bool = False,
    is_coin: bool = False,
    is_like: bool = False,
    long_video_min_seconds: int = 480,
    skimmed_max_seconds: int = 30,
) -> tuple[str, int]:
    """
    识别观看状态并估算有效观看秒数。

    特别处理 B站接口特性：
    - progress == -1：官方明确表示「已看完」
    - progress == 0：可能是刚点开，也可能是看完后被用户拖回开头或自动重置；
      对知识类/长视频/有互动的视频不直接误杀，标为 suspected_reset（疑似已看/回零）。
    """
    dur = max(0, int(duration or 0))
    prog = int(progress or 0)
    has_positive_signal = bool(is_fav or is_coin or is_like)

    if prog == -1:
        return "completed", dur if dur > 0 else 180

    if prog == -2:
        # 无进度数据源按已浏览记账，不虚构 100% 完播进度
        return "viewed", min(dur, max(20, int(dur * 0.4))) if dur > 0 else 45

    if dur > 0:
        clamped = min(max(0, prog), dur)
        ratio = clamped / dur
        if ratio >= 0.80:
            return "completed", clamped
        if prog == 0:
            if category_type == "learning" or has_positive_signal or dur >= long_video_min_seconds:
                # 疑似看完回零或稍后待看，保守估算 35% 时长防统计暴涨，同时保留知识库候选项
                return "suspected_reset", min(dur, max(60, int(dur * 0.35)))
            return "skimmed", min(dur, 15)
        if clamped <= skimmed_max_seconds and not has_positive_signal and ratio < 0.25:
            return "skimmed", clamped
        if dur >= long_video_min_seconds and 0.10 <= ratio < 0.80:
            return "in_progress", clamped
        if ratio >= 0.35 or clamped >= 120:
            return "in_progress", clamped
        return "skimmed", clamped

    # 无时长字段（如直播、专栏或残缺导入数据）
    if prog > skimmed_max_seconds:
        return "in_progress", prog
    if category_type == "learning" or has_positive_signal:
        return "suspected_reset", 120
    return "skimmed", max(0, prog)


def enrich_classification(item: dict[str, Any], settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """为标准化历史记录补齐 category_type、watch_status 与 estimated_watch_seconds。"""
    cfg = settings or {}
    category = classify_category(
        title=str(item.get("title") or ""),
        tname=str(item.get("tname") or ""),
        tag_name=str(item.get("tag_name") or ""),
        business=str(item.get("business") or "archive"),
    )
    status, est_sec = classify_watch_status(
        duration=int(item.get("duration") or 0),
        progress=int(item.get("progress") or 0),
        category_type=category,
        is_fav=bool(item.get("is_fav")),
        is_coin=bool(item.get("is_coin")),
        is_like=bool(item.get("is_like")),
        long_video_min_seconds=int(cfg.get("long_video_min_seconds", 480)),
        skimmed_max_seconds=int(cfg.get("skimmed_max_seconds", 30)),
    )
    item["category_type"] = category
    item["watch_status"] = status
    item["estimated_watch_seconds"] = est_sec
    return item


def should_enter_knowledge_inbox(item: dict[str, Any]) -> tuple[bool, str]:
    """判断视频是否推荐进入知识收件箱，并返回置信度（high / needs_confirm）。"""
    category = str(item.get("category_type") or "general")
    status = str(item.get("watch_status") or "skimmed")
    has_signal = bool(item.get("is_fav") or item.get("is_coin"))

    if status == "viewed":
        return (True, "needs_confirm") if has_signal else (False, "low")
    if category == "learning":
        if status == "completed" or has_signal:
            return True, "high"
        if status in {"in_progress", "suspected_reset"}:
            return True, "needs_confirm"
    elif has_signal and status in {"completed", "suspected_reset"}:
        return True, "needs_confirm"
    return False, "low"

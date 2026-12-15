"""分析模块导出。"""

from bili_echo.analytics.classifier import (
    classify_category,
    classify_watch_status,
    enrich_classification,
    should_enter_knowledge_inbox,
)
from bili_echo.analytics.demo_data import generate_demo_history
from bili_echo.analytics.reports import (
    build_annual_report,
    build_anti_dust_list,
    build_daily_stats,
    build_local_fallback_markdown,
    render_standalone_annual_html,
)

__all__ = [
    "build_annual_report",
    "build_anti_dust_list",
    "build_daily_stats",
    "build_local_fallback_markdown",
    "classify_category",
    "classify_watch_status",
    "enrich_classification",
    "generate_demo_history",
    "render_standalone_annual_html",
    "should_enter_knowledge_inbox",
]

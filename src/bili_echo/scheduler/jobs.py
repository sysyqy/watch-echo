"""本地定时调度器：自动巡检 Cookie 续期、后台增量拉取历史与每日定时出报。"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bili_echo.service import BiliEchoService

logger = logging.getLogger("bili_echo.scheduler")
CN_TZ = timezone(timedelta(hours=8))


class BackgroundSchedulerService:
    """运行在本地 FastAPI 进程内的轻量后台调度器。"""

    def __init__(self, service: BiliEchoService) -> None:
        self.service = service
        self.scheduler = AsyncIOScheduler(timezone=CN_TZ)
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self.reschedule()
        self.scheduler.start()
        self._started = True

    def stop(self) -> None:
        if self._started:
            self.scheduler.shutdown(wait=False)
            self._started = False

    def reschedule(self) -> None:
        settings = self.service.db.get_settings()
        interval_min = max(15, int(settings.get("interval_minutes", 180)))
        report_hour = int(settings.get("daily_report_hour", 22))
        report_min = int(settings.get("daily_report_minute", 30))

        self.scheduler.add_job(
            self._job_sync_history,
            trigger="interval",
            minutes=interval_min,
            id="bili_incremental_sync",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self._job_daily_report,
            trigger="cron",
            hour=report_hour,
            minute=report_min,
            id="bili_daily_report",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    async def _job_sync_history(self) -> None:
        consent = self.service.db.get_consent_status()
        settings = self.service.db.get_settings()
        if not consent["accepted"] or not settings.get("auto_sync_enabled", True):
            return
        if not self.service.auth.get_public_status().get("logged_in"):
            return
        try:
            await self.service.run_bilibili_sync(full_backfill=False)
        except Exception as exc:
            logger.warning("定时同步未完成：%s", exc)

    async def _job_daily_report(self) -> None:
        consent = self.service.db.get_consent_status()
        if not consent["accepted"]:
            return
        today = datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")
        try:
            await self.service.generate_daily_report(today, enrich_content=True)
        except Exception as exc:
            logger.warning("定时生成日报未完成：%s", exc)

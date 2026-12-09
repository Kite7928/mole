"""SQLite 本地模式下的进程内热点定时抓取。

Redis/ARQ 不可用时，API 进程自己每 10 分钟抓一轮热点，保证不装 Docker
也能自动更新热点。只适用于单进程部署；生产多 worker 仍应使用 ARQ Worker。
"""

from __future__ import annotations

import asyncio

from ..core.config import settings
from ..core.logger import logger
from .tasks.hotspot_tasks import fetch_and_persist_hotspots


class InProcessHotspotScheduler:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stopping = False

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.running or not settings.INPROCESS_CRON_ENABLED:
            return
        self._stopping = False
        self._task = asyncio.create_task(self._loop(), name="inprocess-hotspot-cron")
        logger.info(
            "进程内热点定时抓取已启动（每 %s 秒）",
            settings.INPROCESS_CRON_INTERVAL_SECONDS,
        )

    async def stop(self) -> None:
        self._stopping = True
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        logger.info("进程内热点定时抓取已停止")

    async def _loop(self) -> None:
        # 让应用先完成启动；首次抓取失败不影响 API 可用性。
        await asyncio.sleep(5)
        while not self._stopping:
            try:
                await fetch_and_persist_hotspots({})
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("进程内热点抓取失败")
            await asyncio.sleep(settings.INPROCESS_CRON_INTERVAL_SECONDS)


inprocess_hotspot_scheduler = InProcessHotspotScheduler()

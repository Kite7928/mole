"""热点抓取与持久化的 ARQ 任务。

任务函数签名遵循 tasks 包约定,第一个参数为 ctx: dict。
cron 定时触发与 API 手动 refresh 共用此任务,靠 (source, title) upsert 保证幂等。
"""

from __future__ import annotations

from typing import Any, Dict

from ...core.database import async_session_maker
from ...core.logger import logger
from ..hotspot_service import hotspot_service


async def fetch_and_persist_hotspots(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """抓取全部来源热点并落库。

    步骤:
    1. 调用 hotspot_service.fetch_all_hotspots() 抓取各来源(内部已并发+超时兜底)
    2. 在独立会话内 persist_hotspots 落库(upsert + 趋势聚合)

    幂等性:靠 Hotspot 的 (source, title) 唯一约束,重复执行不产生重复行。

    Returns:
        持久化统计 {"inserted", "updated", "deactivated", "trends"}
    """
    results = await hotspot_service.fetch_all_hotspots()
    async with async_session_maker() as session:
        stat = await hotspot_service.persist_hotspots(session, results)
    logger.info("热点持久化完成: %s", stat)
    return stat


# 任务名标记:供 task_queue.submit(func=...) 兼容路径识别注册名
fetch_and_persist_hotspots._task_name_ = "fetch_and_persist_hotspots"  # type: ignore[attr-defined]

"""
ARQ 任务注册中心。

约定:
- 每个任务函数第一个参数为 `ctx: dict`(ARQ 传入的上下文,含 redis/job_id/enqueue_time 等)
- 任务函数尽量幂等,便于重试
- 任务实现按业务域拆分到子模块,worker 通过 TASK_FUNCTIONS 列表统一注册
"""

from __future__ import annotations

from .article_tasks import generate_article
from .hotspot_tasks import fetch_and_persist_hotspots

# 所有任务函数,worker 启动时注册到 ARQ
TASK_FUNCTIONS = [
    generate_article,
    fetch_and_persist_hotspots,
]

__all__ = ["TASK_FUNCTIONS", "generate_article", "fetch_and_persist_hotspots"]

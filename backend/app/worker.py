"""
ARQ Worker 入口。

启动方式(独立进程,与 FastAPI 分离):
    cd backend && arq app.worker.WorkerSettings

任务函数注册在 services/tasks/ 包内,通过 TASK_FUNCTIONS 统一挂载。
Redis 连接沿用 settings.REDIS_URL,与 API 进程共享同一队列。
"""

from __future__ import annotations

from arq import cron
from arq.connections import RedisSettings

from .core.config import settings
from .core.logger import logger
from .services.tasks import TASK_FUNCTIONS, fetch_and_persist_hotspots


async def startup(ctx: dict) -> None:
    """Worker 启动钩子:按需初始化数据库结构。

    与 main.py 的 lifespan 保持一致:仅在本地开发开关 LOCAL_DEV_DB_BOOTSTRAP
    打开时才建表;生产/团队环境的表结构由 alembic upgrade head 维护,
    此时 init_db() 会主动抛错,因此这里必须条件调用,否则 worker 无法启动。
    """
    if settings.LOCAL_DEV_DB_BOOTSTRAP:
        from .core.database import init_db

        await init_db()
        logger.info("ARQ Worker 本地开发数据库初始化完成")
    else:
        logger.info("ARQ Worker 跳过自动建表;数据库结构由 Alembic 迁移维护")

    logger.info("ARQ Worker 已启动,注册任务: %s", [f.__name__ for f in TASK_FUNCTIONS])


async def shutdown(ctx: dict) -> None:
    """Worker 关闭钩子:释放数据库连接与抓取资源。"""
    from .core.database import close_db
    from .services.hotspot_service import hotspot_service

    # cron 抓取会用到 hotspot_service 的 HTTP 客户端与线程池,一并释放避免泄漏
    try:
        await hotspot_service.close()
    except Exception as e:  # noqa: BLE001
        logger.warning("关闭 hotspot_service 失败: %s", e)

    await close_db()
    logger.info("ARQ Worker 已关闭")


def _redis_settings() -> RedisSettings:
    """解析 REDIS_URL；失败时给出可操作的中文提示。"""
    try:
        return RedisSettings.from_dsn(settings.REDIS_URL)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"REDIS_URL 无效: {settings.REDIS_URL}。请检查 backend/.env 或环境变量。"
        ) from exc


class WorkerSettings:
    """ARQ Worker 配置。"""

    functions = TASK_FUNCTIONS
    # 定时任务:每 10 分钟抓取一轮热点并落库;worker 启动时立即先抓一次,避免空库
    cron_jobs = [
        cron(
            fetch_and_persist_hotspots,
            minute={0, 10, 20, 30, 40, 50},
            run_at_startup=True,
        ),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _redis_settings()
    # 结果保留 1 小时,与 tasks 内进度键 TTL 一致
    keep_result = 3600
    # 单 worker 并发任务数
    max_jobs = 10
    # 任务超时(生成长文可能较慢)
    job_timeout = 600
    # 允许 job.abort() 取消任务
    allow_abort_jobs = True

"""
ARQ 任务队列门面
- 底层使用 ARQ + Redis,任务持久化,进程重启不丢
- 对外保持与原 AsyncTaskQueue 一致的 API,业务代码零改动迁移
- 任务实现集中在 services/tasks/ 包内,通过 TASK_REGISTRY 注册

设计要点:
1. submit()/add_task() 返回 ARQ job_id,以 str 形式与旧接口兼容
2. 定时任务通过 arq 的 defer_until/defer_by 实现,替代自研调度器
3. get_task_status() 从 ARQ 的结果存储读取,统一状态语义
4. 客户端连接懒加载 + 单例复用,避免每次调用创建连接
"""

from __future__ import annotations

import time
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from arq.jobs import Job, JobStatus as ArqJobStatus

from ..core.config import settings
from ..core.logger import logger


class TaskStatus(str, Enum):
    """任务状态枚举,与旧版保持字面量兼容"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _redis_settings_from_url(url: str) -> RedisSettings:
    """将 redis://host:port/db 解析为 ARQ 需要的 RedisSettings。"""
    return RedisSettings.from_dsn(url)


def _map_arq_status(status: Optional[ArqJobStatus]) -> TaskStatus:
    """ARQ 状态 → 项目内 TaskStatus 语义。"""
    if status is None:
        return TaskStatus.PENDING
    mapping = {
        ArqJobStatus.deferred: TaskStatus.PENDING,
        ArqJobStatus.queued: TaskStatus.PENDING,
        ArqJobStatus.in_progress: TaskStatus.RUNNING,
        ArqJobStatus.complete: TaskStatus.COMPLETED,
        ArqJobStatus.not_found: TaskStatus.FAILED,
    }
    return mapping.get(status, TaskStatus.PENDING)


class TaskQueueFacade:
    """ARQ 任务队列门面,替代原自研 AsyncTaskQueue。"""

    def __init__(self) -> None:
        self._redis: Optional[ArqRedis] = None
        self._redis_settings = _redis_settings_from_url(settings.REDIS_URL)

    async def _create_redis(self, redis_settings: RedisSettings) -> ArqRedis:
        try:
            return await create_pool(redis_settings)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "无法连接 Redis（ARQ 任务队列依赖）。"
                f"当前 REDIS_URL={settings.REDIS_URL}。"
                "本地 SQLite 模式会自动改用进程内定时抓取；"
                "需要 ARQ 队列时执行: docker compose up -d redis"
            ) from exc

    async def _get_redis(self) -> ArqRedis:
        """惰性获取 ARQ Redis 连接。"""
        if self._redis is None:
            self._redis = await self._create_redis(self._redis_settings)
            logger.info("ARQ Redis 连接池已创建")
        return self._redis

    async def start(self) -> None:
        """兼容旧接口的启动钩子:预热 Redis 连接。真正的 worker 独立进程运行。

        启动探测不做重试并缩短连接超时：Redis 未运行时 arq 默认 5 次重试会在
        Windows 上产生十余秒等待，直接快速降级到本地模式即可；正常入队仍使用完整重试。
        """
        if self._redis is None:
            self._redis = await self._create_redis(
                replace(self._redis_settings, conn_retries=0, conn_timeout=0.2)
            )
            logger.info("ARQ Redis 连接池已创建")

    async def stop(self) -> None:
        """释放 Redis 连接池。"""
        if self._redis is not None:
            await self._redis.close()
            self._redis = None
            logger.info("ARQ Redis 连接池已释放")

    async def submit(
        self,
        name: str,
        func: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """立即提交任务。

        与旧版兼容:传入 func 时通过 `_task_name_` 元数据识别注册名。
        对新代码建议直接使用 enqueue(task_name, *args, **kwargs)。
        """
        task_name = getattr(func, "_task_name_", None) or func.__name__
        return await self.enqueue(task_name, *args, _display_name=name, **kwargs)

    async def enqueue(
        self,
        task_name: str,
        *args: Any,
        _display_name: Optional[str] = None,
        _defer_until: Optional[datetime] = None,
        _job_id: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        """向 ARQ 提交任务。

        Args:
            task_name: 已注册的任务名(在 worker 的 functions 列表中)
            *args: 任务位置参数
            _display_name: 展示用名称,存入任务元数据
            _defer_until: 延时到指定时间执行(定时任务)
            _job_id: 自定义 job_id,不传则自动生成 UUID
            **kwargs: 任务关键字参数

        Returns:
            ARQ job_id
        """
        redis = await self._get_redis()
        job_id = _job_id or str(uuid.uuid4())

        job = await redis.enqueue_job(
            task_name,
            *args,
            _job_id=job_id,
            _defer_until=_defer_until,
            **kwargs,
        )

        if job is None:
            raise RuntimeError(f"ARQ 任务入队失败: {task_name} (job_id={job_id})")

        logger.info(
            "任务 %s (%s) 已入队,job_id=%s",
            _display_name or task_name,
            task_name,
            job_id,
        )
        return job_id

    async def add_task(
        self,
        task_id: str,
        task_type: str,
        params: Dict[str, Any],
        scheduled_at: Optional[float] = None,
    ) -> str:
        """兼容旧版的定时任务入口。

        `task_type` 映射到已注册的 ARQ 任务名(如 "publish"),
        `params` 作为单一 dict 参数传给任务函数。
        """
        defer_until: Optional[datetime] = None
        if scheduled_at is not None and scheduled_at > time.time():
            defer_until = datetime.fromtimestamp(scheduled_at, tz=timezone.utc)

        return await self.enqueue(
            task_type,
            params,
            _job_id=task_id,
            _defer_until=defer_until,
        )

    async def get_task(self, task_id: str) -> Optional[Job]:
        """获取 ARQ Job 对象(供进阶查询使用)。"""
        redis = await self._get_redis()
        return Job(task_id, redis)

    async def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """查询任务状态,格式与旧 Task.to_dict() 保持兼容。"""
        redis = await self._get_redis()
        job = Job(task_id, redis)
        arq_status = await job.status()

        if arq_status == ArqJobStatus.not_found:
            return None

        status = _map_arq_status(arq_status)

        info: Dict[str, Any] = {
            "id": task_id,
            "name": task_id,
            "status": status.value,
            "progress": 100 if status == TaskStatus.COMPLETED else 0,
            "progress_message": "",
            "result": None,
            "error": None,
            "created_at": None,
            "started_at": None,
            "completed_at": None,
            "duration": None,
        }

        try:
            job_info = await job.info()
            if job_info is not None:
                info["name"] = job_info.function or task_id
                if job_info.enqueue_time:
                    info["created_at"] = job_info.enqueue_time.timestamp()
        except Exception as e:  # noqa: BLE001
            logger.debug("获取 job.info 失败,可能任务已过期: %s", e)

        if status == TaskStatus.COMPLETED:
            try:
                result_info = await job.result_info()
                if result_info is not None:
                    info["result"] = result_info.result
                    info["error"] = (
                        str(result_info.result)
                        if not result_info.success
                        else None
                    )
                    if not result_info.success:
                        info["status"] = TaskStatus.FAILED.value
                    if result_info.start_time:
                        info["started_at"] = result_info.start_time.timestamp()
                    if result_info.finish_time:
                        info["completed_at"] = result_info.finish_time.timestamp()
                    if result_info.start_time and result_info.finish_time:
                        info["duration"] = (
                            result_info.finish_time - result_info.start_time
                        ).total_seconds()
            except Exception as e:  # noqa: BLE001
                logger.debug("获取 job.result_info 失败: %s", e)

        return info

    async def cancel_task(self, task_id: str) -> bool:
        """取消尚未执行的任务(ARQ 只能取消 deferred/queued 状态)。"""
        redis = await self._get_redis()
        job = Job(task_id, redis)
        try:
            aborted = await job.abort(timeout=1.0)
            return bool(aborted)
        except Exception as e:  # noqa: BLE001
            logger.warning("取消任务 %s 失败: %s", task_id, e)
            return False

    async def list_tasks(
        self,
        status: Optional[TaskStatus] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """列出队列内任务。

        ARQ 未内置全量任务列表接口,这里返回队列内等待中的任务快照。
        历史任务需从结果存储中扫描(键前缀 arq:result:)。
        """
        redis = await self._get_redis()
        result: List[Dict[str, Any]] = []

        # 队列内等待中的任务
        try:
            queued_ids = await redis.queued_jobs()
            for job in queued_ids[:limit]:
                item = {
                    "id": job.job_id,
                    "name": job.function,
                    "status": TaskStatus.PENDING.value,
                    "progress": 0,
                    "progress_message": "",
                    "result": None,
                    "error": None,
                    "created_at": (
                        job.enqueue_time.timestamp() if job.enqueue_time else None
                    ),
                    "started_at": None,
                    "completed_at": None,
                    "duration": None,
                }
                if status is None or status == TaskStatus.PENDING:
                    result.append(item)
        except Exception as e:  # noqa: BLE001
            logger.debug("读取 queued_jobs 失败: %s", e)

        return result[:limit]

    async def get_stats(self) -> Dict[str, Any]:
        """获取队列统计信息。"""
        redis = await self._get_redis()
        try:
            queued_jobs = await redis.queued_jobs()
            queue_size = len(queued_jobs)
        except Exception:  # noqa: BLE001
            queue_size = 0

        return {
            "queue_size": queue_size,
            "backend": "arq",
            "redis_url": settings.REDIS_URL,
        }

    async def clean_old_tasks(self, max_age: int = 86400) -> int:
        """ARQ 的结果 TTL 由 worker 配置管理,此接口保留为空操作以兼容旧调用。"""
        logger.debug("clean_old_tasks 由 ARQ worker 的 keep_result 参数管理,此调用为 no-op")
        return 0


# 全局单例
task_queue = TaskQueueFacade()


async def initialize_task_queue() -> None:
    """FastAPI 启动时预热 Redis 连接。"""
    await task_queue.start()


async def close_task_queue() -> None:
    """FastAPI 关闭时释放连接池。"""
    await task_queue.stop()

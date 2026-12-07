"""
数据库连接层
- 主库:PostgreSQL(生产/团队)
- 兜底:SQLite(纯本地单人开发)
根据 DATABASE_URL 前缀自动选择驱动参数,不需要业务代码感知。
"""
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from typing import AsyncGenerator
from contextlib import asynccontextmanager
from .config import settings
import os


def _prepare_engine_kwargs(db_url: str) -> dict:
    """按数据库类型返回合适的引擎参数。"""
    kwargs: dict = {
        "echo": settings.DEBUG,
        "pool_pre_ping": True,
    }

    if db_url.startswith("sqlite"):
        # SQLite 不支持 pool_size/max_overflow,只保留 pool_recycle 兜底
        kwargs["pool_recycle"] = settings.DB_POOL_RECYCLE
        # 确保 SQLite 数据库目录存在
        if ":///" in db_url:
            db_path = db_url.split(":///", 1)[1]
            if db_path and db_path != ":memory:":
                db_dir = os.path.dirname(db_path)
                if db_dir and not os.path.exists(db_dir):
                    os.makedirs(db_dir, exist_ok=True)
    else:
        # PostgreSQL:启用连接池,读写并发不再受单文件锁限制
        kwargs.update(
            pool_size=settings.DB_POOL_SIZE,
            max_overflow=settings.DB_MAX_OVERFLOW,
            pool_recycle=settings.DB_POOL_RECYCLE,
        )

    return kwargs


engine = create_async_engine(
    settings.DATABASE_URL,
    **_prepare_engine_kwargs(settings.DATABASE_URL),
)

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        """SQLite 本地模式：WAL + 忙等待，降低后台抓取与页面写入的锁冲突。"""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# 向后兼容:部分历史代码与测试仍使用 `async_session`
async_session = async_session_maker

Base = declarative_base()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖注入用的数据库会话获取器。"""
    async with async_session_maker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """非依赖注入场景下的会话上下文管理器。"""
    async with async_session_maker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Create tables only when an explicit local-development switch is enabled."""
    if not settings.LOCAL_DEV_DB_BOOTSTRAP:
        raise RuntimeError("数据库结构必须通过 alembic upgrade head 创建")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """释放数据库连接池。"""
    await engine.dispose()

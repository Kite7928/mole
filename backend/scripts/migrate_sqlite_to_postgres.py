"""SQLite -> PostgreSQL 数据迁移脚本

使用方式:
    # 1. 确认 Docker Compose 已启动 PostgreSQL
    #    docker compose up -d postgres
    #
    # 2. 在项目根目录执行(会读取 backend/app.db 作为源)
    #    cd backend
    #    python -m scripts.migrate_sqlite_to_postgres

行为:
    - 通过 SQLAlchemy 模型层读写,保证 JSON/DateTime/Enum 正确
    - 按依赖顺序批量写入,遇到脏数据跳过并记录
    - 迁移完成后打印每张表的行数对比

注意:
    - 目标 PG 数据库应已通过 `alembic upgrade head` 建好表
    - 目标表非空则中止,避免重复导入
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Iterable

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

# 触发所有模型注册
import app.models  # noqa: F401
from app.core.database import Base
from app.core.config import settings


BACKEND_ROOT = Path(__file__).resolve().parents[1]
SOURCE_URL = f"sqlite+aiosqlite:///{(BACKEND_ROOT / 'app.db').as_posix()}"
TARGET_URL = settings.DATABASE_URL

# 迁移顺序:先父表后子表,避免外键约束失败
# 如果模型间没有硬外键(SQLite 时代常见),此顺序也保证语义一致
MIGRATION_ORDER: list[str] = [
    "app_configs",
    "ai_provider_configs",
    "image_provider_configs",
    "wechat_configs",
    "templates",
    "news_sources",
    "news_items",
    "hotspots",
    "articles",
    "batch_jobs",
    "tasks",
]


async def _row_count(session: AsyncSession, table: str) -> int:
    result = await session.execute(text(f"SELECT COUNT(*) FROM {table}"))
    return int(result.scalar_one())


async def _copy_table(
    source: AsyncSession,
    target: AsyncSession,
    model_cls,
    batch_size: int = 500,
) -> tuple[int, int]:
    """把 model_cls 对应表从 source 全量复制到 target,返回 (成功数, 跳过数)"""
    total_ok, total_skip = 0, 0

    result = await source.execute(select(model_cls))
    rows = result.scalars().all()

    # 分批插入,避免大表撑爆内存
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        try:
            for row in batch:
                # 通过 __dict__ 提取列值,过滤 SQLAlchemy 内部状态
                data = {
                    k: v for k, v in row.__dict__.items() if not k.startswith("_")
                }
                target.add(model_cls(**data))
            await target.flush()
            total_ok += len(batch)
        except Exception as exc:
            await target.rollback()
            print(f"  [!] 批次失败,逐行降级: {exc}")
            for row in batch:
                try:
                    data = {
                        k: v
                        for k, v in row.__dict__.items()
                        if not k.startswith("_")
                    }
                    target.add(model_cls(**data))
                    await target.flush()
                    total_ok += 1
                except Exception as row_exc:
                    await target.rollback()
                    print(f"    跳过 id={getattr(row, 'id', '?')}: {row_exc}")
                    total_skip += 1

    await target.commit()
    return total_ok, total_skip


def _resolve_model(table_name: str):
    """通过 Base.metadata 找到 tablename 对应的 ORM 类"""
    for mapper in Base.registry.mappers:
        if mapper.class_.__tablename__ == table_name:
            return mapper.class_
    return None


async def main() -> None:
    if not TARGET_URL.startswith("postgresql"):
        raise SystemExit(
            f"目标 DATABASE_URL 必须是 PostgreSQL,当前为 {TARGET_URL}"
        )

    source_engine = create_async_engine(SOURCE_URL, echo=False)
    target_engine = create_async_engine(TARGET_URL, echo=False)

    source_sm = async_sessionmaker(source_engine, expire_on_commit=False)
    target_sm = async_sessionmaker(target_engine, expire_on_commit=False)

    print(f"源:  {SOURCE_URL}")
    print(f"目标: {TARGET_URL}")
    print("-" * 60)

    async with target_sm() as target:
        for table in MIGRATION_ORDER:
            count = await _row_count(target, table)
            if count > 0:
                raise SystemExit(
                    f"目标表 {table} 已有 {count} 行,请先清空或换库,避免重复导入"
                )

    summary: list[tuple[str, int, int]] = []
    async with source_sm() as source, target_sm() as target:
        for table in MIGRATION_ORDER:
            model_cls = _resolve_model(table)
            if model_cls is None:
                print(f"[跳过] {table}: 未在模型中找到")
                continue

            print(f"[迁移] {table} ...")
            ok, skip = await _copy_table(source, target, model_cls)
            summary.append((table, ok, skip))
            print(f"       ok={ok} skip={skip}")

    print("-" * 60)
    print("迁移完成:")
    for table, ok, skip in summary:
        print(f"  {table:30s} 成功 {ok:6d} 跳过 {skip:4d}")

    await source_engine.dispose()
    await target_engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

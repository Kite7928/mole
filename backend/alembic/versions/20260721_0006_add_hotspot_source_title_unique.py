"""add unique constraint on hotspots(source, title)

Revision ID: 20260721_0006
Revises: 20260719_0005
Create Date: 2026-07-21 15:00:00

热点持久化改造需要以 (source, title) 作为幂等 upsert 键。
存量库可能已存在重复行,升级前先去重(每组保留 id 最大的一行),
再补唯一约束。使用 batch_alter_table 以兼容 SQLite。
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "20260721_0006"
down_revision: Union[str, None] = "20260719_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT_NAME = "uq_hotspots_source_title"


def _has_table(name: str) -> bool:
    inspector = inspect(op.get_bind())
    return name in inspector.get_table_names()


def _has_unique_constraint(table_name: str, name: str) -> bool:
    inspector = inspect(op.get_bind())
    existing = {uc["name"] for uc in inspector.get_unique_constraints(table_name)}
    return name in existing


def upgrade() -> None:
    if not _has_table("hotspots"):
        return

    # 去重:同一 (source, title) 仅保留 id 最大的一行,删除其余
    op.execute(
        sa.text(
            """
            DELETE FROM hotspots
            WHERE id NOT IN (
                SELECT keep_id FROM (
                    SELECT MAX(id) AS keep_id
                    FROM hotspots
                    GROUP BY source, title
                ) AS keep
            )
            """
        )
    )

    if not _has_unique_constraint("hotspots", CONSTRAINT_NAME):
        with op.batch_alter_table("hotspots") as batch_op:
            batch_op.create_unique_constraint(
                CONSTRAINT_NAME, ["source", "title"]
            )


def downgrade() -> None:
    if not _has_table("hotspots"):
        return
    if _has_unique_constraint("hotspots", CONSTRAINT_NAME):
        with op.batch_alter_table("hotspots") as batch_op:
            batch_op.drop_constraint(CONSTRAINT_NAME, type_="unique")

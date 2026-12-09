"""add heat_score column on hotspots

Revision ID: 20260721_0007
Revises: 20260721_0006
Create Date: 2026-07-21 15:30:00

热点跨源排序失真的修复:各源原始 heat 量纲不一(RSSHub 用排名伪造、
B站用真实播放量),直接混排失真。新增 heat_score(0-100 组内归一化分数)
作为跨源可比的排序键。存量行默认 0.0,下一轮抓取落库后自动回填。
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "20260721_0007"
down_revision: Union[str, None] = "20260721_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMN_NAME = "heat_score"


def _has_table(name: str) -> bool:
    inspector = inspect(op.get_bind())
    return name in inspector.get_table_names()


def _columns(table_name: str) -> set[str]:
    inspector = inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    if not _has_table("hotspots"):
        return
    if COLUMN_NAME in _columns("hotspots"):
        return
    with op.batch_alter_table("hotspots") as batch_op:
        batch_op.add_column(
            sa.Column(
                COLUMN_NAME,
                sa.Float(),
                nullable=True,
                server_default="0.0",
                comment="跨源归一化热度分数(0-100)",
            )
        )
    # 与模型 heat_score 的 index=True 对齐,支撑按分数排序查询
    op.create_index("ix_hotspots_heat_score", "hotspots", [COLUMN_NAME])


def downgrade() -> None:
    if not _has_table("hotspots"):
        return
    if COLUMN_NAME not in _columns("hotspots"):
        return
    op.drop_index("ix_hotspots_heat_score", table_name="hotspots")
    with op.batch_alter_table("hotspots") as batch_op:
        batch_op.drop_column(COLUMN_NAME)

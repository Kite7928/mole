"""backfill missing hotspot columns

Revision ID: 20260727_0010
Revises: 20260726_0009
Create Date: 2026-07-27 18:00:00

历史遗留修复:hotspots 表最初由旧版模型的 create_all 建立,当时仅含基础列。
后续 Alembic 基线(bootstrap)对已存在的表跳过建表,导致模型后来新增的
summary/keywords/view_count/discuss_count/is_active/is_processed/heat_history/raw_data
这 8 个列从未补进这张老表,抓取落库时报 "no such column: hotspots.summary"。

本迁移按 0007(heat_score)的幂等加列模式,逐列检测后补齐缺失列;
已存在的列跳过,确保对新装(bootstrap 已建全)与存量库都安全。
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "20260727_0010"
down_revision: Union[str, None] = "20260726_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# 模型 Hotspot 声明但历史老表可能缺失的列,类型/默认值与模型定义对齐
_MISSING_COLUMNS: tuple[tuple[str, sa.Column], ...] = (
    ("summary", sa.Column("summary", sa.Text(), nullable=True, comment="内容摘要")),
    ("keywords", sa.Column("keywords", sa.Text(), nullable=True, comment="关键词（逗号分隔）")),
    ("view_count", sa.Column("view_count", sa.Integer(), nullable=True, server_default="0", comment="浏览量")),
    ("discuss_count", sa.Column("discuss_count", sa.Integer(), nullable=True, server_default="0", comment="讨论量")),
    ("is_active", sa.Column("is_active", sa.Boolean(), nullable=True, server_default=sa.text("1"), comment="是否有效")),
    ("is_processed", sa.Column("is_processed", sa.Boolean(), nullable=True, server_default=sa.text("0"), comment="是否已处理（生成文章）")),
    ("heat_history", sa.Column("heat_history", sa.Text(), nullable=True, comment="热度历史数据（JSON数组）")),
    ("raw_data", sa.Column("raw_data", sa.Text(), nullable=True, comment="原始数据（JSON）")),
)


def _has_table(name: str) -> bool:
    inspector = inspect(op.get_bind())
    return name in inspector.get_table_names()


def _columns(table_name: str) -> set[str]:
    inspector = inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    if not _has_table("hotspots"):
        return
    existing = _columns("hotspots")
    missing = [(name, column) for name, column in _MISSING_COLUMNS if name not in existing]
    if not missing:
        return
    with op.batch_alter_table("hotspots") as batch_op:
        for _name, column in missing:
            batch_op.add_column(column)


def downgrade() -> None:
    if not _has_table("hotspots"):
        return
    existing = _columns("hotspots")
    present = [name for name, _column in _MISSING_COLUMNS if name in existing]
    if not present:
        return
    with op.batch_alter_table("hotspots") as batch_op:
        for name in reversed(present):
            batch_op.drop_column(name)

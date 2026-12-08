"""add articles.gzh_theme for wechat layout theme persistence

Revision ID: 20260726_0009
Revises: 20260723_0008
Create Date: 2026-07-26 00:09:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision: str = "20260726_0009"
down_revision: Union[str, None] = "20260723_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _get_columns(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = inspect(bind)
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    existing_columns = _get_columns("articles")
    with op.batch_alter_table("articles") as batch_op:
        if "gzh_theme" not in existing_columns:
            batch_op.add_column(
                sa.Column(
                    "gzh_theme",
                    sa.String(length=50),
                    nullable=True,
                    server_default=sa.text("'moyu-green'"),
                )
            )


def downgrade() -> None:
    existing_columns = _get_columns("articles")
    with op.batch_alter_table("articles") as batch_op:
        if "gzh_theme" in existing_columns:
            batch_op.drop_column("gzh_theme")

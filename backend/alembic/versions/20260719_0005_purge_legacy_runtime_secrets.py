"""purge legacy runtime secrets and disable persisted platform credentials

Revision ID: 20260719_0005
Revises: 20260714_0004
Create Date: 2026-07-19 19:10:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "20260719_0005"
down_revision: Union[str, None] = "20260714_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = inspect(bind)
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _drop_columns(table_name: str, names: tuple[str, ...]) -> None:
    existing = _columns(table_name)
    removable = [name for name in names if name in existing]
    if not removable:
        return
    op.get_context().impl.static_output(
        f"Purging runtime credential columns from {table_name}: {', '.join(removable)}."
    )
    with op.batch_alter_table(table_name) as batch_op:
        for name in removable:
            batch_op.drop_column(name)


def upgrade() -> None:
    _drop_columns(
        "wechat_config",
        ("app_secret", "access_token", "token_expires_at"),
    )
    _drop_columns(
        "platform_configs",
        ("cookies", "token", "session_data"),
    )


def downgrade() -> None:
    # Data removal is intentionally irreversible. Downgrade restores empty columns only.
    wechat_columns = _columns("wechat_config")
    if wechat_columns:
        with op.batch_alter_table("wechat_config") as batch_op:
            if "app_secret" not in wechat_columns:
                batch_op.add_column(sa.Column("app_secret", sa.String(length=200), nullable=True))
            if "access_token" not in wechat_columns:
                batch_op.add_column(sa.Column("access_token", sa.String(length=500), nullable=True))
            if "token_expires_at" not in wechat_columns:
                batch_op.add_column(sa.Column("token_expires_at", sa.DateTime(), nullable=True))

    platform_columns = _columns("platform_configs")
    if platform_columns:
        with op.batch_alter_table("platform_configs") as batch_op:
            if "cookies" not in platform_columns:
                batch_op.add_column(sa.Column("cookies", sa.Text(), nullable=True))
            if "token" not in platform_columns:
                batch_op.add_column(sa.Column("token", sa.String(length=1000), nullable=True))
            if "session_data" not in platform_columns:
                batch_op.add_column(sa.Column("session_data", sa.Text(), nullable=True))

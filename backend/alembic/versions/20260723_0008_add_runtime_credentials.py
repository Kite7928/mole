"""add encrypted runtime credentials

Revision ID: 20260723_0008
Revises: 20260721_0007
Create Date: 2026-07-23 22:30:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "20260723_0008"
down_revision: Union[str, None] = "20260721_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = inspect(op.get_bind())
    if "runtime_credentials" in inspector.get_table_names():
        return
    op.create_table(
        "runtime_credentials",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=120), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", name="uq_runtime_credentials_scope"),
    )
    op.create_index("ix_runtime_credentials_id", "runtime_credentials", ["id"])
    op.create_index("ix_runtime_credentials_scope", "runtime_credentials", ["scope"])


def downgrade() -> None:
    inspector = inspect(op.get_bind())
    if "runtime_credentials" not in inspector.get_table_names():
        return
    op.drop_index("ix_runtime_credentials_scope", table_name="runtime_credentials")
    op.drop_index("ix_runtime_credentials_id", table_name="runtime_credentials")
    op.drop_table("runtime_credentials")

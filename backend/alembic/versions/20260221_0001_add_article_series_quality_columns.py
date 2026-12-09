"""add article series and quality check columns

Revision ID: 20260221_0001
Revises:
Create Date: 2026-02-21 00:01:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "20260221_0001"
down_revision: Union[str, None] = "20260220_0000"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _get_columns(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = inspect(bind)
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    existing_columns = _get_columns("articles")

    with op.batch_alter_table("articles") as batch_op:
        if "series_id" not in existing_columns:
            batch_op.add_column(sa.Column("series_id", sa.Integer(), nullable=True))

        if "series_order" not in existing_columns:
            batch_op.add_column(
                sa.Column("series_order", sa.Integer(), nullable=True, server_default=sa.text("0"))
            )

        if "quality_check_status" not in existing_columns:
            batch_op.add_column(
                sa.Column(
                    "quality_check_status",
                    sa.String(length=20),
                    nullable=True,
                    server_default=sa.text("'unchecked'"),
                )
            )

        if "quality_check_data" not in existing_columns:
            batch_op.add_column(sa.Column("quality_check_data", sa.Text(), nullable=True))

        if "quality_checked_at" not in existing_columns:
            batch_op.add_column(sa.Column("quality_checked_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    existing_columns = _get_columns("articles")

    with op.batch_alter_table("articles") as batch_op:
        if "quality_checked_at" in existing_columns:
            batch_op.drop_column("quality_checked_at")

        if "quality_check_data" in existing_columns:
            batch_op.drop_column("quality_check_data")

        if "quality_check_status" in existing_columns:
            batch_op.drop_column("quality_check_status")

        if "series_order" in existing_columns:
            batch_op.drop_column("series_order")

        if "series_id" in existing_columns:
            batch_op.drop_column("series_id")


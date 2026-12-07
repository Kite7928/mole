"""bootstrap the pre-Alembic application schema

Revision ID: 20260220_0000
Revises:
Create Date: 2026-02-20 23:59:00

The application existed before Alembic was introduced. This baseline creates
that legacy schema for a fresh installation; later revisions own the new
administrator and content-pipeline tables.
"""
from typing import Sequence, Union

from alembic import op

from app.core.database import Base
import app.models  # noqa: F401  # register models before resolving metadata


revision: str = "20260220_0000"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


LEGACY_TABLE_NAMES = (
    "ai_provider_configs",
    "app_config",
    "articles",
    "batch_jobs",
    "commercial_score_policies",
    "hotspot_trends",
    "hotspots",
    "image_provider_configs",
    "metrics_sync_jobs",
    "news_items",
    "platform_configs",
    "publish_records",
    "publish_tasks",
    "rss_sources",
    "tasks",
    "templates",
    "wechat_config",
)


def _legacy_tables():
    return [Base.metadata.tables[name] for name in LEGACY_TABLE_NAMES]


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind(), tables=_legacy_tables(), checkfirst=True)


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind(), tables=_legacy_tables(), checkfirst=True)

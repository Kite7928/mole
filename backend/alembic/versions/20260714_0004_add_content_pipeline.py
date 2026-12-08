"""add trusted-source content pipeline

Revision ID: 20260714_0004
Revises: 20260714_0003
Create Date: 2026-07-14 00:04:00

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "20260714_0004"
down_revision: Union[str, None] = "20260714_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False, server_default="rss"),
        sa.Column("trust_level", sa.String(length=32), nullable=False, server_default="trusted"),
        sa.Column("is_trusted", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("legacy_rss_source_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["legacy_rss_source_id"], ["rss_sources.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("url", name="uq_sources_url"),
        sa.UniqueConstraint("legacy_rss_source_id", name="uq_sources_legacy_rss_source_id"),
    )
    op.create_index("ix_sources_source_type", "sources", ["source_type"])
    op.create_index("ix_sources_trust_level", "sources", ["trust_level"])
    op.create_index("ix_sources_is_trusted", "sources", ["is_trusted"])
    op.create_index("ix_sources_is_active", "sources", ["is_active"])

    op.create_table(
        "content_candidates",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("origin_type", sa.String(length=32), nullable=False),
        sa.Column("topic", sa.String(length=500), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("canonical_url", sa.String(length=1000), nullable=True),
        sa.Column("evidence_url", sa.String(length=1000), nullable=True),
        sa.Column("is_fact_source", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("content_simhash", sa.String(length=16), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("adopted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
    )
    op.create_index("ix_content_candidates_source_id", "content_candidates", ["source_id"])
    op.create_index("ix_content_candidates_origin_type", "content_candidates", ["origin_type"])
    op.create_index("ix_content_candidates_topic", "content_candidates", ["topic"])
    op.create_index("ix_content_candidates_canonical_url", "content_candidates", ["canonical_url"])
    op.create_index("ix_content_candidates_is_fact_source", "content_candidates", ["is_fact_source"])
    op.create_index("ix_content_candidates_content_simhash", "content_candidates", ["content_simhash"])
    op.create_index("ix_content_candidates_fetched_at", "content_candidates", ["fetched_at"])
    op.create_index("ix_content_candidates_expires_at", "content_candidates", ["expires_at"])
    op.create_index("ix_content_candidates_adopted_at", "content_candidates", ["adopted_at"])
    op.create_index(
        "ix_content_candidates_source_url_fetched",
        "content_candidates",
        ["source_id", "canonical_url", "fetched_at"],
    )

    op.create_table(
        "article_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("source_candidate_id", sa.Integer(), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"]),
        sa.ForeignKeyConstraint(["source_candidate_id"], ["content_candidates.id"]),
        sa.UniqueConstraint("article_id", "version_number", name="uq_article_versions_article_version"),
    )
    op.create_index("ix_article_versions_article_id", "article_versions", ["article_id"])
    op.create_index("ix_article_versions_source_candidate_id", "article_versions", ["source_candidate_id"])


def downgrade() -> None:
    op.drop_index("ix_article_versions_source_candidate_id", table_name="article_versions")
    op.drop_index("ix_article_versions_article_id", table_name="article_versions")
    op.drop_table("article_versions")

    op.drop_index("ix_content_candidates_source_url_fetched", table_name="content_candidates")
    op.drop_index("ix_content_candidates_adopted_at", table_name="content_candidates")
    op.drop_index("ix_content_candidates_expires_at", table_name="content_candidates")
    op.drop_index("ix_content_candidates_fetched_at", table_name="content_candidates")
    op.drop_index("ix_content_candidates_content_simhash", table_name="content_candidates")
    op.drop_index("ix_content_candidates_is_fact_source", table_name="content_candidates")
    op.drop_index("ix_content_candidates_canonical_url", table_name="content_candidates")
    op.drop_index("ix_content_candidates_topic", table_name="content_candidates")
    op.drop_index("ix_content_candidates_origin_type", table_name="content_candidates")
    op.drop_index("ix_content_candidates_source_id", table_name="content_candidates")
    op.drop_table("content_candidates")

    op.drop_index("ix_sources_is_active", table_name="sources")
    op.drop_index("ix_sources_is_trusted", table_name="sources")
    op.drop_index("ix_sources_trust_level", table_name="sources")
    op.drop_index("ix_sources_source_type", table_name="sources")
    op.drop_table("sources")

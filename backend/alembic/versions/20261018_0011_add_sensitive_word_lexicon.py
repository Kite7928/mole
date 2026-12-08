"""add sensitive_word_lexicon

Revision ID: 20261018_0011
Revises: 20260727_0010
Create Date: 2026-10-18
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261018_0011"
down_revision: Union[str, None] = "20260727_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sensitive_word_lexicon",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("word", sa.String(length=200), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("word", name="uq_sensitive_word_lexicon_word"),
    )
    op.create_index("ix_sensitive_word_lexicon_id", "sensitive_word_lexicon", ["id"])
    op.create_index("ix_sensitive_word_lexicon_word", "sensitive_word_lexicon", ["word"])
    op.create_index("ix_sensitive_word_lexicon_level", "sensitive_word_lexicon", ["level"])

    from app.services.sensitive_seed_words import SEED_WORDS  # noqa: PLC0415

    lexicon = sa.table(
        "sensitive_word_lexicon",
        sa.column("word", sa.String),
        sa.column("level", sa.String),
        sa.column("source", sa.String),
        sa.column("note", sa.String),
        sa.column("updated_at", sa.DateTime),
    )
    from datetime import datetime  # noqa: PLC0415

    op.bulk_insert(
        lexicon,
        [
            {
                "word": w["word"],
                "level": w["level"],
                "source": w["source"],
                "note": w.get("note"),
                "updated_at": datetime.utcnow(),
            }
            for w in SEED_WORDS
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_sensitive_word_lexicon_level", table_name="sensitive_word_lexicon")
    op.drop_index("ix_sensitive_word_lexicon_word", table_name="sensitive_word_lexicon")
    op.drop_index("ix_sensitive_word_lexicon_id", table_name="sensitive_word_lexicon")
    op.drop_table("sensitive_word_lexicon")

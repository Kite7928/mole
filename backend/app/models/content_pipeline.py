"""Trusted-source, content-candidate and article-version persistence models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from ..core.database import Base


class Source(Base):
    """Administrator-maintained allowlisted source."""

    __tablename__ = "sources"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    url = Column(String(1000), nullable=False, unique=True, index=True)
    source_type = Column(String(32), nullable=False, default="rss", index=True)
    trust_level = Column(String(32), nullable=False, default="trusted", index=True)
    is_trusted = Column(Boolean, nullable=False, default=True, index=True)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    legacy_rss_source_id = Column(Integer, ForeignKey("rss_sources.id", ondelete="SET NULL"), nullable=True, unique=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, onupdate=func.now())

    candidates = relationship("ContentCandidate", back_populates="source")


class ContentCandidate(Base):
    """Traceable material eligible for human review and later article drafting."""

    __tablename__ = "content_candidates"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=True, index=True)
    origin_type = Column(String(32), nullable=False, index=True)
    topic = Column(String(500), nullable=False, index=True)
    title = Column(String(500), nullable=True)
    summary = Column(Text, nullable=True)
    body = Column(Text, nullable=True)
    canonical_url = Column(String(1000), nullable=True, index=True)
    evidence_url = Column(String(1000), nullable=True)
    is_fact_source = Column(Boolean, nullable=False, default=False, index=True)
    content_simhash = Column(String(16), nullable=True, index=True)
    fetched_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    adopted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, onupdate=func.now())

    source = relationship("Source", back_populates="candidates")
    article_versions = relationship("ArticleVersion", back_populates="source_candidate")

    __table_args__ = (
        Index("ix_content_candidates_source_url_fetched", "source_id", "canonical_url", "fetched_at"),
    )


class ArticleVersion(Base):
    """Immutable article-content snapshot with its primary candidate reference."""

    __tablename__ = "article_versions"

    id = Column(Integer, primary_key=True, index=True)
    article_id = Column(Integer, ForeignKey("articles.id"), nullable=False, index=True)
    source_candidate_id = Column(Integer, ForeignKey("content_candidates.id"), nullable=True, index=True)
    version_number = Column(Integer, nullable=False)
    title = Column(String(500), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    source_candidate = relationship("ContentCandidate", back_populates="article_versions")

    __table_args__ = (
        UniqueConstraint("article_id", "version_number", name="uq_article_versions_article_version"),
    )

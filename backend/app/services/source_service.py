"""Trusted source allowlisting and candidate ingestion operations."""

from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import blake2b
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..models.content_pipeline import ArticleVersion, ContentCandidate, Source
from ..models.rss_source import RssSource


class SourceValidationError(ValueError):
    """Raised when input violates the trusted-source boundary."""


class SourceService:
    duplicate_window = timedelta(hours=24)
    ephemeral_retention = timedelta(days=90)

    @staticmethod
    def canonicalize_url(raw_url: str) -> str:
        parsed = urlparse((raw_url or "").strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise SourceValidationError("链接必须是有效的 http(s) URL")
        netloc = parsed.hostname.lower()
        if parsed.port:
            netloc = f"{netloc}:{parsed.port}"
        path = parsed.path or "/"
        query = urlencode(sorted(parse_qsl(parsed.query, keep_blank_values=True)))
        return urlunparse((parsed.scheme.lower(), netloc, path, "", query, ""))

    @staticmethod
    def _simhash(*parts: str | None) -> str:
        tokens = " ".join(part.strip().lower() for part in parts if part and part.strip()).split()
        if not tokens:
            return "0" * 16
        weights = [0] * 64
        for token in tokens:
            digest = int.from_bytes(blake2b(token.encode("utf-8"), digest_size=8).digest(), "big")
            for bit in range(64):
                weights[bit] += 1 if digest & (1 << bit) else -1
        value = sum(1 << bit for bit, weight in enumerate(weights) if weight >= 0)
        return f"{value:016x}"

    @staticmethod
    def _hamming_distance(left: str, right: str) -> int:
        return (int(left, 16) ^ int(right, 16)).bit_count()

    @classmethod
    def resolve_rss_source_url(cls, raw_url: str) -> tuple[str, str]:
        """Resolve an administrator-configured RSS or RSSHub subscription safely."""
        url = (raw_url or "").strip()
        if not url:
            raise SourceValidationError("RSS地址不能为空")

        if url.startswith("rsshub://") or url.startswith("/"):
            route = url.replace("rsshub://", "/", 1) if url.startswith("rsshub://") else url
            parsed_route = urlparse(route)
            if parsed_route.scheme or parsed_route.netloc or not parsed_route.path.startswith("/"):
                raise SourceValidationError("RSSHub订阅必须是有效路由")
            if any(segment in {"", ".", ".."} for segment in parsed_route.path.split("/")[1:]):
                raise SourceValidationError("RSSHub订阅路由无效")
            base_url = cls.canonicalize_url(settings.RSSHUB_BASE_URL)
            resolved_url = f"{base_url.rstrip('/')}{parsed_route.path}"
            if parsed_route.query:
                resolved_url = f"{resolved_url}?{parsed_route.query}"
            return cls.canonicalize_url(resolved_url), "rsshub"

        return cls.canonicalize_url(url), "rss"

    async def sync_rss_source(self, db: AsyncSession, rss_source: RssSource) -> Source:
        """Mirror a configured RSS subscription into the trusted-source allowlist."""
        effective_url, source_type = self.resolve_rss_source_url(rss_source.url)
        source = await db.scalar(
            select(Source).where(Source.legacy_rss_source_id == rss_source.id)
        )
        source_with_url = await db.scalar(select(Source).where(Source.url == effective_url))
        if source_with_url and source_with_url is not source:
            if source_with_url.legacy_rss_source_id not in {None, rss_source.id}:
                raise SourceValidationError("该RSS地址已关联其他可信来源")
            source = source_with_url

        if source is None:
            source = Source(legacy_rss_source_id=rss_source.id)
            db.add(source)

        source.name = rss_source.name.strip()
        source.url = effective_url
        source.source_type = source_type
        source.trust_level = "official" if rss_source.is_official else "trusted"
        source.is_trusted = True
        source.is_active = bool(rss_source.is_active)
        source.legacy_rss_source_id = rss_source.id
        await db.flush()
        return source

    async def create_source(
        self,
        db: AsyncSession,
        *,
        name: str,
        url: str,
        trust_level: str = "trusted",
        source_type: str = "rss",
    ) -> Source:
        canonical_url = self.canonicalize_url(url)
        existing = await db.scalar(select(Source).where(Source.url == canonical_url))
        if existing:
            raise SourceValidationError("该可信来源已存在")
        if trust_level not in {"official", "trusted"}:
            raise SourceValidationError("可信等级仅支持 official 或 trusted")
        source = Source(
            name=name.strip(),
            url=canonical_url,
            trust_level=trust_level,
            source_type=source_type,
            is_trusted=True,
            is_active=True,
        )
        db.add(source)
        await db.commit()
        await db.refresh(source)
        return source

    async def ingest_manual(
        self,
        db: AsyncSession,
        *,
        topic: str,
        body: str,
        link: str | None = None,
    ) -> tuple[ContentCandidate, bool]:
        canonical_url = self.canonicalize_url(link) if link else None
        return await self._create_or_merge_candidate(
            db,
            source=None,
            origin_type="manual",
            topic=topic,
            body=body,
            title=None,
            summary=None,
            canonical_url=canonical_url,
            evidence_url=canonical_url,
            is_fact_source=True,
        )

    async def ingest_rss(
        self,
        db: AsyncSession,
        *,
        source_id: int | None,
        url: str,
        title: str,
        summary: str | None = None,
        body: str | None = None,
        commit: bool = True,
    ) -> tuple[ContentCandidate, bool]:
        if source_id is None:
            raise SourceValidationError("候选必须关联可信来源")
        source = await db.get(Source, source_id)
        if not source or not source.is_trusted or not source.is_active:
            raise SourceValidationError("候选必须来自已启用的可信来源")
        canonical_url = self.canonicalize_url(url)
        # RSS item URLs may use a publisher host different from the configured feed or RSSHub host.
        return await self._create_or_merge_candidate(
            db,
            source=source,
            origin_type="rss",
            topic=title,
            body=body,
            title=title,
            summary=summary,
            canonical_url=canonical_url,
            evidence_url=canonical_url,
            is_fact_source=True,
            commit=commit,
        )

    async def ingest_trend_signal(
        self,
        db: AsyncSession,
        *,
        topic: str,
        evidence_url: str,
    ) -> tuple[ContentCandidate, bool]:
        canonical_evidence_url = self.canonicalize_url(evidence_url)
        return await self._create_or_merge_candidate(
            db,
            source=None,
            origin_type="trend_signal",
            topic=topic,
            body=None,
            title=None,
            summary=None,
            canonical_url=None,
            evidence_url=canonical_evidence_url,
            is_fact_source=False,
        )

    async def _create_or_merge_candidate(
        self,
        db: AsyncSession,
        *,
        source: Source | None,
        origin_type: str,
        topic: str,
        body: str | None,
        title: str | None,
        summary: str | None,
        canonical_url: str | None,
        evidence_url: str | None,
        is_fact_source: bool,
        commit: bool = True,
    ) -> tuple[ContentCandidate, bool]:
        normalized_topic = (topic or "").strip()
        if not normalized_topic:
            raise SourceValidationError("主题不能为空")
        if origin_type == "manual" and not (body or "").strip():
            raise SourceValidationError("人工输入必须包含正文")

        now = datetime.utcnow()
        window_start = now - self.duplicate_window
        content_simhash = self._simhash(title, summary, body, normalized_topic)
        query = select(ContentCandidate).where(ContentCandidate.fetched_at >= window_start)
        if canonical_url:
            query = query.where(ContentCandidate.canonical_url == canonical_url)
            duplicate = await db.scalar(query.order_by(ContentCandidate.id.desc()))
            if duplicate:
                return duplicate, True
        else:
            recent = (await db.execute(query)).scalars().all()
            for candidate in recent:
                if candidate.content_simhash and self._hamming_distance(candidate.content_simhash, content_simhash) <= 3:
                    return candidate, True

        candidate = ContentCandidate(
            source_id=source.id if source else None,
            origin_type=origin_type,
            topic=normalized_topic,
            title=(title or "").strip() or None,
            summary=(summary or "").strip() or None,
            body=(body or "").strip() or None,
            canonical_url=canonical_url,
            evidence_url=evidence_url,
            is_fact_source=is_fact_source,
            content_simhash=content_simhash,
            fetched_at=now,
            expires_at=now + self.ephemeral_retention,
        )
        db.add(candidate)
        if commit:
            await db.commit()
            await db.refresh(candidate)
        else:
            await db.flush()
        return candidate, False

    async def purge_expired_ephemera(
        self,
        db: AsyncSession,
        now: datetime | None = None,
    ) -> int:
        """Delete expired, unadopted candidates unless an article version preserves the evidence."""
        cutoff = now or datetime.utcnow()
        referenced_candidate_ids = select(ArticleVersion.source_candidate_id).where(
            ArticleVersion.source_candidate_id.is_not(None)
        )
        candidates = (
            await db.execute(
                select(ContentCandidate).where(
                    ContentCandidate.expires_at < cutoff,
                    ContentCandidate.adopted_at.is_(None),
                    ~ContentCandidate.id.in_(referenced_candidate_ids),
                )
            )
        ).scalars().all()
        for candidate in candidates:
            await db.delete(candidate)
        if candidates:
            await db.commit()
        return len(candidates)

    @staticmethod
    def candidate_to_dict(candidate: ContentCandidate) -> dict[str, Any]:
        return {
            "id": candidate.id,
            "sourceId": candidate.source_id,
            "originType": candidate.origin_type,
            "topic": candidate.topic,
            "title": candidate.title,
            "summary": candidate.summary,
            "canonicalUrl": candidate.canonical_url,
            "evidenceUrl": candidate.evidence_url,
            "isFactSource": candidate.is_fact_source,
            "fetchedAt": candidate.fetched_at,
            "expiresAt": candidate.expires_at,
        }

    @staticmethod
    def source_to_dict(source: Source) -> dict[str, Any]:
        return {
            "id": source.id,
            "name": source.name,
            "url": source.url,
            "sourceType": source.source_type,
            "trustLevel": source.trust_level,
            "isTrusted": source.is_trusted,
            "isActive": source.is_active,
        }


source_service = SourceService()

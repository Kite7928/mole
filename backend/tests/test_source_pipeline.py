"""Regression coverage for the trusted-source content candidate boundary."""

from sqlalchemy import select

from app.api import rss_sources
from datetime import datetime, timedelta

from app.models.article import Article
from app.models.content_pipeline import ArticleVersion, ContentCandidate, Source
from app.models.news import NewsItem, NewsSource
from app.services.source_service import source_service


async def test_candidate_requires_trusted_source_or_explicit_manual_input(client):
    rejected = await client.post(
        "/api/sources/candidates",
        json={"url": "https://untrusted.example/articles/1"},
    )
    assert rejected.status_code == 422

    accepted = await client.post(
        "/api/sources/candidates/manual",
        json={
            "topic": "《左传》的叙事视角",
            "body": "以叙事视角切入，并保留人工提供的事实材料。",
            "link": "https://example.com/reference",
        },
    )
    assert accepted.status_code == 201
    payload = accepted.json()
    assert payload["candidate"]["originType"] == "manual"
    assert payload["candidate"]["isFactSource"] is True


async def test_trusted_source_candidate_deduplicates_canonical_url_within_window(client):
    source_response = await client.post(
        "/api/sources/",
        json={
            "name": "可信测试源",
            "url": "https://trusted.example/feed",
            "trustLevel": "official",
        },
    )
    assert source_response.status_code == 201
    source_id = source_response.json()["source"]["id"]

    first = await client.post(
        "/api/sources/candidates",
        json={
            "sourceId": source_id,
            "url": "https://trusted.example/articles/42?b=2&a=1#summary",
            "title": "可信来源的标题",
            "summary": "可信来源的摘要",
        },
    )
    assert first.status_code == 201

    duplicate = await client.post(
        "/api/sources/candidates",
        json={
            "sourceId": source_id,
            "url": "https://trusted.example/articles/42?a=1&b=2",
            "title": "可信来源的标题",
            "summary": "可信来源的摘要",
        },
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["deduplicated"] is True
    assert duplicate.json()["candidate"]["id"] == first.json()["candidate"]["id"]


async def test_trend_signal_requires_evidence_and_never_becomes_a_fact_source(client):
    rejected = await client.post(
        "/api/sources/candidates/trend",
        json={"topic": "开源 AI 工具热度上升"},
    )
    assert rejected.status_code == 422

    accepted = await client.post(
        "/api/sources/candidates/trend",
        json={
            "topic": "开源 AI 工具热度上升",
            "evidenceUrl": "https://trusted.example/research/open-source-ai",
        },
    )
    assert accepted.status_code == 201
    candidate = accepted.json()["candidate"]
    assert candidate["originType"] == "trend_signal"
    assert candidate["isFactSource"] is False
    assert candidate["evidenceUrl"] == "https://trusted.example/research/open-source-ai"

async def test_rsshub_subscription_is_mirrored_to_the_trusted_source_allowlist(client, db_session):
    response = await client.post(
        "/api/rss-sources/",
        json={
            "name": "RSSHub 科技订阅",
            "url": "/ithome/rss",
            "category": "科技",
        },
    )

    assert response.status_code == 200
    rss_source_id = response.json()["source"]["id"]
    trusted_source = await db_session.scalar(
        select(Source).where(Source.legacy_rss_source_id == rss_source_id)
    )

    assert trusted_source is not None
    # 基址来自 settings.RSSHUB_BASE_URL（可被环境/回退覆盖），只锁定路由拼接语义
    from app.core.config import settings as app_settings
    from app.services.source_service import SourceService

    expected_url, expected_type = SourceService.resolve_rss_source_url("/ithome/rss")
    assert expected_type == "rsshub"
    assert trusted_source.url == expected_url
    assert trusted_source.url.endswith("/ithome/rss")
    assert trusted_source.source_type == "rsshub"
    # 文档化：默认配置基址仍为官方域，但运行时可被 env 改写
    assert app_settings.RSSHUB_BASE_URL
    assert trusted_source.is_trusted is True
    assert trusted_source.is_active is True

async def test_rss_fetch_creates_traceable_fact_candidates(client, db_session, monkeypatch):
    created = await client.post(
        "/api/rss-sources/",
        json={"name": "可信订阅", "url": "https://trusted.example/feed"},
    )
    assert created.status_code == 200
    rss_source_id = created.json()["source"]["id"]

    async def fetch_one_item(*_args, **_kwargs):
        return [
            NewsItem(
                title="可信 RSS 条目",
                summary="由管理员配置的 RSS 订阅抓取。",
                url="https://publisher.example/articles/1",
                source=NewsSource.OTHER,
                source_name="可信订阅",
            )
        ]

    monkeypatch.setattr(rss_sources.news_fetcher_service, "fetch_from_custom_source", fetch_one_item)
    fetched = await client.post(f"/api/rss-sources/{rss_source_id}/fetch")
    assert fetched.status_code == 200

    candidate = await db_session.scalar(
        select(ContentCandidate).where(ContentCandidate.title == "可信 RSS 条目")
    )
    assert candidate is not None
    assert candidate.origin_type == "rss"
    assert candidate.is_fact_source is True
    trusted_source = await db_session.get(Source, candidate.source_id)
    assert trusted_source is not None
    assert trusted_source.legacy_rss_source_id == rss_source_id

async def test_expired_unadopted_candidates_are_purged_but_article_version_evidence_is_retained(db_session):
    stale, _ = await source_service.ingest_manual(
        db_session,
        topic="待清理候选",
        body="超过保留期且未被采用的人工素材。",
    )
    referenced, _ = await source_service.ingest_manual(
        db_session,
        topic="受保护候选",
        body="已被文章版本引用的人工素材。",
    )
    stale.expires_at = datetime.utcnow() - timedelta(seconds=1)
    referenced.expires_at = datetime.utcnow() - timedelta(seconds=1)
    article = Article(title="引用候选的文章", content="正文")
    db_session.add(article)
    await db_session.flush()
    db_session.add(
        ArticleVersion(
            article_id=article.id,
            source_candidate_id=referenced.id,
            version_number=1,
            title=article.title,
            content=article.content,
        )
    )
    await db_session.commit()

    purged_count = await source_service.purge_expired_ephemera(db_session)

    assert purged_count == 1
    assert await db_session.get(ContentCandidate, stale.id) is None
    assert await db_session.get(ContentCandidate, referenced.id) is not None


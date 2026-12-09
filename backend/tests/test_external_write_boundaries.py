from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.api import unified_ai
from app.core.config import settings
from app.services.wechat_service import WeChatPublishService


async def test_wechat_write_routes_fail_closed_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", False, raising=False)

    direct = await client.post(
        "/api/wechat/publish",
        json={"title": "测试", "content": "正文", "skip_compliance_gate": True},
    )
    article = await client.post("/api/wechat/publish-draft/1")
    batch = await client.post(
        "/api/articles/batch/publish-wechat",
        json={"article_ids": [1]},
    )

    assert direct.status_code in {422, 503}
    assert article.status_code == 503
    assert batch.status_code == 503


async def test_auto_generate_cannot_request_wechat_write(client, monkeypatch):
    get_access_token = AsyncMock()
    upload_media = AsyncMock()
    create_draft = AsyncMock()
    monkeypatch.setattr(unified_ai.wechat_service, "get_access_token", get_access_token)
    monkeypatch.setattr(unified_ai.wechat_service, "upload_media", upload_media)
    monkeypatch.setattr(unified_ai.wechat_service, "create_draft", create_draft)

    response = await client.post(
        "/api/ai/auto-generate",
        json={"topic": "古文阅读", "enable_wechat_publish": True},
    )

    assert response.status_code == 422
    get_access_token.assert_not_awaited()
    upload_media.assert_not_awaited()
    create_draft.assert_not_awaited()


@pytest.mark.asyncio
async def test_wechat_service_write_methods_fail_closed_before_http(monkeypatch):
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", False, raising=False)
    service = WeChatPublishService()
    service.http_client.post = AsyncMock()

    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.upload_media("token", "image", "missing.jpg")
    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.upload_article_image("token", "missing.jpg")
    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.upload_permanent_material("token", "image", "missing.jpg")
    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.create_draft("token", "title", "author", "digest", "content", "media-id")
    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.delete_draft("token", "draft-id")

    service.http_client.post.assert_not_awaited()
    await service.close()


@pytest.mark.asyncio
async def test_formal_publish_helpers_are_disabled():
    service = WeChatPublishService()
    service.http_client.post = AsyncMock()

    with pytest.raises(RuntimeError, match="formal_wechat_publish_disabled"):
        await service.publish_article("token", "draft-id")
    with pytest.raises(RuntimeError, match="formal_wechat_publish_disabled"):
        await service.auto_publish(
            "app-id",
            "secret",
            "title",
            "author",
            "digest",
            "content",
            "cover.jpg",
        )
    with pytest.raises(RuntimeError, match="formal_wechat_publish_disabled"):
        await service.auto_publish_from_markdown(
            "app-id",
            "secret",
            "title",
            "author",
            "markdown",
            "cover.jpg",
        )
    with pytest.raises(RuntimeError, match="formal_wechat_publish_disabled"):
        await service.publish_from_markdown_simple(
            "app-id",
            "secret",
            "title",
            "author",
            "markdown",
        )

    service.http_client.post.assert_not_awaited()
    await service.close()

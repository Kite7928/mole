"""Security-focused unit tests for the current WeChat service contract."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, Mock, patch

import httpx
import pytest

from app.core.config import settings
from app.services.wechat_service import WeChatPublishService


@pytest.fixture
def service():
    instance = WeChatPublishService()
    yield instance


@pytest.mark.asyncio
async def test_http_client_keeps_tls_verification_enabled():
    client = MagicMock()
    client.aclose = AsyncMock()
    with patch("app.services.wechat_service.httpx.AsyncClient", return_value=client) as client_cls:
        service = WeChatPublishService()
        assert client_cls.call_count == 0

        # 客户端为懒创建：首次访问属性时才按配置实例化
        service.http_client.get

    assert client_cls.call_args.kwargs["verify"] is True
    assert client_cls.call_args.kwargs["trust_env"] is False
    await service.close()


@pytest.mark.asyncio
async def test_get_access_token_returns_token_without_persisting_it(service):
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"access_token": "runtime-token", "expires_in": 7200}
    service.http_client.get = AsyncMock(return_value=response)

    token = await service.get_access_token("wx-app-id", "runtime-secret")

    assert token == "runtime-token"
    assert not hasattr(service, "access_token")
    assert not hasattr(service, "token_expires_at")
    await service.close()


@pytest.mark.asyncio
async def test_get_access_token_maps_tls_failure_without_retrying_insecurely(service):
    service.http_client.get = AsyncMock(side_effect=httpx.ConnectError("certificate verify failed"))

    with pytest.raises(ValueError, match="wechat_access_token_unavailable"):
        await service.get_access_token("wx-app-id", "runtime-secret")

    service.http_client.get.assert_awaited_once()
    await service.close()


@pytest.mark.asyncio
async def test_get_access_token_preserves_safe_rejection_code(service):
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"errcode": 40013, "errmsg": "invalid appid"}
    service.http_client.get = AsyncMock(return_value=response)

    with pytest.raises(ValueError) as exc_info:
        await service.get_access_token("wx-app-id", "runtime-secret")

    message = str(exc_info.value)
    assert message == "wechat_access_token_rejected:40013"
    assert "wx-app-id" not in message
    assert "runtime-secret" not in message
    await service.close()


@pytest.mark.asyncio
async def test_draft_write_methods_fail_closed_by_default(service, monkeypatch):
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", False, raising=False)
    service.http_client.post = AsyncMock()

    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.upload_media("token", "image", "missing.jpg")
    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.create_draft(
            "token",
            "title",
            "author",
            "digest",
            "content",
            "cover-id",
        )
    with pytest.raises(RuntimeError, match="wechat_draft_write_disabled"):
        await service.delete_draft("token", "draft-id")

    service.http_client.post.assert_not_awaited()
    await service.close()


@pytest.mark.asyncio
async def test_enabled_media_upload_keeps_token_out_of_logged_url(
    service,
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", True, raising=False)
    media_path = tmp_path / "cover.jpg"
    media_path.write_bytes(b"image")
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"media_id": "media-id"}
    service.http_client.post = AsyncMock(return_value=response)

    media_id = await service.upload_media("runtime-token", "image", str(media_path))

    assert media_id == "media-id"
    call = service.http_client.post.await_args
    assert "runtime-token" not in call.args[0]
    assert call.kwargs["params"]["access_token"] == "runtime-token"
    await service.close()


@pytest.mark.asyncio
async def test_enabled_create_draft_uses_only_draft_endpoint(service, monkeypatch):
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", True, raising=False)
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"media_id": "draft-id"}
    service.http_client.post = AsyncMock(return_value=response)

    draft_id = await service.create_draft(
        "runtime-token",
        "title",
        "author",
        "digest",
        "content",
        "cover-id",
    )

    assert draft_id == "draft-id"
    call = service.http_client.post.await_args
    assert call.args[0].endswith("/cgi-bin/draft/add")
    assert "freepublish" not in call.args[0]
    assert call.kwargs["params"]["access_token"] == "runtime-token"
    await service.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method_name,args",
    [
        ("publish_article", ("token", "draft-id")),
        (
            "auto_publish",
            ("app-id", "secret", "title", "author", "digest", "content", "cover.jpg"),
        ),
        (
            "auto_publish_from_markdown",
            ("app-id", "secret", "title", "author", "markdown", "cover.jpg"),
        ),
        (
            "publish_from_markdown_simple",
            ("app-id", "secret", "title", "author", "markdown"),
        ),
    ],
)
async def test_formal_publish_helpers_always_reject(service, method_name, args):
    service.http_client.post = AsyncMock()

    with pytest.raises(RuntimeError, match="formal_wechat_publish_disabled"):
        await getattr(service, method_name)(*args)

    service.http_client.post.assert_not_awaited()
    await service.close()

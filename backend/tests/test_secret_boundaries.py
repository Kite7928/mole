from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.api import wechat as wechat_api
from app.api.wechat import _get_wechat_credentials
from app.core.config import settings, validate_runtime_security_settings
from app.core.logger import redact_secrets
from app.models.ai_provider_config import AIProviderConfig
from app.models.config import AppConfig
from app.models.publish_platform import PlatformConfig
from app.models.wechat import WeChatConfig
from app.services.wechat_service import WeChatPublishService


async def test_config_status_never_returns_or_persists_runtime_secrets(client, db, monkeypatch):
    runtime_secret = "wechat-secret-for-boundary-test"
    monkeypatch.setattr(settings, "WECHAT_APP_ID", "wx-runtime-boundary", raising=False)
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", runtime_secret, raising=False)
    monkeypatch.setattr(
        settings, "OPENAI_API_KEY", "openai-secret-for-boundary-test", raising=False
    )

    response = await client.get("/api/config/")

    assert response.status_code == 200
    assert runtime_secret not in response.text
    assert "openai-secret-for-boundary-test" not in response.text
    config = response.json()["config"]
    assert "wechat_app_secret" not in config
    assert "api_key" not in config
    assert "api_key" not in AppConfig.__table__.columns
    assert "wechat_app_secret" not in AppConfig.__table__.columns
    assert "api_key" not in AIProviderConfig.__table__.columns
    assert "app_secret" not in WeChatConfig.__table__.columns
    assert "access_token" not in WeChatConfig.__table__.columns
    assert "token_expires_at" not in WeChatConfig.__table__.columns
    assert "cookies" not in PlatformConfig.__table__.columns
    assert "token" not in PlatformConfig.__table__.columns
    assert "session_data" not in PlatformConfig.__table__.columns

    readiness = await client.get("/api/config/readiness")
    assert readiness.status_code == 200
    readiness_payload = readiness.json()
    assert readiness_payload["success"] is True
    assert runtime_secret not in readiness.text
    assert "openai-secret-for-boundary-test" not in readiness.text
    assert "api_key" not in readiness.text
    assert "app_secret" not in readiness.text
    assert readiness_payload["total_count"] == 3
    assert {item["id"] for item in readiness_payload["checks"]} == {"ai", "image", "wechat"}
    assert readiness_payload["checks"][2]["ready"] is True

    rsshub = await client.get("/api/config/rsshub")
    assert rsshub.status_code == 200
    rsshub_payload = rsshub.json()
    assert rsshub_payload["success"] is True
    assert "base_url" in rsshub_payload["config"]
    assert runtime_secret not in rsshub.text

    app_id, app_secret, source = await _get_wechat_credentials(db)
    assert (app_id, app_secret, source) == ("wx-runtime-boundary", runtime_secret, "env")


async def test_config_rejects_secret_submission_from_browser(client):
    response = await client.post(
        "/api/config/",
        json={
            "ai_provider": "openai",
            "api_key": "do-not-store-me",
            "wechat_app_secret": "do-not-store-me-either",
        },
    )

    assert response.status_code == 422


def test_log_redaction_hides_credentials_from_rendered_messages():
    raw = "api_key=key-should-not-appear; app_secret=wechat-should-not-appear"
    logger = logging.getLogger("secret-boundary-test")
    record = logger.makeRecord(
        logger.name,
        logging.INFO,
        __file__,
        1,
        raw,
        (),
        None,
    )

    redacted = redact_secrets(record.getMessage())

    assert "key-should-not-appear" not in redacted
    assert "wechat-should-not-appear" not in redacted
    assert "[REDACTED]" in redacted


@pytest.mark.asyncio
async def test_wechat_token_response_is_not_logged(caplog):
    token_canary = "wechat-token-canary-should-never-be-logged"
    secret_canary = "wechat-secret-canary-should-never-be-logged"
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"access_token": token_canary, "expires_in": 7200}

    service = WeChatPublishService()
    service.http_client.get = AsyncMock(return_value=response)

    with caplog.at_level(logging.INFO, logger="app"):
        token = await service.get_access_token("wx-safe-id", secret_canary)

    assert token == token_canary
    rendered = caplog.text
    assert token_canary not in rendered
    assert secret_canary not in rendered
    await service.close()


@pytest.mark.asyncio
async def test_wechat_image_rewrite_diagnostics_hide_paths_urls_and_errors(
    caplog,
    monkeypatch,
    tmp_path,
):
    path_canary = tmp_path / "signed-path-canary.jpg"
    path_canary.write_bytes(b"image")
    remote_canary = "https://mmbiz.example/image?signature=remote-url-canary"

    monkeypatch.setattr(
        wechat_api,
        "_prepare_image_for_wechat_upload",
        lambda file_path, trace_id, index: (
            file_path,
            [],
            {
                "original_size": 5,
                "prepared_size": 5,
                "compressed": False,
                "resized": False,
                "transcoded": False,
            },
        ),
    )
    monkeypatch.setattr(
        wechat_api,
        "_upload_image_with_retry",
        AsyncMock(return_value=(remote_canary, 1)),
    )

    with caplog.at_level(logging.INFO, logger="app"):
        _, stats = await wechat_api._rewrite_html_images_for_wechat(
            f'<p><img src="{path_canary.as_posix()}"></p>',
            "access-token-canary",
            "trace-safe",
        )

    rendered = caplog.text
    serialized_stats = str(stats)
    assert path_canary.as_posix() not in rendered
    assert path_canary.as_posix() not in serialized_stats
    assert remote_canary not in rendered
    assert remote_canary not in serialized_stats

    error_canary = "exception-contained-url-canary"
    monkeypatch.setattr(
        wechat_api,
        "_upload_image_with_retry",
        AsyncMock(side_effect=ValueError(error_canary)),
    )
    caplog.clear()

    with caplog.at_level(logging.WARNING, logger="app"):
        _, failed_stats = await wechat_api._rewrite_html_images_for_wechat(
            f'<p><img src="{path_canary.as_posix()}"></p>',
            "access-token-canary",
            "trace-safe",
        )

    assert error_canary not in caplog.text
    assert error_canary not in str(failed_stats)


@pytest.mark.asyncio
async def test_wechat_diagnostic_payloads_hide_paths_media_ids_and_local_ip(
    caplog,
    monkeypatch,
    tmp_path,
):
    path_canary = tmp_path / "diagnostic-local-path-canary.jpg"
    path_canary.write_bytes(b"image")
    media_id_canary = "wechat-media-id-canary-should-not-be-returned"
    article = SimpleNamespace(cover_image_url=path_canary.as_posix(), title="测试文章")
    result = Mock()
    result.scalar_one_or_none.return_value = article
    db = AsyncMock()
    db.execute.return_value = result

    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", True, raising=False)
    monkeypatch.setattr(settings, "WECHAT_APP_ID", "wx-diagnostic", raising=False)
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "diagnostic-secret", raising=False)
    monkeypatch.setattr(
        wechat_api,
        "_get_wechat_credentials",
        AsyncMock(return_value=("wx-diagnostic", "diagnostic-secret", "database")),
    )
    monkeypatch.setattr(
        wechat_api.wechat_service,
        "get_access_token",
        AsyncMock(return_value="diagnostic-token"),
    )
    monkeypatch.setattr(
        wechat_api.wechat_service,
        "upload_permanent_material",
        AsyncMock(return_value=media_id_canary),
    )

    with caplog.at_level(logging.INFO, logger="app"):
        upload_result = await wechat_api.test_cover_upload(1, db)
        diagnose_result = await wechat_api.diagnose_wechat_connection(db)

    rendered = caplog.text
    serialized = str(upload_result)
    assert path_canary.as_posix() not in rendered
    assert path_canary.as_posix() not in serialized
    assert media_id_canary not in rendered
    assert media_id_canary not in serialized
    assert "media_id" not in upload_result
    assert "local_ip" not in diagnose_result


async def test_wechat_connection_error_does_not_return_raw_exception(client, monkeypatch):
    exception_canary = "signed-url-or-provider-response-canary"
    monkeypatch.setattr(settings, "WECHAT_APP_ID", "wx-safe-id", raising=False)
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "safe-secret", raising=False)
    monkeypatch.setattr(
        wechat_api.wechat_service,
        "get_access_token",
        AsyncMock(side_effect=RuntimeError(exception_canary)),
    )

    response = await client.post("/api/wechat/test")

    assert response.status_code == 500
    assert exception_canary not in response.text


def test_wechat_image_precheck_errors_do_not_embed_local_paths(tmp_path):
    missing_path = tmp_path / "missing-local-path-canary.jpg"

    with pytest.raises(ValueError, match="wechat_image_file_missing") as exc_info:
        wechat_api._prepare_image_for_wechat_upload(
            missing_path.as_posix(),
            "trace-safe",
            1,
        )

    assert missing_path.as_posix() not in str(exc_info.value)


def test_production_requires_secure_session_transport(monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "password", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "session-secret", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECURE", False, raising=False)

    with pytest.raises(RuntimeError, match="HTTPS"):
        validate_runtime_security_settings()


@pytest.mark.parametrize(
    "flag_name",
    [
        "WECHAT_DRAFT_WRITES_ENABLED",
        "LEGACY_PLATFORM_PUBLISH_ENABLED",
        "LEGACY_STATS_SYNC_ENABLED",
    ],
)
def test_production_rejects_legacy_external_write_flags(monkeypatch, flag_name):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "password", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "session-secret", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECURE", True, raising=False)
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", False, raising=False)
    monkeypatch.setattr(settings, "LEGACY_PLATFORM_PUBLISH_ENABLED", False, raising=False)
    monkeypatch.setattr(settings, "LEGACY_STATS_SYNC_ENABLED", False, raising=False)
    monkeypatch.setattr(settings, flag_name, True, raising=False)

    with pytest.raises(RuntimeError, match=flag_name):
        validate_runtime_security_settings()


async def test_image_provider_config_rejects_or_hides_browser_secrets(client, db):
    rejected = await client.post(
        "/api/image-providers/configs",
        json={
            "provider_type": "tongyi_wanxiang",
            "name": "unsafe image provider",
            "api_config": {"api_key": "must-not-be-persisted"},
        },
    )
    assert rejected.status_code == 422

    from app.models.image_provider_config import ImageProviderConfig

    db.add(
        ImageProviderConfig(
            provider_type="tongyi_wanxiang",
            name="legacy image provider",
            api_config='{"api_key": "legacy-secret", "model": "wanx-v1"}',
        )
    )
    await db.commit()

    response = await client.get("/api/image-providers/configs")

    assert response.status_code == 200
    assert "legacy-secret" not in response.text
    assert '"api_key"' not in response.text


async def test_wechat_ui_credentials_are_encrypted_and_never_echoed(client, db, monkeypatch):
    from sqlalchemy import select

    from app.models.runtime_credential import RuntimeCredential
    from app.services.runtime_credentials import runtime_credential_service

    monkeypatch.setattr(settings, "WECHAT_APP_ID", None, raising=False)
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", None, raising=False)
    secret = "wechat-encrypted-secret-canary"

    saved = await client.post(
        "/api/wechat/config",
        json={
            "app_id": "wx-encrypted-runtime",
            "app_secret": secret,
            "draft_writes_enabled": False,
        },
    )

    assert saved.status_code == 200
    response = await client.get("/api/wechat/config")
    assert response.status_code == 200
    assert response.json()["app_id"] == "wx-encrypted-runtime"
    assert response.json()["config_source"] == "database"
    assert secret not in response.text
    assert "app_secret" not in response.json()

    stored = await runtime_credential_service.get(db, "wechat")
    assert stored["app_secret"] == secret
    record = (
        await db.execute(select(RuntimeCredential).where(RuntimeCredential.scope == "wechat"))
    ).scalar_one()
    assert secret not in record.encrypted_payload


async def test_ai_provider_key_is_encrypted_after_successful_connection_test(client, db, monkeypatch):
    from sqlalchemy import select
    from unittest.mock import AsyncMock

    from app.models.runtime_credential import RuntimeCredential
    from app.services.config_service import config_service
    from app.services.runtime_credentials import runtime_credential_service

    monkeypatch.setattr(settings, "OPENAI_API_KEY", None, raising=False)
    monkeypatch.setattr(settings, "CREDENTIAL_ENCRYPTION_SECRET", "test-encryption-secret", raising=False)
    secret = "openai-encrypted-secret-canary"
    monkeypatch.setattr(
        config_service,
        "_test_api_connection",
        AsyncMock(return_value={"success": True, "message": "ok", "model": "gpt-test", "api_protocol": "auto"}),
    )
    monkeypatch.setattr(
        "app.services.unified_ai_service.unified_ai_service.reload_configs",
        AsyncMock(),
    )

    response = await client.post(
        "/api/config/test-api",
        json={
            "ai_provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-test",
            "api_key": secret,
            "api_protocol": "auto",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["credential_saved"] is True
    assert secret not in response.text

    stored = await runtime_credential_service.get(db, "ai_provider:openai")
    assert stored["api_key"] == secret
    record = (
        await db.execute(select(RuntimeCredential).where(RuntimeCredential.scope == "ai_provider:openai"))
    ).scalar_one()
    assert secret not in record.encrypted_payload

    monkeypatch.setattr(settings, "OPENAI_API_KEY", None, raising=False)
    await runtime_credential_service.hydrate_settings(db)
    assert settings.OPENAI_API_KEY == secret


async def test_image_provider_ui_key_is_encrypted_reloadable_and_clearable(client, db, monkeypatch):
    from sqlalchemy import select

    from app.api import image_providers as image_provider_api
    from app.models.runtime_credential import RuntimeCredential
    from app.services.runtime_credentials import runtime_credential_service

    monkeypatch.setattr(settings, "LEONARDO_API_KEY", None, raising=False)
    monkeypatch.setitem(image_provider_api._DEPLOYMENT_IMAGE_PROVIDER_KEYS, "LEONARDO_API_KEY", None)
    secret = "leonardo-encrypted-secret-canary"

    created = await client.post(
        "/api/image-providers/configs",
        json={
            "provider_type": "leonardo",
            "name": "Leonardo runtime",
            "api_config": {"base_url": "https://cloud.leonardo.ai/api/rest/v1", "model": "runtime-model"},
            "default_params": {"width": 900, "height": 500, "style": "professional"},
            "api_key": secret,
            "priority": 3,
        },
    )

    assert created.status_code == 200
    config_id = created.json()["config_id"]
    response = await client.get(f"/api/image-providers/configs/{config_id}")
    assert response.status_code == 200
    assert response.json()["config"]["configured"] is True
    assert secret not in response.text
    assert "api_key" not in response.json()["config"]["api_config"]

    stored = await runtime_credential_service.get(db, "image_provider:leonardo")
    assert stored["api_key"] == secret
    record = (
        await db.execute(
            select(RuntimeCredential).where(RuntimeCredential.scope == "image_provider:leonardo")
        )
    ).scalar_one()
    assert secret not in record.encrypted_payload

    # Simulate process restart: runtime settings are rebuilt from encrypted storage.
    monkeypatch.setattr(settings, "LEONARDO_API_KEY", None, raising=False)
    await runtime_credential_service.hydrate_settings(db)
    assert settings.LEONARDO_API_KEY == secret

    cleared = await client.put(
        f"/api/image-providers/configs/{config_id}",
        json={"api_key": ""},
    )
    assert cleared.status_code == 200
    assert await runtime_credential_service.get(db, "image_provider:leonardo") == {}
    reloaded = await client.get(f"/api/image-providers/configs/{config_id}")
    assert reloaded.json()["config"]["configured"] is False

"""Regression coverage for the application import and lifespan boundary."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest


def test_application_module_imports_without_optional_runtime_crash():
    import app.main

    assert app.main.app.title


def test_custom_json_encoder_supports_datetime_values():
    import app.main as main

    value = datetime(2026, 7, 14, 12, 30, tzinfo=timezone.utc)

    assert main.custom_json_encoder(value) == "2026-07-14T12:30:00+00:00"


@pytest.mark.asyncio
async def test_lifespan_uses_only_defined_service_lifecycle_hooks(monkeypatch):
    import app.main as main
    from app.core import database

    monkeypatch.setattr(main.settings, "DEBUG", True)

    @asynccontextmanager
    async def fake_session_context():
        yield object()

    monkeypatch.setattr(main, "init_db", AsyncMock())
    monkeypatch.setattr(main, "close_db", AsyncMock())
    monkeypatch.setattr(main.unified_ai_service, "initialize", AsyncMock())
    monkeypatch.setattr(main.unified_ai_service, "close", AsyncMock())
    monkeypatch.setattr(main, "initialize_task_queue", AsyncMock())
    monkeypatch.setattr(main, "close_task_queue", AsyncMock())
    monkeypatch.setattr(database, "async_session_maker", lambda: fake_session_context())
    monkeypatch.setattr(main.image_provider_manager, "initialize_default_configs", AsyncMock(return_value=[]))

    for service in (
        main.news_fetcher_service,
        main.image_generation_service,
        main.hotspot_service,
        main.wechat_service,
    ):
        monkeypatch.setattr(service, "close", AsyncMock())

    async with main.lifespan(main.app):
        pass


def test_project_metadata_declares_arq_runtime_dependency():
    project_file = Path(__file__).parents[1] / "pyproject.toml"

    assert '"arq==0.25.0"' in project_file.read_text(encoding="utf-8")

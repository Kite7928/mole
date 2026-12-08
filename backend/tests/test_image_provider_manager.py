from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.image_provider_manager import ImageProviderManager


@pytest.mark.asyncio
async def test_initialize_default_configs_backfills_missing_defaults(monkeypatch):
    manager = ImageProviderManager()
    db = SimpleNamespace()

    monkeypatch.setattr(manager, "get_all_configs", AsyncMock(return_value=[{"provider_type": "tongyi_wanxiang"}]))
    monkeypatch.setattr(manager, "_clear_tongyi_provider_cache", AsyncMock())
    monkeypatch.setattr(manager, "apply_pollinations_pexels_strategy", AsyncMock(return_value={"updated": 1}))
    monkeypatch.setattr(
        manager,
        "create_config",
        AsyncMock(side_effect=[
            SimpleNamespace(id=2, name="Pollinations.ai（主图源）"),
            SimpleNamespace(id=3, name="Pexels免费图库"),
        ]),
    )

    created = await manager.initialize_default_configs(db)  # type: ignore[arg-type]

    assert [item["type"] for item in created] == ["pollinations", "pexels"]
    assert manager.create_config.await_count == 2
    manager.apply_pollinations_pexels_strategy.assert_awaited_once()


@pytest.mark.asyncio
async def test_apply_pollinations_pexels_strategy_enables_tongyi_when_keyed(monkeypatch):
    manager = ImageProviderManager()

    tongyi = SimpleNamespace(
        provider_type="tongyi_wanxiang",
        is_enabled=False,
        is_default=True,
        priority=0,
        name="通义",
        api_config='{"model": "wanx-v1"}',
    )
    pollinations = SimpleNamespace(provider_type="pollinations", is_enabled=False, is_default=False, priority=1, name="P", api_config="{}")
    pexels = SimpleNamespace(provider_type="pexels", is_enabled=False, is_default=False, priority=2, name="X", api_config="{}")

    class _Result:
        def scalars(self):
            return SimpleNamespace(all=lambda: [tongyi, pollinations, pexels])

    db = SimpleNamespace(
        execute=AsyncMock(return_value=_Result()),
        commit=AsyncMock(),
    )
    monkeypatch.setattr(manager, "invalidate_provider_cache", AsyncMock())

    import app.core.config as core_config
    monkeypatch.setattr(core_config.settings, "PEXELS_API_KEY", "pexels-test-key")
    monkeypatch.setattr(core_config.settings, "TONGYI_WANXIANG_API_KEY", "tongyi-test-key")
    monkeypatch.setattr(core_config.settings, "COGVIEW_API_KEY", None)

    result = await manager.apply_pollinations_pexels_strategy(db)  # type: ignore[arg-type]

    assert result["strategy"] == "pollinations>pexels>tongyi"
    assert result["tongyi_enabled"] is True
    assert tongyi.is_enabled is True
    assert tongyi.is_default is False
    assert tongyi.priority == 2
    assert "wanx2.1-t2i-turbo" in tongyi.api_config
    assert pollinations.is_enabled is True
    assert pollinations.is_default is True
    assert pollinations.priority == 0
    assert pexels.is_enabled is True
    assert pexels.priority == 1
    db.commit.assert_awaited()

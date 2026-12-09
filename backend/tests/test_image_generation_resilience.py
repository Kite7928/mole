from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import httpx

from app.services.article_image_service import ArticleImageService
from app.services.image_provider_manager import ImageProviderManager
from app.services.image_providers import BaseImageProvider, PexelsProvider, PollinationsProvider, TongyiWanxiangProvider


def test_compact_prompt_prefers_title_and_stays_short():
    long_prompt = """为微信公众号文章创作封面图
文章主题：为微信公众号文章《28星宿配对藏玄机！90%的人不知道的合婚密码》创作一张精美的封面图。

【风格要求】写实摄影风格，真实自然，高清晰度
【画面元素】realistic, photography, natural
""" + ("多余说明" * 80)

    compact = BaseImageProvider.compact_prompt(long_prompt, max_length=220)
    assert "28星宿配对" in compact
    assert "\n" not in compact
    assert len(compact) <= 220


def test_tongyi_style_aliases_cover_realistic_and_angle_bracket():
    provider = TongyiWanxiangProvider({"api_key": "sk-test"})
    # 直接复用 generate 内映射逻辑的等价校验：compact + 中文路径
    compact = provider._convert_to_chinese_prompt(
        "为微信公众号文章创作封面图\n文章主题：为文章《合婚密码》创作一张精美的封面图。"
    )
    assert "合婚密码" in compact
    assert "《为微信公众号" not in compact


def test_compact_prompt_prefers_paragraph_subject_over_article_title():
    prompt = "为文章《星宿合婚》的段落《金牛座与天蝎座》创作一张配图。"
    compact = BaseImageProvider.compact_prompt(prompt)

    assert "金牛座与天蝎座" in compact
    assert compact.startswith("金牛座与天蝎座")


def test_compact_prompt_keeps_specific_paragraph_scene():
    prompt = """为文章《古人如何读书》的段落《核心段落1》创作一张配图。
【段落内容】夜晚书房里，一名青年在竹简和线装书之间做批注，窗外有微雨和暖色灯光。
【风格要求】编辑部纪实摄影，克制自然
【构图要求】人物位于左侧三分线，右侧留出呼吸空间
【避免】文字、水印、海报、拼贴、畸形手指
"""

    compact = BaseImageProvider.compact_prompt(prompt, max_length=220)

    assert "核心段落1" not in compact or "书房" in compact
    assert "书房" in compact
    assert "竹简" in compact or "线装书" in compact
    assert "无文字" in compact
    assert len(compact) <= 220


def test_compact_prompt_collapses_repeated_subject():
    prompt = "总模型：保持期待，保持期待，但别太着急——好东西值得等。"
    compact = BaseImageProvider.compact_prompt(prompt, max_length=220, positive_only=True)
    assert compact.count("保持期待") == 1
    assert "保持期待，保持期待" not in compact


@pytest.mark.asyncio
async def test_tongyi_poll_failure_surfaces_provider_message():
    provider = TongyiWanxiangProvider({"api_key": "sk-test"})

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "output": {
                    "task_status": "FAILED",
                    "code": "Throttling.RateQuota",
                    "message": "Task throttled",
                }
            }

    provider.http_client.get = AsyncMock(return_value=_Resp())
    result = await provider._poll_result("task-1", "sk-test", max_attempts=1)

    assert result is None
    assert "Task throttled" in (provider.last_error or "")
    await provider.close()


@pytest.mark.asyncio
async def test_generate_cover_uses_raw_prompt_and_collects_errors(monkeypatch):
    manager = ImageProviderManager()
    manager.last_generate_error = None

    failing = MagicMock()
    failing.validate_config.return_value = True
    failing.last_error = "通义万相 API Key 无效或已过期，请在设置中更新"
    failing.generate = AsyncMock(return_value=None)

    monkeypatch.setattr(
        manager,
        "get_all_configs",
        AsyncMock(return_value=[{
            "id": 1,
            "provider_type": "tongyi_wanxiang",
            "is_enabled": True,
            "is_default": True,
            "priority": 0,
            "api_config": {},
        }]),
    )
    monkeypatch.setattr(manager, "_get_or_create_provider_by_config", lambda config: failing)
    monkeypatch.setattr(manager, "_sort_configs_for_generation", lambda configs: configs)

    path = await manager.generate_cover(
        db=SimpleNamespace(),
        title="ignored-title",
        raw_prompt="短提示：星宿配对封面",
        style="<photography>",
    )

    assert path is None
    assert failing.generate.await_count == 1
    call_kwargs = failing.generate.await_args
    assert call_kwargs.args[0] == "短提示：星宿配对封面"
    assert "通义万相" in (manager.last_generate_error or "")


@pytest.mark.asyncio
async def test_generate_cover_clears_stale_error_after_success(monkeypatch):
    manager = ImageProviderManager()
    manager.last_generate_error = "上一次请求失败"

    successful = MagicMock()
    successful.validate_config.return_value = True
    successful.generate = AsyncMock(return_value="uploads/cover-success.jpg")

    monkeypatch.setattr(
        manager,
        "get_all_configs",
        AsyncMock(return_value=[{
            "id": 1,
            "provider_type": "pollinations",
            "is_enabled": True,
            "is_default": True,
            "priority": 0,
            "api_config": {},
        }]),
    )
    monkeypatch.setattr(manager, "_get_or_create_provider_by_config", lambda config: successful)

    path = await manager.generate_cover(db=SimpleNamespace(), title="测试封面")

    assert path == "uploads/cover-success.jpg"
    assert manager.last_generate_error is None


@pytest.mark.asyncio
async def test_single_article_image_forwards_selected_provider(monkeypatch):
    service = ArticleImageService()
    generate_cover = AsyncMock(return_value="uploads/cover-selected.jpg")
    monkeypatch.setattr(
        "app.services.article_image_service.image_provider_manager.generate_cover",
        generate_cover,
    )

    result = await service._generate_single_image(
        db=SimpleNamespace(),
        article_id=7,
        prompt_data={
            "prompt": "书房中的读书人，竹简与线装书，编辑部摄影",
            "style": "realistic",
            "tongyi_style": "<photography>",
            "suggested_position": "paragraph_1",
            "paragraph_title": "读书方法",
        },
        language="zh",
        provider="pexels",
    )

    assert result["success"] is True
    assert generate_cover.await_args.kwargs["provider_type"] == "pexels"


@pytest.mark.asyncio
async def test_generate_article_images_surfaces_provider_error(monkeypatch):
    service = ArticleImageService()
    article = SimpleNamespace(id=69, title="测试文章", content="段落内容", summary="摘要")

    class _Result:
        def scalar_one_or_none(self):
            return article

    db = SimpleNamespace()
    db.execute = AsyncMock(return_value=_Result())

    monkeypatch.setattr(
        "app.services.article_image_service.analyze_and_build_prompts",
        lambda **kwargs: [{
            "prompt": "为文章《测试文章》创作封面",
            "style": "realistic",
            "tongyi_style": "<photography>",
            "suggested_position": "cover",
        }],
    )
    monkeypatch.setattr(
        service,
        "_generate_single_image",
        AsyncMock(return_value={
            "position": "cover",
            "success": False,
            "error": "tongyi_wanxiang: 通义万相 API Key 无效或已过期，请在设置中更新 | pollinations: Pollinations 返回 404",
        }),
    )

    result = await service.generate_article_images(db=db, article_id=69, style="realistic", max_images=1)
    assert result["success"] is False
    assert result["success_count"] == 0
    assert "API Key" in (result.get("error") or "")


@pytest.mark.asyncio
async def test_pollinations_compacts_prompt_before_request(monkeypatch):
    provider = PollinationsProvider({})
    captured = {}

    class _Resp:
        status_code = 200
        headers = {"content-type": "image/jpeg"}
        content = b"\xff\xd8\xff" + b"0" * 32

        def raise_for_status(self):
            return None

    async def fake_get(url, timeout=60.0):
        captured["url"] = url
        return _Resp()

    provider.http_client.get = fake_get  # type: ignore[method-assign]
    monkeypatch.setattr(provider, "_generate_temp_path", lambda: "tmp_cover.jpg")
    monkeypatch.setattr("builtins.open", lambda *args, **kwargs: MagicMock(__enter__=lambda s: s, __exit__=lambda *a: None, write=lambda data: None))

    long_prompt = "为微信公众号文章创作封面图\n文章主题：28星宿配对\n" + ("细节" * 200)
    path = await provider.generate(long_prompt, width=900, height=500)
    assert path == "tmp_cover.jpg"
    assert "url" in captured
    assert len(captured["url"]) < 1200
    assert "%0A" not in captured["url"]
    await provider.close()


@pytest.mark.asyncio
async def test_pollinations_429_fails_fast_and_cools_down(monkeypatch):
    PollinationsProvider.clear_rate_limit()
    provider = PollinationsProvider({})
    calls = {"count": 0}

    class _Resp:
        status_code = 429
        headers = {"Retry-After": "30"}
        request = httpx.Request("GET", "https://image.pollinations.ai/prompt/test")

        def raise_for_status(self):
            raise httpx.HTTPStatusError("429", request=self.request, response=httpx.Response(429, request=self.request))

    async def fake_get(url, timeout=60.0):
        calls["count"] += 1
        return _Resp()

    provider.http_client.get = fake_get  # type: ignore[method-assign]
    path = await provider.generate("书房读书", width=900, height=500, max_retries=3)

    assert path is None
    assert calls["count"] == 1
    assert PollinationsProvider.is_rate_limited() is True
    assert "429" in (provider.last_error or "")
    await provider.close()
    PollinationsProvider.clear_rate_limit()


@pytest.mark.asyncio
async def test_generate_cover_skips_pollinations_during_cooldown_and_uses_pexels(monkeypatch):
    manager = ImageProviderManager()
    PollinationsProvider.mark_rate_limited(60)

    pollinations = MagicMock()
    pollinations.validate_config.return_value = True
    pollinations.generate = AsyncMock(return_value="uploads/should-not-use.jpg")

    pexels = MagicMock()
    pexels.validate_config.return_value = True
    pexels.generate = AsyncMock(return_value="uploads/pexels-fallback.jpg")

    monkeypatch.setattr(
        manager,
        "get_all_configs",
        AsyncMock(return_value=[
            {
                "id": 1,
                "provider_type": "pollinations",
                "is_enabled": True,
                "is_default": True,
                "priority": 0,
                "api_config": {},
            },
            {
                "id": 2,
                "provider_type": "pexels",
                "is_enabled": True,
                "is_default": False,
                "priority": 1,
                "api_config": {"api_key": "test"},
            },
        ]),
    )

    def _provider_for(config):
        if config.get("provider_type") == "pollinations":
            return pollinations
        return pexels

    monkeypatch.setattr(manager, "_get_or_create_provider_by_config", _provider_for)

    path = await manager.generate_cover(db=SimpleNamespace(), title="保持期待")

    assert path == "uploads/pexels-fallback.jpg"
    pollinations.generate.assert_not_awaited()
    pexels.generate.assert_awaited_once()
    PollinationsProvider.clear_rate_limit()


@pytest.mark.asyncio
async def test_pexels_401_explains_invalid_key():
    provider = PexelsProvider({"api_key": "bad-key"})
    request = httpx.Request("GET", "https://api.pexels.com/v1/search")

    class _Resp:
        status_code = 401
        headers = {}

        def raise_for_status(self):
            raise httpx.HTTPStatusError("401", request=request, response=httpx.Response(401, request=request))

    async def fake_get(url, headers=None, params=None):
        assert url == "https://api.pexels.com/v1/search"
        assert headers == {"Authorization": "bad-key"}
        assert params["query"]
        return _Resp()

    provider.http_client.get = fake_get  # type: ignore[method-assign]
    path = await provider.generate("保持期待", width=900, height=500)
    assert path is None
    assert "401" in (provider.last_error or "")
    assert "API Key" in (provider.last_error or "")
    await provider.close()

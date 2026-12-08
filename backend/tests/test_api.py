"""
API端点测试
测试news、wechat、articles、unified_ai API
"""

import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, patch, MagicMock
from app.main import app
from app.models.article import Article, ArticleStatus
from app.models.news import NewsSource
from datetime import datetime


pytestmark = pytest.mark.asyncio


class TestNewsAPI:
    """新闻API测试"""

    @patch("app.api.news_base.news_fetcher_service")
    async def test_get_hotspots(self, mock_service, client: AsyncClient):
        """测试获取热点新闻"""
        # 模拟返回数据
        mock_news = MagicMock()
        mock_news.id = 1
        mock_news.title = "测试新闻"
        mock_news.summary = "新闻摘要"
        mock_news.url = "https://example.com/news"
        mock_news.source = NewsSource.ITHOME
        mock_news.source_name = "IT之家"
        mock_news.hot_score = 85.0
        mock_news.published_at = datetime.now()
        mock_news.created_at = datetime.now()

        mock_service.fetch_all_news_extended = AsyncMock(return_value=[mock_news])

        # 测试API
        response = await client.get("/api/news/hotspots?limit=10")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert data["count"] == 1
        assert len(data["news_items"]) == 1
        assert data["news_items"][0]["title"] == "测试新闻"

    @patch("app.api.news_base.news_fetcher_service")
    async def test_refresh_news(self, mock_service, client: AsyncClient):
        """测试刷新热点新闻"""
        mock_service.fetch_news = AsyncMock(return_value=[])

        response = await client.post("/api/news/refresh", json={"source": "ithome", "limit": 20})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert data["source"] == "ithome"


class TestNewsCreateAPI:
    """新闻转文章 API 测试"""

    @patch("app.api.news_create.unified_ai_service")
    async def test_create_article_uses_selected_provider_and_model(self, mock_ai, client: AsyncClient, db):
        from app.models.news import NewsItem
        from app.services.providers import AIProvider, AIResponse, TokenUsage

        news = NewsItem(
            title="测试新闻足够长",
            summary="摘要内容",
            url="https://example.com/create-article-provider",
            source=NewsSource.ITHOME,
            source_name="IT之家",
            hot_score=88,
        )
        db.add(news)
        await db.commit()
        await db.refresh(news)

        mock_ai.initialize = AsyncMock()
        mock_ai.generate = AsyncMock(
            return_value=AIResponse(
                content="### 开篇观点\n内容足够长" * 40,
                provider=AIProvider.STEPFUN,
                model="step-3.7-flash",
                token_usage=TokenUsage(10, 20, 30),
            )
        )

        response = await client.post(
            f"/api/news/{news.id}/create-article",
            json={
                "style": "classic",
                "ai_provider": "stepfun",
                "model": "step-3.7-flash",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        mock_ai.generate.assert_awaited()
        call = mock_ai.generate.await_args
        assert call.kwargs["provider"] == AIProvider.STEPFUN
        assert call.kwargs["model"] == "step-3.7-flash"


class TestWeChatAPI:
    """微信API测试"""

    async def test_get_wechat_config(self, client: AsyncClient):
        """测试获取微信配置"""
        response = await client.get("/api/wechat/config")

        assert response.status_code == 200
        data = response.json()
        assert "app_id" in data
        assert "app_secret" not in data
        assert "app_id_masked" in data
        assert data["config_source"] == "env"
        assert "configured" in data
        assert "app_id_configured" in data
        assert "app_secret_configured" in data
        assert "draft_writes_enabled" in data

    @patch("app.api.wechat.wechat_service")
    async def test_test_wechat_connection(self, mock_service, client: AsyncClient, monkeypatch):
        """测试微信连接"""
        from app.core.config import settings

        monkeypatch.setattr(settings, "WECHAT_APP_ID", "wx-test-app-id", raising=False)
        monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "wx-test-app-secret", raising=False)
        mock_service.get_access_token = AsyncMock(return_value="test_token")

        response = await client.post("/api/wechat/test")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True

    @patch("app.services.wechat_service.wechat_service")
    async def test_test_wechat_connection_rejected_appid_message(self, mock_service, client: AsyncClient, monkeypatch):
        """测试微信连接失败时保留安全可读提示"""
        from app.core.config import settings

        monkeypatch.setattr(settings, "WECHAT_APP_ID", "wx-safe-id", raising=False)
        monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "safe-secret", raising=False)
        mock_service.get_access_token = AsyncMock(side_effect=ValueError("wechat_access_token_rejected:40013"))

        response = await client.post("/api/config/test-wechat")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        assert "AppID 无效" in data["message"]

    @patch("app.api.wechat.wechat_service")
    async def test_wechat_diagnose_reports_real_appid_failure(self, mock_service, client: AsyncClient, monkeypatch):
        """测试微信诊断接口返回真实的 access_token 失败原因"""
        from app.core.config import settings

        monkeypatch.setattr(settings, "WECHAT_APP_ID", "wx-safe-id", raising=False)
        monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "safe-secret", raising=False)
        mock_service.get_access_token = AsyncMock(side_effect=ValueError("wechat_access_token_rejected:40013"))

        response = await client.get("/api/wechat/diagnose")

        assert response.status_code == 200
        data = response.json()
        assert data["configured"] is True
        assert data["access_token"]["ok"] is False
        assert data["access_token"]["detail"]["error_code"] == "wechat_access_token_rejected:40013"
        assert "AppID 无效" in data["access_token"]["detail"]["message"]

    @patch("app.api.wechat.wechat_service")
    async def test_publish_to_wechat(self, mock_service, client: AsyncClient):
        """测试发布到微信"""
        mock_service.get_access_token = AsyncMock(return_value="test_token")
        mock_service.create_draft = AsyncMock(return_value="draft_id_123")

        response = await client.post(
            "/api/wechat/publish",
            json={"title": "测试文章", "content": "<p>内容</p>", "digest": "摘要", "author": "作者"},
        )

        assert response.status_code == 503
        mock_service.get_access_token.assert_not_awaited()
        mock_service.create_draft.assert_not_awaited()


class TestArticlesAPI:
    """文章API测试"""

    async def test_get_articles(self, client: AsyncClient):
        """测试获取文章列表"""

        response = await client.get("/api/articles/?skip=0&limit=20")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    async def test_create_article(self, client: AsyncClient):
        """测试创建文章"""

        response = await client.post(
            "/api/articles/",
            json={"title": "测试文章", "content": "这是文章内容", "summary": "文章摘要"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "测试文章"
        assert data["content"] == "这是文章内容"


class TestUnifiedAIAPI:
    """AI服务API测试"""

    @patch("app.api.unified_ai.ai_writer_service")
    async def test_generate_titles(self, mock_service, client: AsyncClient):
        """测试生成标题"""
        mock_service.generate_titles = AsyncMock(
            return_value=[
                {"title": "测试标题1", "click_rate": 85},
                {"title": "测试标题2", "click_rate": 80},
            ]
        )

        response = await client.post("/api/ai/generate-titles", json={"topic": "测试主题", "count": 2})

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        assert data[0]["title"] == "测试标题1"

    @patch("app.api.unified_ai.AsyncOpenAI")
    @patch("app.api.unified_ai.httpx.AsyncClient")
    @patch("app.api.unified_ai.get_config_from_db")
    async def test_generate_titles_with_custom_runtime(self, mock_get_config, mock_httpx_client, mock_async_openai, client: AsyncClient):
        """测试自定义服务配置的标题生成"""
        http_response = MagicMock()
        http_response.status_code = 200
        http_response.text = '[{"title": "自定义标题", "click_rate": 91}]'
        http_response.json.return_value = {
            "choices": [{"message": {"content": '[{"title": "自定义标题", "click_rate": 91}]'}}]
        }

        mock_http_client = AsyncMock()
        mock_http_client.__aenter__.return_value = mock_http_client
        mock_http_client.post = AsyncMock(return_value=http_response)
        mock_httpx_client.return_value = mock_http_client

        response = await client.post(
            "/api/ai/generate-titles",
            json={
                "topic": "测试主题",
                "count": 1,
                "model": "custom-model",
                "base_url": "https://custom.example/v1",
                "api_key": "custom-key",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data[0]["title"] == "自定义标题"
        mock_get_config.assert_not_awaited()
        mock_async_openai.assert_not_called()
        call = mock_http_client.post.await_args
        assert call.args[0] == "https://custom.example/v1/chat/completions"
        assert call.kwargs["headers"]["Authorization"] == "Bearer custom-key"

    @patch("app.api.unified_ai._gemini_generate_text", new_callable=AsyncMock)
    async def test_generate_titles_uses_gemini_native_for_gemini_model(self, mock_gemini, client: AsyncClient):
        """Gemini 模型应走原生 generateContent，而不是 OpenAI chat.completions。"""
        mock_gemini.return_value = '[{"title": "Gemini标题", "click_rate": 88}]'

        response = await client.post(
            "/api/ai/generate-titles",
            json={
                "topic": "测试主题",
                "count": 1,
                "model": "gemini-2.0-flash",
                "base_url": "https://generativelanguage.googleapis.com/v1beta",
                "api_key": "gemini-key",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data[0]["title"] == "Gemini标题"
        mock_gemini.assert_awaited_once()

    def test_extract_chat_message_text_ignores_reasoning_content(self):
        """推理模型的思维链绝不能被当作正文返回。

        content 为空、仅有 reasoning_content 时必须返回空字符串，
        否则整段"审题式"思考会污染文章正文。
        """
        from app.api.unified_ai import _extract_chat_message_text

        class Message:
            def __init__(self):
                self.content = ""
                self.reasoning_content = "用户现在需要写一篇关于星宿的文章，首先得遵守所有约束……"
                self.refusal = None

        assert _extract_chat_message_text(Message()) == ""

    def test_extract_chat_message_text_prefers_content(self):
        """有正式 content 时正常返回正文。"""
        from app.api.unified_ai import _extract_chat_message_text

        class Message:
            def __init__(self):
                self.content = "这是成品正文。"
                self.reasoning_content = "这是思考过程，不应出现。"
                self.refusal = None

        assert _extract_chat_message_text(Message()) == "这是成品正文。"

    def test_extract_chat_message_text_strips_inline_think_block(self):
        """剥离内联在正文中的 <think>...</think> 思维链块。"""
        from app.api.unified_ai import _extract_chat_message_text

        class Message:
            def __init__(self):
                self.content = "<think>我先想想怎么写</think>\n# 正文标题\n\n正文内容。"
                self.refusal = None

        result = _extract_chat_message_text(Message())
        assert "我先想想" not in result
        assert "正文标题" in result

    @patch("app.api.unified_ai.ai_writer_service")
    async def test_generate_content(self, mock_service, client: AsyncClient):
        """测试生成正文"""
        mock_service.generate_content = AsyncMock(
            return_value={"content": "生成的文章内容", "summary": "文章摘要", "quality_score": 85.0}
        )

        response = await client.post(
            "/api/ai/generate-content", json={"topic": "测试主题", "title": "测试标题"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["content"] == "生成的文章内容"
        assert data["quality_score"] == 85.0

    @patch("app.api.config.httpx.AsyncClient")
    async def test_probe_models(self, mock_async_client, client: AsyncClient):
        """测试模型探测接口"""
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "data": [
                {"id": "model-a"},
                {"id": "gpt-5-nano [渠道id:33][輸出3k上限]", "name": "gpt-5-nano [渠道id:33][輸出3k上限]"},
            ]
        }
        mock_response.raise_for_status = MagicMock()

        mock_http_client = AsyncMock()
        mock_http_client.__aenter__.return_value = mock_http_client
        mock_http_client.get = AsyncMock(return_value=mock_response)
        mock_async_client.return_value = mock_http_client

        response = await client.post(
            "/api/config/models/probe",
            json={"base_url": "https://custom.example/v1", "api_key": "sk-" + "a" * 40},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert data["models"][0]["id"] == "gpt-5-nano"
        assert data["models"][1]["id"] == "model-a"

    @patch("openai.AsyncOpenAI")
    @patch("httpx.AsyncClient")
    async def test_ai_connection_uses_gemini_native_fallback(self, mock_httpx_client, mock_async_openai):
        """测试 Gemini 原生接口在 OpenAI 兼容测试失败时仍可连接成功"""
        from app.services.config_service import config_service

        openai_client = MagicMock()
        openai_client.chat.completions.create = AsyncMock(side_effect=RuntimeError("openai-compatible-failed"))
        openai_context = AsyncMock()
        openai_context.__aenter__.return_value = openai_client
        mock_async_openai.return_value = openai_context

        gemini_response = MagicMock()
        gemini_response.raise_for_status = MagicMock()
        http_client = AsyncMock()
        http_client.__aenter__.return_value = http_client
        http_client.post = AsyncMock(return_value=gemini_response)
        mock_httpx_client.return_value = http_client

        result = await config_service._test_api_connection(
            api_key="runtime-key",
            base_url="https://ai.example.com/gemini/v1",
            model="models/gemini-3.1-flash-lite-preview",
        )

        assert result["success"] is True
        http_client.post.assert_awaited_once()
        call = http_client.post.await_args
        assert call.args[0].endswith("/models/gemini-3.1-flash-lite-preview:generateContent")
        assert call.kwargs["headers"]["Authorization"] == "Bearer runtime-key"
        assert call.kwargs["headers"]["x-goog-api-key"] == "runtime-key"

    @patch("openai.AsyncOpenAI")
    @patch("httpx.AsyncClient")
    async def test_ai_connection_keeps_chat_completions_for_compatible_gpt5(self, mock_httpx_client, mock_async_openai):
        """One Hub / 中转站的 gpt-5 走裸 POST /v1/chat/completions，不用 SDK 头。"""
        from app.services.config_service import config_service

        http_response = MagicMock()
        http_response.status_code = 200
        http_response.text = '{"choices":[{"message":{"content":"hi"}}]}'
        http_response.json.return_value = {"choices": [{"message": {"content": "hi"}}]}

        http_client = AsyncMock()
        http_client.__aenter__.return_value = http_client
        http_client.post = AsyncMock(return_value=http_response)
        mock_httpx_client.return_value = http_client

        result = await config_service._test_api_connection(
            api_key="Bearer runtime-key",
            base_url="https://one-hub.example/v1",
            model="gpt-5-nano [渠道id:33][輸出3k上限]",
        )

        assert result["success"] is True
        assert result["model"] == "gpt-5-nano"
        mock_async_openai.assert_not_called()
        http_client.post.assert_awaited_once()
        call = http_client.post.await_args
        assert call.args[0] == "https://one-hub.example/v1/chat/completions"
        assert call.kwargs["headers"]["Authorization"] == "Bearer runtime-key"
        assert call.kwargs["headers"]["Content-Type"] == "application/json"
        assert "User-Agent" not in call.kwargs["headers"]
        assert call.kwargs["json"]["model"] == "gpt-5-nano"
        assert call.kwargs["json"]["max_tokens"] == 10

    @patch("openai.AsyncOpenAI")
    @patch("httpx.AsyncClient")
    async def test_ai_connection_uses_responses_fallback_for_official_gpt5(self, mock_httpx_client, mock_async_openai):
        """官方 OpenAI 的 gpt-5 才回退 Responses API。"""
        from app.services.config_service import config_service

        openai_client = MagicMock()
        openai_client.chat.completions.create = AsyncMock(side_effect=RuntimeError("chat-not-supported"))
        openai_client.responses.create = AsyncMock(return_value=MagicMock())
        openai_context = AsyncMock()
        openai_context.__aenter__.return_value = openai_client
        mock_async_openai.return_value = openai_context

        http_client = AsyncMock()
        http_client.__aenter__.return_value = http_client
        mock_httpx_client.return_value = http_client

        result = await config_service._test_api_connection(
            api_key="runtime-key",
            base_url="https://api.openai.com/v1",
            model="gpt-5-nano",
        )

        assert result["success"] is True
        chat_call = openai_client.chat.completions.create.await_args
        assert chat_call.kwargs["max_completion_tokens"] == 10
        assert "max_tokens" not in chat_call.kwargs
        openai_client.responses.create.assert_awaited_once_with(
            model="gpt-5-nano",
            input="Hello",
            max_output_tokens=10,
        )

    @patch("openai.AsyncOpenAI")
    @patch("httpx.AsyncClient")
    async def test_ai_connection_respects_explicit_responses_protocol(self, mock_httpx_client, mock_async_openai):
        """Explicit Responses protocol should skip Chat Completions entirely."""
        from app.services.config_service import config_service

        openai_client = MagicMock()
        openai_client.chat.completions.create = AsyncMock()
        openai_client.responses.create = AsyncMock(return_value=MagicMock())
        openai_context = AsyncMock()
        openai_context.__aenter__.return_value = openai_client
        mock_async_openai.return_value = openai_context

        http_client = AsyncMock()
        http_client.__aenter__.return_value = http_client
        mock_httpx_client.return_value = http_client

        result = await config_service._test_api_connection(
            api_key="runtime-key",
            base_url="https://compatible.example/v1",
            model="gpt-5.6-sol",
            api_protocol="responses",
        )

        assert result["success"] is True
        assert result["api_protocol"] == "responses"
        openai_client.chat.completions.create.assert_not_awaited()
        openai_client.responses.create.assert_awaited_once()

    @patch("app.api.unified_ai.ai_writer_service")
    @patch("app.api.unified_ai.image_service")
    @patch("app.api.unified_ai.wechat_service")
    async def test_auto_generate(self, mock_wechat, mock_image, mock_ai, client: AsyncClient):
        """测试一键全自动生成"""
        # 模拟AI服务
        mock_ai.generate_titles = AsyncMock(return_value=[{"title": "自动生成的标题", "click_rate": 90}])
        mock_ai.generate_content = AsyncMock(
            return_value={"content": "自动生成的内容", "summary": "自动生成的摘要", "quality_score": 88.0}
        )

        # 模拟图片服务
        mock_image.search_image = AsyncMock(return_value="/path/to/image.jpg")

        # 模拟微信服务
        mock_wechat.get_access_token = AsyncMock(return_value="test_token")
        mock_wechat.upload_media = AsyncMock(return_value="media_id_123")
        mock_wechat.create_draft = AsyncMock(return_value="draft_id_456")

        response = await client.post(
            "/api/ai/auto-generate", json={"topic": "测试主题", "enable_wechat_publish": True}
        )

        assert response.status_code == 422
        mock_wechat.get_access_token.assert_not_awaited()
        mock_wechat.upload_media.assert_not_awaited()
        mock_wechat.create_draft.assert_not_awaited()


class TestHealthAPI:
    """健康检查API测试"""

    async def test_root_endpoint(self, client: AsyncClient):
        """测试根端点"""
        response = await client.get("/")

        assert response.status_code == 200
        data = response.json()
        assert "name" in data
        assert "version" in data
        assert "status" in data

    async def test_health_endpoint(self, client: AsyncClient):
        """测试健康检查端点"""
        response = await client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    @patch("app.api.health.get_db")
    async def test_services_health(self, mock_get_db, client: AsyncClient):
        """测试服务健康检查"""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_get_db.return_value = mock_db

        response = await client.get("/api/health/services")

        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "services" in data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

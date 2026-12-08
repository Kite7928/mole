"""Regression tests for the constrained RSS/RSSHub news fetcher."""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch

import pytest

from app.core.config import Settings, settings
from app.models.news import NewsItem, NewsSource
from app.services.news_fetcher import NewsFetcherService


RSS_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>测试新闻1</title>
      <link>https://example.com/1</link>
      <description><![CDATA[<p>测试摘要1</p>]]></description>
      <content:encoded><![CDATA[<p>内容1 <img src="https://example.com/img1.jpg" /></p>]]></content:encoded>
      <pubDate>Mon, 14 Jul 2026 12:00:00 GMT</pubDate>
    </item>
    <item>
      <title>测试新闻2</title>
      <link>https://example.com/2</link>
      <description><![CDATA[<p>测试摘要2</p>]]></description>
      <pubDate>Mon, 14 Jul 2026 10:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>""".encode("utf-8")

RSS_WITHOUT_IMAGE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><item>
  <title>无图片新闻</title><link>https://example.com/noimg</link>
  <description>摘要</description><pubDate>Mon, 14 Jul 2026 12:00:00 GMT</pubDate>
</item></channel></rss>""".encode("utf-8")


@pytest.fixture
def news_fetcher():
    return NewsFetcherService()


@pytest.fixture
def rss_response():
    response = Mock()
    response.content = RSS_FEED
    response.raise_for_status = Mock()
    return response


class TestNewsFetcherService:
    def test_rss_proxy_environment_is_disabled_by_default(self):
        assert Settings.model_fields["RSS_FETCH_TRUST_ENV"].default is False

    def test_initialization_forwards_explicit_rss_proxy_setting(self, monkeypatch):
        monkeypatch.setattr(settings, "RSS_FETCH_TRUST_ENV", True, raising=False)

        with patch("app.services.news_fetcher.httpx.AsyncClient") as client_class:
            service = NewsFetcherService()
            assert client_class.call_count == 0

            # 客户端为懒创建：首次访问属性时才按配置实例化
            service.http_client.get

        assert client_class.call_args.kwargs["trust_env"] is True

    def test_initialization_keeps_only_supported_core_rss_sources(self, news_fetcher):
        assert set(news_fetcher.sources) == {
            NewsSource.ITHOME,
            NewsSource.KR36,
            NewsSource.SSPAI,
            NewsSource.HUXIU,
            NewsSource.INFOQ,
            NewsSource.OSCHINA,
        }
        assert NewsSource.BAIDU not in news_fetcher.sources
        assert all(source["type"] == "rss" for source in news_fetcher.sources.values())

    @pytest.mark.asyncio
    async def test_fetch_from_ithome_uses_http_response_then_parses_rss(self, news_fetcher, rss_response):
        news_fetcher.http_client.get = AsyncMock(return_value=rss_response)

        result = await news_fetcher.fetch_news(NewsSource.ITHOME, limit=10)

        assert len(result) == 2
        assert result[0].title == "测试新闻1"
        assert result[0].url == "https://example.com/1"
        assert result[0].source == NewsSource.ITHOME
        assert result[0].cover_image_url == "https://example.com/img1.jpg"
        assert result[1].cover_image_url is None
        news_fetcher.http_client.get.assert_awaited_once_with("https://www.ithome.com/rss/")

    @pytest.mark.asyncio
    async def test_unsupported_legacy_source_is_not_collected(self, news_fetcher):
        result = await news_fetcher.fetch_news(NewsSource.BAIDU, limit=10)

        assert result == []

    @pytest.mark.asyncio
    async def test_fetch_all_news_collects_only_core_rss_sources(self, news_fetcher, rss_response):
        news_fetcher.http_client.get = AsyncMock(return_value=rss_response)

        result = await news_fetcher.fetch_all_news(limit_per_source=1)

        assert len(result) == len(news_fetcher.sources)
        assert {item.source for item in result} == set(news_fetcher.sources)
        assert result == sorted(result, key=lambda item: item.hot_score or 0, reverse=True)

    @pytest.mark.asyncio
    async def test_fetch_news_returns_empty_when_rss_request_fails(self, news_fetcher):
        news_fetcher.rss_fetch_retries = 1
        news_fetcher.http_client.get = AsyncMock(side_effect=RuntimeError("network unavailable"))

        result = await news_fetcher.fetch_news(NewsSource.ITHOME, limit=10)

        assert result == []

    @pytest.mark.asyncio
    async def test_fetch_all_news_keeps_successful_results_when_one_task_fails(self, news_fetcher):
        item = NewsItem(
            title="已成功抓取的新闻",
            summary="摘要",
            url="https://example.com/success",
            source=NewsSource.ITHOME,
            source_name="IT之家",
            hot_score=100,
        )
        news_fetcher.fetch_news = AsyncMock(
            side_effect=[ [item], RuntimeError("upstream failed"), [], [], [], [] ]
        )

        result = await news_fetcher.fetch_all_news(limit_per_source=5)

        assert result == [item]
        assert news_fetcher.fetch_news.await_count == len(news_fetcher.sources)

    def test_calculate_hot_score_is_deterministic(self, news_fetcher):
        assert news_fetcher._calculate_hot_score(datetime.now() - timedelta(minutes=30)) == 100.0
        assert news_fetcher._calculate_hot_score(datetime.now() - timedelta(hours=100)) == 50.0
        assert news_fetcher._calculate_hot_score(None) == 70.0

    def test_calculate_hot_score_decays_with_age(self, news_fetcher):
        scores = [
            news_fetcher._calculate_hot_score(datetime.now() - timedelta(hours=hours))
            for hours in (0.5, 2, 10, 20, 40, 60, 100)
        ]

        assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_fetch_news_honors_limit(self, news_fetcher, rss_response):
        news_fetcher.http_client.get = AsyncMock(return_value=rss_response)

        result = await news_fetcher.fetch_news(NewsSource.ITHOME, limit=1)

        assert len(result) == 1
        assert result[0].title == "测试新闻1"

    @pytest.mark.asyncio
    async def test_fetch_news_without_image_returns_no_cover(self, news_fetcher):
        response = Mock()
        response.content = RSS_WITHOUT_IMAGE
        response.raise_for_status = Mock()
        news_fetcher.http_client.get = AsyncMock(return_value=response)

        result = await news_fetcher.fetch_news(NewsSource.ITHOME, limit=10)

        assert len(result) == 1
        assert result[0].cover_image_url is None

    @pytest.mark.asyncio
    async def test_close_closes_http_client(self, news_fetcher):
        news_fetcher.http_client.aclose = AsyncMock()

        await news_fetcher.close()

        news_fetcher.http_client.aclose.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_rss_fetch_failure_does_not_log_external_url_or_error_detail(self, news_fetcher):
        unsafe_url = "https://private.example/feed?token=secret"
        unsafe_error = "upstream token=secret"
        news_fetcher.rss_fetch_retries = 1
        news_fetcher.http_client.get = AsyncMock(side_effect=RuntimeError(unsafe_error))

        with patch("app.services.news_fetcher.logger.warning") as warning:
            result = await news_fetcher._fetch_feed_with_retry(unsafe_url, "测试源")

        assert result is None
        log_values = " ".join(str(value) for value in warning.call_args.args)
        assert unsafe_url not in log_values
        assert unsafe_error not in log_values

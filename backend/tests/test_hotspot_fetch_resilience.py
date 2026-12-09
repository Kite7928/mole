from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.hotspot_service import HotspotService


def test_sanitize_external_url_blocks_injection_vectors():
    service = HotspotService()

    # 正常链接原样保留
    ok = "https://36kr.com/p/123?f=rss"
    assert service._sanitize_external_url(ok) == ok

    # 伪协议拒绝（javascript/data 可执行内容）
    assert service._sanitize_external_url("javascript:alert(1)") == ""
    assert service._sanitize_external_url("data:text/html;base64,xxx") == ""

    # userinfo 回调注入拒绝（https://baidu.com@evil.com 的 hostname 是 evil.com）
    assert service._sanitize_external_url("https://baidu.com@evil.com/path") == ""

    # 无 hostname、控制字符、超长拒绝
    assert service._sanitize_external_url("not-a-url") == ""
    assert service._sanitize_external_url("https://36kr.com/p/\x01id") == "https://36kr.com/p/id"
    assert service._sanitize_external_url("https://36kr.com/p/" + "a" * 1200) == ""
    assert service._sanitize_external_url(None) == ""
    assert service._sanitize_external_url("") == ""


def test_entries_to_hotspots_sanitizes_links():
    service = HotspotService()
    entries = [
        {"title": "正常话题", "link": "https://36kr.com/p/1"},
        {"title": "注入话题", "link": "javascript:alert(document.cookie)"},
        {"title": "回调注入", "link": "https://s.weibo.com@evil.example/trace"},
    ]
    hotspots = service._entries_to_hotspots(entries, source="kr36", category="tech", heat_step=100, count=10)
    by_title = {h["title"]: h for h in hotspots}
    assert by_title["正常话题"]["url"] == "https://36kr.com/p/1"
    assert by_title["注入话题"]["url"] == ""
    assert by_title["回调注入"]["url"] == ""


def test_rsshub_base_urls_deprioritize_loopback(monkeypatch):
    service = HotspotService()
    monkeypatch.setattr(
        "app.services.hotspot_service.settings.RSSHUB_BASE_URL",
        "http://localhost:1200",
        raising=False,
    )
    monkeypatch.setattr(
        "app.services.hotspot_service.settings.RSSHUB_FALLBACK_URLS",
        ["https://hub.slarker.me", "http://127.0.0.1:1200", "https://rsshub.rssforever.com"],
        raising=False,
    )

    ordered = service._rsshub_base_urls()
    assert ordered[0] == "https://hub.slarker.me"
    assert ordered[1] == "https://rsshub.rssforever.com"
    assert ordered[-2:] == ["http://localhost:1200", "http://127.0.0.1:1200"]


@pytest.mark.asyncio
async def test_fetch_kr36_prefers_official_rss(monkeypatch):
    service = HotspotService()
    monkeypatch.setattr(service, "_fetch_via_rsshub", AsyncMock(return_value=[{"title": "rsshub"}]))
    monkeypatch.setattr(
        service,
        "_fetch_via_official_rss",
        AsyncMock(return_value=[{
            "rank": 1,
            "title": "36氪官方优先",
            "url": "https://36kr.com/p/1",
            "heat": 5000,
            "source": "kr36",
            "category": "tech",
            "tags": [],
            "created_at": "2026-07-25T00:00:00",
        }]),
    )

    result = await service.fetch_kr36_hotspots(count=5)
    assert len(result) == 1
    assert result[0]["title"] == "36氪官方优先"
    service._fetch_via_official_rss.assert_awaited_once()
    service._fetch_via_rsshub.assert_not_awaited()


@pytest.mark.asyncio
async def test_entries_to_hotspots_skips_empty_title():
    service = HotspotService()
    entries = [
        SimpleNamespace(title="", link="https://a"),
        SimpleNamespace(title="有效标题", link="https://b"),
    ]
    items = service._entries_to_hotspots(
        entries,
        source="sspai",
        category="tech",
        heat_step=100,
        count=10,
    )
    assert len(items) == 1
    assert items[0]["title"] == "有效标题"
    assert items[0]["rank"] == 1


@pytest.mark.asyncio
async def test_direct_weibo_failure_returns_empty(monkeypatch):
    service = HotspotService()

    class _Boom:
        async def get(self, *args, **kwargs):
            raise RuntimeError("blocked")

    service.http_client = _Boom()  # type: ignore[assignment]
    result = await service.fetch_weibo_hotspots(count=5)
    assert result == []

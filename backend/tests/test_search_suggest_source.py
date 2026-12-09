"""搜索需求源（search_suggest）与标题需求命中维度的回归测试。"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.hotspot_service import HotspotService, HotspotSource


def _json_response(payload):
    resp = SimpleNamespace()
    resp.json = lambda: payload
    return resp


@pytest.mark.asyncio
async def test_fetch_suggest_prefers_360(monkeypatch):
    service = HotspotService()
    monkeypatch.setattr(
        service.http_client, "get",
        AsyncMock(return_value=_json_response({
            "errorcode": 0,
            "result": [
                {"word": "公众号写作怎么赚钱"},
                {"word": "公众号写作工具"},
                {"word": "公众号写作"},  # 与种子重复，应被剔除
            ],
        })),
        raising=False,
    )
    words = await service._fetch_suggest_words_for_seed("公众号写作")
    assert words == ["公众号写作怎么赚钱", "公众号写作工具"]


@pytest.mark.asyncio
async def test_fetch_suggest_falls_back_to_bing(monkeypatch):
    service = HotspotService()

    async def fail_360(*args, **kwargs):
        raise RuntimeError("360 down")

    async def ok_bing(url, params=None, **kwargs):
        assert params == {"query": "非遗"}
        return _json_response(["非遗", ["非遗是什么", "非物质文化遗产", "非遗"]])

    calls = {"n": 0}

    async def get(url, **kwargs):
        calls["n"] += 1
        if "360" in url:
            raise RuntimeError("360 down")
        return _json_response(["非遗", ["非遗是什么", "非物质文化遗产", "非遗"]])

    monkeypatch.setattr(service.http_client, "get", AsyncMock(side_effect=get), raising=False)
    words = await service._fetch_suggest_words_for_seed("非遗")
    assert words == ["非遗是什么", "非物质文化遗产"]


@pytest.mark.asyncio
async def test_fetch_search_suggest_builds_hotspots(monkeypatch):
    service = HotspotService()
    monkeypatch.setattr(
        "app.services.hotspot_service.settings.HOTSPOT_SEARCH_SEEDS",
        ["公众号写作"],
        raising=False,
    )

    async def get(url, params=None, **kwargs):
        if "360" in url:
            return _json_response({
                "result": [{"word": f"公众号写作扩展{i}"} for i in range(1, 4)],
            })
        return _json_response(["公众号写作", []])

    monkeypatch.setattr(service.http_client, "get", AsyncMock(side_effect=get), raising=False)
    hotspots = await service.fetch_search_suggest_hotspots(count=10)

    assert len(hotspots) == 3
    assert hotspots[0]["source"] == HotspotSource.SEARCH_SUGGEST.value
    assert all(h["url"].startswith("https://www.so.com/s?q=") for h in hotspots)
    assert hotspots[0]["rank"] == 1
    assert "proxy" in hotspots[0]["summary"]


def test_search_suggest_registered_in_strategy_table():
    assert HotspotSource.SEARCH_SUGGEST in HotspotService.FETCH_STRATEGIES
    assert HotspotService.FETCH_STRATEGIES[HotspotSource.SEARCH_SUGGEST] == (
        "search_suggest", "fetch_search_suggest_hotspots"
    )


@pytest.mark.asyncio
async def test_title_demand_signal_hits_and_cap():
    """纯函数行为：命中 +4/词、上限 +8、未命中零分、查询失败零分不阻断。"""
    from app.api.unified_ai import _title_demand_signal

    class FakeRows:
        def __init__(self, words):
            self._words = words

        def all(self):
            return [(w,) for w in self._words]

    class FakeDB:
        def __init__(self, words):
            self._words = words

        async def execute(self, *_a, **_k):
            return FakeRows(self._words)

    # 命中 1 个词 → +4
    db = FakeDB(["公众号写作工具", "无关词"])
    signal = await _title_demand_signal(db, "5个公众号写作工具实测")
    assert signal["hit_words"] == ["公众号写作工具"]
    assert signal["bonus"] == 4
    assert signal["trust_level"] == "proxy"

    # 命中 3 个词 → 封顶 +8
    db = FakeDB(["A工具", "B技巧", "C方法"])
    signal = await _title_demand_signal(db, "A工具与B技巧和C方法")
    assert signal["bonus"] == 8

    # 未命中 → 不扣分
    db = FakeDB(["完全无关"])
    signal = await _title_demand_signal(db, "普通标题")
    assert signal["bonus"] == 0
    assert signal["hit_words"] == []

    # 词池查询炸了 → 零分放行
    class BoomDB:
        async def execute(self, *_a, **_k):
            raise RuntimeError("db down")

    signal = await _title_demand_signal(BoomDB(), "任意标题")
    assert signal["bonus"] == 0

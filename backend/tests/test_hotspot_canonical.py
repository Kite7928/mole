"""Canonical Hotspot 适配器单测。"""

from types import SimpleNamespace

from app.schemas.hotspot_canonical import (
    CanonicalHotspot,
    build_stable_key,
    clamp_heat_score,
    from_hotspot_row,
    from_live_dict,
    from_news_item,
    serialize_canonical_list,
)


def test_from_hotspot_row_basic():
    row = SimpleNamespace(
        id=11,
        rank=2,
        title="Alpha Topic",
        url="https://example.com/a",
        source="weibo",
        category="social",
        heat=12345,
        heat_score=88.5,
        summary="s1",
        created_at=None,
    )
    item = from_hotspot_row(row)
    assert isinstance(item, CanonicalHotspot)
    assert item.origin == "hotspot_table"
    assert item.heat_score == 88.5
    assert item.heat_raw == 12345.0
    assert item.source_name == "微博热搜"
    assert item.stable_key
    assert item.published_at is None


def test_from_news_item_enum_source_and_hot_score():
    source = SimpleNamespace(value="ithome")
    item_ns = SimpleNamespace(
        id=7,
        title="Beta News",
        url="https://example.com/b",
        source=source,
        source_name="IT之家",
        summary="news summary",
        hot_score=76.2,
        published_at=None,
        created_at=None,
    )
    item = from_news_item(item_ns)
    assert item.origin == "news_item"
    assert item.source == "ithome"
    assert item.source_name == "IT之家"
    assert item.heat_score == 76.2
    assert item.heat_raw == 76.2
    assert item.stable_key == build_stable_key(
        "news_item", "ithome", "Beta News", "https://example.com/b"
    )


def test_from_live_dict_heat_aliases_and_missing_id():
    data = {
        "title": "Live Item",
        "url": "https://example.com/c",
        "heat": 999,
        "category": "tech",
        "rank": 1,
    }
    item = from_live_dict(data, source="zhihu")
    assert item.origin == "live"
    assert item.id is None
    assert item.source == "zhihu"
    assert item.heat_score == 100.0  # clamp
    assert item.heat_raw == 999.0
    assert item.stable_key


def test_clamp_and_stable_key_deterministic():
    assert clamp_heat_score(120) == 100.0
    assert clamp_heat_score(-3) == 0.0
    assert clamp_heat_score(None) == 0.0
    k1 = build_stable_key("live", "Weibo", " Hello ", "https://x")
    k2 = build_stable_key("live", "weibo", "hello", "https://x")
    assert k1 == k2


def test_coerce_heat_raw_rejects_dirty_strings():
    from app.schemas.hotspot_canonical import coerce_heat_raw

    assert coerce_heat_raw("bad") is None
    assert coerce_heat_raw(None) is None
    assert coerce_heat_raw("12.5") == 12.5
    item = from_live_dict({"title": "t", "url": "https://u", "heat": "bad"}, "weibo")
    assert item.heat_raw is None
    assert item.heat_score == 0.0

    row = SimpleNamespace(
        id=1,
        rank=1,
        title="dirty heat",
        url=None,
        source="weibo",
        category=None,
        heat="not-a-number",
        heat_score=10,
        summary=None,
        created_at=None,
    )
    row_item = from_hotspot_row(row)
    assert row_item.heat_raw is None
    assert row_item.heat_score == 10.0


def test_serialize_canonical_list_envelope():
    item = from_live_dict(
        {"title": "T", "url": "https://t", "heat_score": 10},
        source="weibo",
    )
    payload = serialize_canonical_list([item], limit=5, source="db")
    assert payload["total"] == 1
    assert payload["limit"] == 5
    assert payload["source"] == "db"
    keys = set(payload["items"][0].keys())
    required = {
        "id",
        "title",
        "url",
        "source",
        "source_name",
        "summary",
        "heat_score",
        "heat_raw",
        "rank",
        "category",
        "published_at",
        "created_at",
        "origin",
        "stable_key",
    }
    assert required.issubset(keys)

"""GET /api/hotspots Canonical 契约测试。"""

from types import SimpleNamespace

from app.api import hotspots as hotspots_api
from app.schemas.hotspot_canonical import (
    from_hotspot_row,
    from_live_dict,
    serialize_canonical_list,
)

CANONICAL_KEYS = {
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


def test_get_hotspots_serialization_path_db_shape():
    row = SimpleNamespace(
        id=1,
        rank=1,
        title="API Topic",
        url="https://example.com/api",
        source="weibo",
        category="social",
        heat=100,
        heat_score=90.0,
        summary="sum",
        created_at=None,
    )
    payload = serialize_canonical_list(
        [from_hotspot_row(row)],
        limit=20,
        source="db",
    )
    assert payload["source"] == "db"
    assert payload["limit"] == 20
    assert CANONICAL_KEYS.issubset(payload["items"][0].keys())
    assert payload["items"][0]["origin"] == "hotspot_table"
    assert payload["items"][0]["heat_score"] == 90.0


def test_get_hotspots_live_branch_shape():
    live = from_live_dict(
        {
            "title": "Live API",
            "url": "https://example.com/live",
            "heat_score": 55,
            "heat": 12,
            "rank": 3,
        },
        source="zhihu",
    )
    payload = serialize_canonical_list([live], limit=10, source="live")
    assert payload["source"] == "live"
    assert CANONICAL_KEYS.issubset(payload["items"][0].keys())
    assert payload["items"][0]["stable_key"]


def test_hotspots_module_imports_canonical_helpers():
    assert hasattr(hotspots_api, "from_hotspot_row")
    assert hasattr(hotspots_api, "from_live_dict")
    assert hasattr(hotspots_api, "serialize_canonical_list")


def test_get_hotspots_accepts_source_query_param():
    """路由签名暴露 source，供前端服务端过滤。"""
    import inspect

    sig = inspect.signature(hotspots_api.get_hotspots)
    assert "source" in sig.parameters
    assert "limit" in sig.parameters


def test_source_filter_semantics_on_serialized_items():
    rows = [
        SimpleNamespace(
            id=1,
            rank=1,
            title="Weibo A",
            url="https://example.com/w",
            source="weibo",
            category="social",
            heat=10,
            heat_score=80.0,
            summary=None,
            created_at=None,
        ),
        SimpleNamespace(
            id=2,
            rank=2,
            title="Zhihu B",
            url="https://example.com/z",
            source="zhihu",
            category="knowledge",
            heat=20,
            heat_score=70.0,
            summary=None,
            created_at=None,
        ),
    ]
    weibo_only = [from_hotspot_row(r) for r in rows if r.source == "weibo"]
    payload = serialize_canonical_list(weibo_only, limit=20, source="db")
    assert payload["total"] == 1
    assert payload["items"][0]["source"] == "weibo"

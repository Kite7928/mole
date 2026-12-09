"""Canonical Hotspot 读模型与三源适配器。"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Iterable, List, Literal, Optional

from pydantic import BaseModel, ConfigDict

Origin = Literal["hotspot_table", "news_item", "live"]

SOURCE_DISPLAY_NAMES: dict[str, str] = {
    "weibo": "微博热搜",
    "zhihu": "知乎热榜",
    "bilibili": "B站热门",
    "douyin": "抖音热点",
    "toutiao": "今日头条",
    "kr36": "36氪",
    "sspai": "少数派",
    "reddit": "Reddit",
    "bluesky": "Bluesky",
    "x_rss": "X/RSSHub",
    "ithome": "IT之家",
    "huxiu": "虎嗅",
    "infoq": "InfoQ",
    "oschina": "开源中国",
}


def display_source_name(source: str, fallback: Optional[str] = None) -> str:
    key = (source or "").strip()
    if key in SOURCE_DISPLAY_NAMES:
        return SOURCE_DISPLAY_NAMES[key]
    fb = (fallback or "").strip()
    if fb and fb != key:
        return fb
    return key or "未知来源"


class CanonicalHotspot(BaseModel):
    """跨 hotspots/news/live 的统一读契约。"""

    id: Optional[int] = None
    title: str
    url: Optional[str] = None
    source: str
    source_name: str
    summary: Optional[str] = None
    heat_score: float = 0.0
    heat_raw: Optional[float] = None
    rank: Optional[int] = None
    category: Optional[str] = None
    published_at: Optional[str] = None
    created_at: Optional[str] = None
    origin: Origin
    stable_key: str

    model_config = ConfigDict(from_attributes=False)


def build_stable_key(
    origin: str,
    source: str,
    title: str,
    url: Optional[str],
) -> str:
    title_norm = (title or "").strip().lower()
    source_norm = (source or "").strip().lower()
    url_norm = (url or "").strip()
    raw = f"{origin}|{source_norm}|{title_norm}|{url_norm}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def clamp_heat_score(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(score):
        return 0.0
    return max(0.0, min(100.0, score))


def coerce_heat_raw(value: Any) -> Optional[float]:
    """将原始热度转为 float；非法值返回 None，避免拖垮整列表。"""
    if value is None:
        return None
    try:
        raw = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(raw):
        return None
    return raw


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            return None
    text = str(value).strip()
    return text or None


def _source_str(value: Any) -> str:
    if value is None:
        return "unknown"
    if hasattr(value, "value"):
        return str(value.value)
    text = str(value).strip()
    return text or "unknown"


def from_hotspot_row(row: Any) -> CanonicalHotspot:
    source = _source_str(getattr(row, "source", None))
    title = str(getattr(row, "title", "") or "")
    url = getattr(row, "url", None) or None
    origin: Origin = "hotspot_table"
    return CanonicalHotspot(
        id=getattr(row, "id", None),
        title=title,
        url=url,
        source=source,
        source_name=display_source_name(source),
        summary=getattr(row, "summary", None),
        heat_score=clamp_heat_score(getattr(row, "heat_score", 0.0)),
        heat_raw=coerce_heat_raw(getattr(row, "heat", None)),
        rank=getattr(row, "rank", None),
        category=getattr(row, "category", None),
        published_at=None,
        created_at=_iso(getattr(row, "created_at", None)),
        origin=origin,
        stable_key=build_stable_key(origin, source, title, url),
    )


def from_news_item(item: Any) -> CanonicalHotspot:
    source = _source_str(getattr(item, "source", None))
    source_name = display_source_name(source, getattr(item, "source_name", None))
    title = str(getattr(item, "title", "") or "")
    url = getattr(item, "url", None) or None
    hot_score = getattr(item, "hot_score", 0.0)
    origin: Origin = "news_item"
    return CanonicalHotspot(
        id=getattr(item, "id", None),
        title=title,
        url=url,
        source=source,
        source_name=source_name,
        summary=getattr(item, "summary", None),
        heat_score=clamp_heat_score(hot_score),
        heat_raw=coerce_heat_raw(hot_score),
        rank=None,
        category=None,
        published_at=_iso(getattr(item, "published_at", None)),
        created_at=_iso(getattr(item, "created_at", None)),
        origin=origin,
        stable_key=build_stable_key(origin, source, title, url),
    )


def from_live_dict(data: dict, source: str) -> CanonicalHotspot:
    raw_source = _source_str(data.get("source") or source)
    title = str(data.get("title") or "")
    url = data.get("url") or None
    if isinstance(url, str) and not url.strip():
        url = None

    heat_score_val = data.get("heat_score")
    if heat_score_val is None:
        heat_score_val = data.get("hot_score")
    if heat_score_val is None:
        heat_score_val = data.get("heat")

    heat_raw_val = data.get("heat")
    if heat_raw_val is None:
        heat_raw_val = data.get("hot_score")
    if heat_raw_val is None:
        heat_raw_val = data.get("heat_score")

    origin: Origin = "live"
    raw_id = data.get("id")
    item_id: Optional[int]
    try:
        item_id = int(raw_id) if raw_id is not None else None
    except (TypeError, ValueError):
        item_id = None

    rank_val = data.get("rank")
    try:
        rank = int(rank_val) if rank_val is not None else None
    except (TypeError, ValueError):
        rank = None

    return CanonicalHotspot(
        id=item_id,
        title=title,
        url=url,
        source=raw_source,
        source_name=display_source_name(raw_source, data.get("source_name")),
        summary=data.get("summary"),
        heat_score=clamp_heat_score(heat_score_val),
        heat_raw=coerce_heat_raw(heat_raw_val),
        rank=rank,
        category=data.get("category"),
        published_at=_iso(data.get("published_at")),
        created_at=_iso(data.get("created_at")),
        origin=origin,
        stable_key=build_stable_key(origin, raw_source, title, url),
    )


def serialize_canonical_list(
    items: Iterable[CanonicalHotspot],
    *,
    limit: int,
    source: str,
) -> dict:
    dumped: List[dict] = [
        item.model_dump() if hasattr(item, "model_dump") else item.dict()
        for item in items
    ]
    return {
        "items": dumped,
        "total": len(dumped),
        "limit": limit,
        "source": source,
    }

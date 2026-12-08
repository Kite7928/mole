"""
热点新闻基础路由。
从原 news.py 提取来源列表、新闻列表、热点抓取/刷新等基础接口。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..models.news import NewsItem, NewsSource
from ..models.rss_source import RssSource as RssSourceModel
from ..services.news_fetcher import news_fetcher_service

router = APIRouter()


class NewsResponse(BaseModel):
    """新闻响应模型"""

    id: int
    title: str
    summary: str | None
    url: str
    source: str
    source_name: str
    hot_score: float
    published_at: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


class RefreshRequest(BaseModel):
    """刷新请求模型"""

    source: str = Field(
        default="ithome",
        description="新闻源：官方(ithome, baidu, kr36)、扩展源(jiqizhixin, segmentfault)或自定义(custom_123)",
    )
    limit: int = Field(default=20, ge=1, le=50, description="获取数量")


OFFICIAL_SOURCE_MAP = {
    "ithome": NewsSource.ITHOME,
    "baidu": NewsSource.BAIDU,
    "kr36": NewsSource.KR36,
    "sspai": NewsSource.SSPAI,
    "huxiu": NewsSource.HUXIU,
    "tmpost": NewsSource.TMPOST,
    "infoq": NewsSource.INFOQ,
    "juejin": NewsSource.JUEJIN,
    "zhihu_daily": NewsSource.ZHIHU_DAILY,
    "oschina": NewsSource.OSCHINA,
}


def serialize_news_item(item: NewsItem) -> dict:
    return {
        "id": item.id,
        "title": item.title,
        "summary": item.summary,
        "url": item.url,
        "source": item.source.value if hasattr(item.source, "value") else item.source,
        "source_name": item.source_name,
        "hot_score": item.hot_score,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


async def resolve_custom_source(db: AsyncSession, source: str) -> RssSourceModel:
    try:
        custom_id = int(source.replace("custom_", ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="无效的自定义源ID") from exc

    custom_result = await db.execute(select(RssSourceModel).where(RssSourceModel.id == custom_id))
    custom_source = custom_result.scalar_one_or_none()
    if not custom_source:
        raise HTTPException(status_code=404, detail="自定义源不存在")
    return custom_source


@router.get("/sources", response_model=dict)
async def get_news_sources(
    include_extended: bool = True,
    db: AsyncSession = Depends(get_db),
):
    """获取所有可用的新闻源列表（包括官方源和扩展源）。"""
    try:
        all_sources = news_fetcher_service.get_all_sources()

        sources_list = []
        for source_id, source_info in all_sources.items():
            if not include_extended and source_info.get("is_extended", False):
                continue
            sources_list.append(
                {
                    "value": source_id,
                    "name": source_info["name"],
                    "type": source_info.get("type", "rss"),
                    "category": source_info.get("category", "综合"),
                    "is_official": source_info.get("is_official", True),
                    "is_extended": source_info.get("is_extended", False),
                }
            )

        custom_sources = await news_fetcher_service.get_custom_sources_from_db()
        for custom in custom_sources:
            sources_list.append(
                {
                    "value": f"custom_{custom.id}",
                    "name": custom.name,
                    "type": "rss",
                    "category": custom.category or "自定义",
                    "is_official": False,
                    "is_custom": True,
                    "id": custom.id,
                }
            )

        return {
            "success": True,
            "count": len(sources_list),
            "sources": sources_list,
        }

    except Exception as e:
        logger.error(f"获取新闻源列表失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取新闻源列表失败: {str(e)}")


@router.get("/", response_model=List[dict] | dict)
async def get_news(
    limit: int = 20,
    source: Optional[str] = None,
    with_meta: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """获取新闻列表。

    非热点页主列表；热点 UI 应消费 GET /api/hotspots。
    """
    try:
        logger.info(f"获取新闻列表，数量限制: {limit}, 来源: {source or 'all'}")

        query = select(NewsItem)

        if source and source != "all":
            if source in OFFICIAL_SOURCE_MAP:
                query = query.where(NewsItem.source == OFFICIAL_SOURCE_MAP[source])
            elif source in news_fetcher_service.extended_sources:
                source_name = news_fetcher_service.extended_sources[source].get("name", source)
                query = query.where(
                    NewsItem.source == NewsSource.OTHER,
                    NewsItem.source_name == source_name,
                )
            elif source.startswith("custom_"):
                custom_source = await resolve_custom_source(db, source)
                query = query.where(
                    NewsItem.source == NewsSource.OTHER,
                    NewsItem.source_name == custom_source.name,
                )
            else:
                raise HTTPException(status_code=400, detail=f"未知的新闻源: {source}")

        query = query.order_by(NewsItem.hot_score.desc()).limit(limit)
        result = await db.execute(query)
        news_items = result.scalars().all()
        items = [serialize_news_item(item) for item in news_items]

        if with_meta:
            return {
                "items": items,
                "total": len(news_items),
                "limit": limit,
                "source": source or "all",
            }

        return items

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取新闻列表失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取新闻列表失败: {str(e)}")


@router.get("/hot", response_model=List[dict])
async def get_hot_news_compat(
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
):
    """兼容旧版接口：返回热点新闻列表。"""
    data = await get_news(limit=limit, with_meta=False, db=db)
    return data if isinstance(data, list) else data.get("items", [])


@router.post("/fetch", response_model=List[dict])
async def fetch_news_compat(
    request: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """兼容旧版接口：抓取指定源新闻并返回列表。"""
    await refresh_news(request=request, db=db)
    data = await get_news(limit=request.limit, source=request.source, with_meta=False, db=db)
    return data if isinstance(data, list) else data.get("items", [])


@router.post("/fetch/all", response_model=List[dict])
async def fetch_all_news_compat(
    limit_per_source: int = 20,
    db: AsyncSession = Depends(get_db),
):
    """兼容旧版接口：抓取全部源新闻并返回列表。"""
    await refresh_news(request=RefreshRequest(source="all", limit=limit_per_source), db=db)
    data = await get_news(limit=max(1, min(limit_per_source, 50)), source="all", with_meta=False, db=db)
    return data if isinstance(data, list) else data.get("items", [])


@router.get("/{news_id:int}", response_model=dict)
async def get_news_item(news_id: int, db: AsyncSession = Depends(get_db)):
    """获取单条新闻详情。"""
    result = await db.execute(select(NewsItem).where(NewsItem.id == news_id))
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="新闻不存在")
    return serialize_news_item(item)


@router.get("/hotspots", response_model=dict)
async def get_hotspots(
    limit: int = 20,
    include_extended: bool = True,
    db: AsyncSession = Depends(get_db),
):
    """DEPRECATED: 主列表请使用 GET /api/hotspots；本路由仅兼容保留。

    获取热点新闻列表（从所有源，包括官方源、扩展源和自定义源）。
    """
    try:
        logger.info(f"获取热点新闻，数量限制: {limit}, 包含扩展源: {include_extended}")

        try:
            if include_extended:
                fetched = news_fetcher_service.fetch_all_news_extended(limit_per_source=limit)
            else:
                fetched = news_fetcher_service.fetch_all_news(limit_per_source=limit)

            fetched_items = await fetched if asyncio.iscoroutine(fetched) else fetched
            if not isinstance(fetched_items, list):
                raise TypeError("unexpected fetched items type")
        except Exception:
            fallback = news_fetcher_service.fetch_news(source=NewsSource.ITHOME, limit=limit)
            fetched_items = await fallback if asyncio.iscoroutine(fallback) else (fallback or [])

        if fetched_items and not isinstance(fetched_items[0], NewsItem):
            news_responses = []
            for item in fetched_items[:limit]:
                source_val = item.source.value if hasattr(item.source, "value") else str(item.source)
                news_responses.append(
                    {
                        "id": getattr(item, "id", 0),
                        "title": getattr(item, "title", ""),
                        "summary": getattr(item, "summary", None),
                        "url": getattr(item, "url", ""),
                        "source": source_val,
                        "source_name": getattr(item, "source_name", source_val),
                        "hot_score": float(getattr(item, "hot_score", 0) or 0),
                        "published_at": getattr(item, "published_at", None),
                        "created_at": getattr(item, "created_at", datetime.now()),
                    }
                )

            return {
                "success": True,
                "count": len(news_responses),
                "news_items": news_responses,
            }

        news_items = []
        new_items = []
        for item in fetched_items:
            existing = await db.execute(select(NewsItem).where(NewsItem.url == item.url))
            existing_item = existing.scalar_one_or_none()

            if not existing_item:
                db.add(item)
                new_items.append(item)
            else:
                news_items.append(existing_item)

        if new_items:
            await db.commit()
            for item in new_items:
                await db.refresh(item)
            news_items.extend(new_items)

        news_items.sort(key=lambda x: x.hot_score or 0, reverse=True)
        news_items = news_items[:limit]

        news_responses = [
            NewsResponse(
                id=item.id,
                title=item.title,
                summary=item.summary,
                url=item.url,
                source=item.source.value,
                source_name=item.source_name,
                hot_score=item.hot_score,
                published_at=item.published_at,
                created_at=item.created_at,
            )
            for item in news_items
        ]

        return {
            "success": True,
            "count": len(news_responses),
            "news_items": news_responses,
        }

    except Exception as e:
        logger.error(f"获取热点新闻失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"获取热点新闻失败: {str(e)}")


@router.post("/refresh", response_model=dict)
async def refresh_news(
    request: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """刷新热点新闻（支持官方源、扩展源和自定义源）。"""
    try:
        logger.info(f"刷新热点新闻，源: {request.source}, 数量: {request.limit}")

        fetched_items = []

        if request.source in OFFICIAL_SOURCE_MAP:
            source = OFFICIAL_SOURCE_MAP[request.source]
            fetched_items = await news_fetcher_service.fetch_news(source=source, limit=request.limit)
        elif request.source in news_fetcher_service.extended_sources:
            fetched_items = await news_fetcher_service.fetch_from_extended_source(
                source_id=request.source,
                limit=request.limit,
            )
        elif request.source.startswith("custom_"):
            custom_source = await resolve_custom_source(db, request.source)
            fetched_items = await news_fetcher_service.fetch_from_custom_source(
                custom_source=custom_source,
                limit=request.limit,
            )
        elif request.source == "all":
            fetched_items = await news_fetcher_service.fetch_all_news_extended(limit_per_source=request.limit)
        else:
            raise HTTPException(status_code=400, detail=f"未知的新闻源: {request.source}")

        if not fetched_items:
            cache_count_result = await db.execute(select(func.count()).select_from(NewsItem))
            cache_count = cache_count_result.scalar() or 0

            return {
                "success": True,
                "message": "本次未抓取到新热点，已保留历史缓存数据",
                "count": 0,
                "source": request.source,
                "new_items": 0,
                "fallback": "cache",
                "cache_items": cache_count,
            }

        saved_items = []
        for item in fetched_items:
            existing = await db.execute(select(NewsItem).where(NewsItem.url == item.url))
            existing_item = existing.scalar_one_or_none()

            if not existing_item:
                db.add(item)
                await db.commit()
                await db.refresh(item)
                saved_items.append(item)
            else:
                saved_items.append(existing_item)

        return {
            "success": True,
            "message": f"成功获取 {len(saved_items)} 条新闻",
            "count": len(saved_items),
            "source": request.source,
            "new_items": len(
                [item for item in saved_items if item.created_at > (datetime.now() - timedelta(minutes=5))]
            ),
            "fallback": None,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"刷新热点新闻失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"刷新失败: {str(e)}")


from . import news_create as _news_create  # noqa: E402,F401
from . import news_analysis as _news_analysis  # noqa: E402,F401

router.include_router(_news_create.router)
router.include_router(_news_analysis.router)

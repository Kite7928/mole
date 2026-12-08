"""
热门话题API路由 - 增强版
支持趋势分析、热度历史、多维度筛选
"""

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, and_, or_
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime, timedelta
from types import SimpleNamespace
import json

from ..core.database import get_db
from ..core.logger import logger
from ..services.hotspot_service import hotspot_service, HotspotSource
from ..services.task_queue import task_queue
from ..models.hotspot import Hotspot, HotspotTrend
from ..schemas.hotspot_canonical import (
    from_hotspot_row,
    from_live_dict,
    serialize_canonical_list,
)
from .news_create import QuickCreateRequest, _create_article_core

router = APIRouter()


class HotspotResponse(BaseModel):
    """热门话题响应模型"""
    id: Optional[int]
    rank: int
    title: str
    url: Optional[str]
    source: str
    category: Optional[str]
    heat: int
    heat_trend: Optional[float]
    view_count: Optional[int]
    discuss_count: Optional[int]
    summary: Optional[str]
    keywords: Optional[List[str]]
    tags: Optional[List[str]]
    is_processed: Optional[bool]
    created_at: str

    model_config = ConfigDict(from_attributes=True)


class HotspotTrendResponse(BaseModel):
    """热点趋势响应"""
    source: str
    hour: str
    total_hotspots: int
    avg_heat: float
    max_heat: int
    category_distribution: Dict[str, int]


class HotspotFilterRequest(BaseModel):
    """热点筛选请求"""
    sources: Optional[List[str]] = None
    categories: Optional[List[str]] = None
    min_heat: Optional[int] = None
    max_heat: Optional[int] = None
    keyword: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    order_by: str = "heat"  # heat, created_at, rank
    order_desc: bool = True
    page: int = 1
    page_size: int = 20


@router.get("/", response_model=dict)
async def get_hotspots(
    limit: int = 20,
    source: Optional[str] = Query(
        default=None,
        description="热源 id，如 weibo/zhihu；all 或不传表示全部",
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    获取热门话题列表

    数据优先取自数据库(由 arq worker 定时抓取落库,毫秒级返回)。
    仅当库中尚无有效热点时(如首次部署、worker 未跑),才兜底实时抓取一次。

    Args:
        limit: 返回数量限制
        source: 可选热源 id（与 HotspotSource.value 对齐）
        db: 数据库会话

    Returns:
        热门话题列表（Canonical envelope）
    """
    try:
        source_filter = (source or "").strip().lower()
        if source_filter in {"", "all"}:
            source_filter = ""

        logger.info(f"获取热门话题，数量限制: {limit}, 来源: {source_filter or 'all'}")

        # 优先查库:仅取有效热点,按归一化分数降序(次级用原始热度打破并列)
        # heat_score 是跨源可比的 0-100 分数,直接用 heat 排序会因各源量纲不同而失真
        conditions = [Hotspot.is_active == True]  # noqa: E712
        if source_filter:
            conditions.append(Hotspot.source == source_filter)

        query = (
            select(Hotspot)
            .where(and_(*conditions))
            .order_by(desc(Hotspot.heat_score), desc(Hotspot.heat))
            .limit(limit)
        )
        result = await db.execute(query)
        rows = result.scalars().all()

        if rows:
            items = [from_hotspot_row(r) for r in rows]
            return serialize_canonical_list(items, limit=limit, source="db")

        # 兜底:库中无数据时回退到(缓存优先的)抓取。
        # 全源分支走缓存读路径:库空时优先返回 worker 近期写入的进程内快照,
        # 避免每个读请求都重复触发全源外网抓取(单次最长 45s);单源分支源少、
        # 抓取一次很快,保留实时抓取。
        logger.info("热点库为空，回退到实时抓取")
        live_sources = None
        if source_filter:
            try:
                live_sources = [HotspotSource(source_filter)]
            except ValueError:
                # 未知源：返回空列表而非抓全源再滤空
                return serialize_canonical_list([], limit=limit, source="live")
            hotspots = await hotspot_service.fetch_all_hotspots(live_sources, count=limit)
        else:
            hotspots = await hotspot_service.fetch_all_hotspots_cached(None, count=limit)

        all_hotspots = []
        for src, items in hotspots.items():
            if source_filter and str(src).lower() != source_filter:
                continue
            for item in items:
                live = dict(item) if isinstance(item, dict) else {}
                live.setdefault("source", src)
                all_hotspots.append(from_live_dict(live, source=str(src)))

        # 与查库分支保持一致:按跨源可比的 heat_score 排序,次级用原始热度
        all_hotspots.sort(
            key=lambda x: (x.heat_score, x.heat_raw or 0.0),
            reverse=True,
        )

        return serialize_canonical_list(
            all_hotspots[:limit],
            limit=limit,
            source="live",
        )

    except Exception as e:
        logger.error(f"获取热门话题失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取热门话题失败: {str(e)}")


@router.get("/all", response_model=dict)
async def get_all_hotspots(
    sources: Optional[str] = None,
    count: int = 20
):
    """
    获取所有来源的热门话题

    Args:
        sources: 来源列表（逗号分隔，如：weibo,zhihu）
        count: 每个来源获取数量

    Returns:
        按来源分类的话题列表
    """
    try:
        source_list = None
        if sources:
            source_list = [HotspotSource(s.strip()) for s in sources.split(",")]

        hotspots = await hotspot_service.fetch_all_hotspots(source_list, count)
        return hotspots

    except Exception as e:
        logger.error(f"获取热门话题失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取热门话题失败: {str(e)}")


@router.get("/merged", response_model=List[HotspotResponse])
async def get_merged_hotspots(
    sources: Optional[str] = None,
    count: int = 50
):
    """
    获取合并后的热门话题列表

    Args:
        sources: 来源列表（逗号分隔）
        count: 总数量

    Returns:
        合并后的话题列表
    """
    try:
        source_list = None
        if sources:
            source_list = [HotspotSource(s.strip()) for s in sources.split(",")]

        hotspots = await hotspot_service.get_merged_hotspots(source_list, count)
        return hotspots

    except Exception as e:
        logger.error(f"获取合并热门话题失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取合并热门话题失败: {str(e)}")


@router.post("/refresh", response_model=dict)
async def refresh_hotspots():
    """
    手动触发一次热点抓取并落库。

    抓取+落库是耗时操作(需并发请求多个外部源),因此改为异步入队:
    立即返回 job_id,由独立 arq worker 执行,前端可凭 job_id 查询状态。
    """
    try:
        job_id = await task_queue.enqueue("fetch_and_persist_hotspots")
        return {
            "success": True,
            "message": "热点刷新任务已入队",
            "job_id": job_id,
            "status": "queued",
        }
    except Exception as e:
        logger.error(f"触发热点刷新失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"触发热点刷新失败: {str(e)}")


@router.get("/sources", response_model=dict)
async def get_hotspot_sources():
    """获取支持的热源列表"""
    try:
        from ..services.hotspot_service import HotspotSource, HotspotCategory

        source_labels = {
            "weibo": "微博热搜",
            "zhihu": "知乎热榜",
            "bilibili": "B站热门",
            "douyin": "抖音热点",
            "toutiao": "今日头条",
            "kr36": "36氪",
            "sspai": "少数派",
            "reddit": "Reddit 真实讨论",
            "bluesky": "Bluesky 观点动态",
            "x_rss": "X 的 RSS/RSSHub 补充源",
        }
        sources = [
            {
                "value": source.value,
                # name 使用可读中文，供前端 platforms 直接消费
                "name": source_labels.get(source.value, source.value),
                "description": source_labels.get(source.value, source.value),
            }
            for source in HotspotSource
        ]

        categories = [
            {
                "value": category.value,
                "name": {
                    "tech": "科技",
                    "social": "社交",
                    "entertainment": "娱乐",
                    "knowledge": "知识",
                    "news": "新闻",
                    "business": "商业",
                    "life": "生活",
                    "education": "教育",
                    "finance": "财经",
                    "general": "综合"
                }.get(category.value, category.value)
            }
            for category in HotspotCategory
        ]

        return {
            "sources": sources,
            "categories": categories
        }
    except Exception as e:
        logger.error(f"获取热源列表失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取热源列表失败: {str(e)}")


@router.post("/topic-suggestions", response_model=dict)
async def get_topic_suggestions(
    sources: Optional[str] = None,
    count: int = 10,
    suggestion_count: int = 5
):
    """
    基于热点生成 AI 选题建议

    Args:
        sources: 热点来源列表（逗号分隔）
        count: 每个来源获取的热点数量
        suggestion_count: 生成的选题建议数量

    Returns:
        选题建议列表
    """
    try:
        from ..services.hotspot_service import HotspotSource

        source_list = None
        if sources:
            source_list = [HotspotSource(s.strip()) for s in sources.split(",")]

        result = await hotspot_service.generate_topic_suggestions(
            sources=source_list,
            count=count,
            suggestion_count=suggestion_count
        )

        return result
    except Exception as e:
        logger.error(f"生成选题建议失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"生成选题建议失败: {str(e)}")


@router.post("/filter", response_model=dict)
async def filter_hotspots(
    request: HotspotFilterRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    多维度筛选热点话题
    
    Args:
        request: 筛选条件
        db: 数据库会话
        
    Returns:
        筛选后的热点列表
    """
    try:
        query = select(Hotspot).where(Hotspot.is_active == True)
        
        # 来源筛选
        if request.sources:
            query = query.where(Hotspot.source.in_(request.sources))
        
        # 分类筛选
        if request.categories:
            query = query.where(Hotspot.category.in_(request.categories))
        
        # 热度范围筛选
        if request.min_heat is not None:
            query = query.where(Hotspot.heat >= request.min_heat)
        if request.max_heat is not None:
            query = query.where(Hotspot.heat <= request.max_heat)
        
        # 关键词搜索
        if request.keyword:
            keyword_filter = f"%{request.keyword}%"
            query = query.where(
                or_(
                    Hotspot.title.ilike(keyword_filter),
                    Hotspot.keywords.ilike(keyword_filter),
                    Hotspot.summary.ilike(keyword_filter)
                )
            )
        
        # 时间范围筛选
        if request.date_from:
            try:
                date_from = datetime.fromisoformat(request.date_from)
                query = query.where(Hotspot.created_at >= date_from)
            except:
                pass
        
        if request.date_to:
            try:
                date_to = datetime.fromisoformat(request.date_to)
                query = query.where(Hotspot.created_at <= date_to)
            except:
                pass
        
        # 排序
        order_column = getattr(Hotspot, request.order_by, Hotspot.heat)
        if request.order_desc:
            query = query.order_by(desc(order_column))
        else:
            query = query.order_by(order_column)
        
        # 分页
        total_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(total_query)
        total = total_result.scalar()
        
        query = query.offset((request.page - 1) * request.page_size).limit(request.page_size)
        
        result = await db.execute(query)
        hotspots = result.scalars().all()
        
        return {
            "success": True,
            "total": total,
            "page": request.page,
            "page_size": request.page_size,
            "total_pages": (total + request.page_size - 1) // request.page_size,
            "items": [h.to_dict(include_history=False) for h in hotspots]
        }
        
    except Exception as e:
        logger.error(f"筛选热点失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"筛选热点失败: {str(e)}")


@router.get("/trends", response_model=dict)
async def get_hotspot_trends(
    source: str = Query(..., description="数据来源"),
    hours: int = Query(24, ge=1, le=168, description="查询小时数"),
    db: AsyncSession = Depends(get_db)
):
    """
    获取热点趋势统计
    
    Args:
        source: 数据来源
        hours: 查询最近多少小时
        db: 数据库会话
        
    Returns:
        趋势统计数据
    """
    try:
        # 计算时间范围
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(hours=hours)
        
        # 查询趋势数据
        query = select(HotspotTrend).where(
            and_(
                HotspotTrend.source == source,
                HotspotTrend.hour >= start_time,
                HotspotTrend.hour <= end_time
            )
        ).order_by(HotspotTrend.hour)
        
        result = await db.execute(query)
        trends = result.scalars().all()
        
        # 如果没有趋势数据，从热点数据中实时计算
        if not trends:
            # 获取时间范围内的热点
            hotspots_query = select(Hotspot).where(
                and_(
                    Hotspot.source == source,
                    Hotspot.created_at >= start_time,
                    Hotspot.created_at <= end_time
                )
            )
            
            hotspots_result = await db.execute(hotspots_query)
            hotspots = hotspots_result.scalars().all()
            
            # 按小时聚合
            hourly_data = {}
            for h in hotspots:
                hour_key = h.created_at.replace(minute=0, second=0, microsecond=0)
                if hour_key not in hourly_data:
                    hourly_data[hour_key] = []
                hourly_data[hour_key].append(h)
            
            # 构建趋势数据
            trends = []
            for hour, hour_hotspots in sorted(hourly_data.items()):
                heats = [h.heat for h in hour_hotspots]
                trends.append({
                    "hour": hour.isoformat(),
                    "total_hotspots": len(hour_hotspots),
                    "avg_heat": sum(heats) / len(heats) if heats else 0,
                    "max_heat": max(heats) if heats else 0,
                    "min_heat": min(heats) if heats else 0
                })
        else:
            trends = [{
                "hour": t.hour.isoformat(),
                "total_hotspots": t.total_hotspots,
                "avg_heat": t.avg_heat,
                "max_heat": t.max_heat,
                "min_heat": t.min_heat,
                "category_distribution": json.loads(t.category_distribution) if t.category_distribution else {}
            } for t in trends]
        
        return {
            "success": True,
            "source": source,
            "hours": hours,
            "trends": trends
        }
        
    except Exception as e:
        logger.error(f"获取热点趋势失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取热点趋势失败: {str(e)}")


@router.get("/{hotspot_id}/history", response_model=dict)
async def get_hotspot_history(
    hotspot_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    获取单个热点的热度历史
    
    Args:
        hotspot_id: 热点ID
        db: 数据库会话
        
    Returns:
        热度历史数据
    """
    try:
        query = select(Hotspot).where(Hotspot.id == hotspot_id)
        result = await db.execute(query)
        hotspot = result.scalar_one_or_none()
        
        if not hotspot:
            raise HTTPException(status_code=404, detail="热点不存在")
        
        history = []
        if hotspot.heat_history:
            try:
                history = json.loads(hotspot.heat_history)
            except:
                history = []
        
        return {
            "success": True,
            "hotspot": hotspot.to_dict(include_history=False),
            "history": history
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取热点历史失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取热点历史失败: {str(e)}")


@router.get("/stats/overview", response_model=dict)
async def get_hotspot_stats(
    db: AsyncSession = Depends(get_db)
):
    """
    获取热点统计概览
    
    Args:
        db: 数据库会话
        
    Returns:
        统计数据
    """
    try:
        # 总热点数
        total_query = select(func.count()).select_from(Hotspot)
        total_result = await db.execute(total_query)
        total = total_result.scalar()
        
        # 今日新增
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_query = select(func.count()).where(Hotspot.created_at >= today_start)
        today_result = await db.execute(today_query)
        today_count = today_result.scalar()
        
        # 来源分布
        source_query = select(
            Hotspot.source,
            func.count().label("count")
        ).group_by(Hotspot.source)
        source_result = await db.execute(source_query)
        source_distribution = {row[0]: row[1] for row in source_result.all()}
        
        # 分类分布
        category_query = select(
            Hotspot.category,
            func.count().label("count")
        ).where(Hotspot.category.isnot(None)).group_by(Hotspot.category)
        category_result = await db.execute(category_query)
        category_distribution = {row[0]: row[1] for row in category_result.all()}
        
        # 热度范围分布:改用 SQL 条件聚合一次算清,避免把全表 heat 拉进内存做 O(n) 遍历。
        # 原先 `select(Hotspot.heat)` 全量加载后逐条 if-elif 归桶(内存 O(n)),
        # 现用 CASE 桶计数下推到数据库,内存 O(1) 固定五桶,网络只回 5 行。
        heat_ranges = {
            "<10万": 0,
            "10-50万": 0,
            "50-100万": 0,
            "100-500万": 0,
            ">500万": 0
        }

        from sqlalchemy import case
        bucketed = (
            select(
                case(
                    (Hotspot.heat < 100000, "<10万"),
                    (Hotspot.heat < 500000, "10-50万"),
                    (Hotspot.heat < 1000000, "50-100万"),
                    (Hotspot.heat < 5000000, "100-500万"),
                    else_=">500万",
                ).label("bucket"),
                func.count().label("cnt"),
            )
            .group_by("bucket")
        )
        bucket_result = await db.execute(bucketed)
        for label, cnt in bucket_result.all():
            heat_ranges[label] = cnt
        
        return {
            "success": True,
            "stats": {
                "total_hotspots": total,
                "today_new": today_count,
                "source_distribution": source_distribution,
                "category_distribution": category_distribution,
                "heat_distribution": heat_ranges
            }
        }
        
    except Exception as e:
        logger.error(f"获取热点统计失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取热点统计失败: {str(e)}")


@router.post("/{hotspot_id}/create-article", response_model=dict)
async def create_article_from_hotspot(
    hotspot_id: int,
    request: Optional[QuickCreateRequest] = None,
    db: AsyncSession = Depends(get_db),
):
    """从 Hotspot 表记录一键成稿，复用 news_create 核心逻辑。"""
    try:
        result = await db.execute(select(Hotspot).where(Hotspot.id == hotspot_id))
        hotspot = result.scalar_one_or_none()
        if not hotspot:
            raise HTTPException(status_code=404, detail="热点不存在")

        news_like = SimpleNamespace(
            title=hotspot.title,
            url=hotspot.url or f"https://local.hotspot/{hotspot.id}",
            summary=hotspot.summary or hotspot.title,
            source_name=hotspot.source,
            source=hotspot.source,
        )

        return await _create_article_core(
            db,
            news_like,
            request,
            redirect_from=f"&from_hotspot={hotspot_id}",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"从热点创建文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"创建文章失败: {str(e)}")
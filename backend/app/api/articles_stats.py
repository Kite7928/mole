"""
文章统计API路由
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..models.article import Article, ArticleStatus
from ..models.config import AppConfig
from ..services.providers import AIProvider
from ..services.unified_ai_service import (
    NoAvailableProviderError,
    unified_ai_service,
)

router = APIRouter()


class GenerateOutlinesRequest(BaseModel):
    """生成大纲请求"""

    topic: str = Field(..., min_length=1, description="热点主题")
    source_url: Optional[str] = Field(default=None, description="来源链接")


def _extract_outlines(raw: str) -> List[Dict[str, Any]]:
    """从模型输出中提取 outlines 数组，容忍 markdown 代码块与前后缀。"""
    text = (raw or "").strip()
    if not text:
        return []

    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()

    candidates = [text]
    obj_match = re.search(r"\{[\s\S]*\}", text)
    if obj_match:
        candidates.append(obj_match.group(0))
    arr_match = re.search(r"\[[\s\S]*\]", text)
    if arr_match:
        candidates.append(arr_match.group(0))

    payload: Any = None
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
            break
        except json.JSONDecodeError:
            continue
    if payload is None:
        return []

    if isinstance(payload, dict):
        items = payload.get("outlines", [])
    elif isinstance(payload, list):
        items = payload
    else:
        items = []

    outlines: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        angle = str(item.get("angle") or "").strip()
        title = str(item.get("title") or "").strip()
        points_raw = item.get("points")
        points = (
            [str(p).strip() for p in points_raw if str(p).strip()]
            if isinstance(points_raw, list)
            else []
        )
        if angle and title and points:
            outlines.append({"angle": angle, "title": title, "points": points})
    return outlines


@router.post("/generate-outlines", response_model=Dict[str, Any])
async def generate_article_outlines(
    request: GenerateOutlinesRequest,
    db: AsyncSession = Depends(get_db),
):
    """AI 生成 3 种差异化文章大纲（走统一 AI 服务，与热点成稿一致）。"""
    topic = request.topic.strip()
    try:
        logger.info("生成文章大纲，主题: %s", topic)

        await unified_ai_service.initialize()
        available = [
            item
            for item in unified_ai_service.get_available_providers()
            if isinstance(item, dict) and item.get("available")
        ]
        if not available:
            return {
                "success": False,
                "topic": topic,
                "outlines": [],
                "error": "没有可用的 AI 提供商，请先在设置中配置并启用 API Key",
            }

        app_config_result = await db.execute(select(AppConfig).order_by(AppConfig.id.desc()))
        app_config = app_config_result.scalar_one_or_none()

        selected_provider: AIProvider | None = None
        selected_model: str | None = None
        if app_config:
            selected_model = (app_config.model or "").strip() or None
            provider_name = (app_config.ai_provider or "").strip()
            if provider_name:
                try:
                    selected_provider = AIProvider(provider_name)
                except ValueError:
                    logger.warning("忽略未知 AI 提供商: %s", provider_name)

        source_line = f"\n来源链接：{request.source_url}" if request.source_url else ""
        prompt = f"""请为主题「{topic}」生成 3 种差异化的公众号文章大纲。{source_line}

要求：
1. 三种大纲必须角度明显不同（例如：技术解读、行业影响、实用行动）
2. 每种大纲包含 angle（角度名）、title（建议标题）、points（3-4 个章节要点）
3. 只输出 JSON，不要 markdown，不要解释

返回格式：
{{
  "outlines": [
    {{
      "angle": "角度名称",
      "title": "建议标题",
      "points": ["要点1", "要点2", "要点3"]
    }}
  ]
}}"""

        ai_response = await unified_ai_service.generate(
            messages=[
                {
                    "role": "system",
                    "content": "你是资深科技自媒体主编。只输出合法 JSON，不要附加说明。",
                },
                {"role": "user", "content": prompt},
            ],
            provider=selected_provider,
            model=selected_model,
            temperature=0.7,
            max_tokens=2000,
            use_cache=False,
        )

        outlines = _extract_outlines(ai_response.content)
        if not outlines:
            logger.error(
                "大纲 JSON 解析失败，provider=%s model=%s raw=%r",
                ai_response.provider.value,
                ai_response.model,
                (ai_response.content or "")[:500],
            )
            return {
                "success": False,
                "topic": topic,
                "outlines": [],
                "error": "AI 返回内容无法解析为大纲，请更换模型后重试",
                "ai_provider": ai_response.provider.value,
                "model": ai_response.model,
            }

        return {
            "success": True,
            "topic": topic,
            "outlines": outlines,
            "ai_provider": ai_response.provider.value,
            "model": ai_response.model,
        }

    except NoAvailableProviderError as exc:
        logger.error("生成大纲失败：无可用提供商: %s", exc)
        return {
            "success": False,
            "topic": topic,
            "outlines": [],
            "error": "没有可用的 AI 提供商，请先在设置中配置并启用 API Key",
        }
    except Exception as exc:  # noqa: BLE001
        logger.error("生成大纲失败: %s", exc)
        return {
            "success": False,
            "topic": topic,
            "outlines": [],
            "error": f"大纲生成失败: {exc}",
        }


# ========== 统计概览端点 ==========

@router.get("/stats/overview", response_model=Dict[str, Any])
async def get_article_stats(db: AsyncSession = Depends(get_db)):
    """
    获取文章统计概览
    
    Returns:
        统计数据
    """
    try:
        # 总文章数
        total_query = select(func.count(Article.id))
        total_result = await db.execute(total_query)
        total = total_result.scalar()
        
        # 各状态统计
        status_counts = {}
        for status in ArticleStatus:
            count_query = select(func.count(Article.id)).where(Article.status == status)
            count_result = await db.execute(count_query)
            status_counts[status.value] = count_result.scalar()
        
        # 最近7天创建的文章数
        from datetime import datetime, timedelta
        week_ago = datetime.now() - timedelta(days=7)
        recent_query = select(func.count(Article.id)).where(Article.created_at >= week_ago)
        recent_result = await db.execute(recent_query)
        recent = recent_result.scalar()
        
        return {
            "success": True,
            "total": total,
            "status_counts": status_counts,
            "recent_7days": recent,
            "published": status_counts.get("published", 0),
            "draft": status_counts.get("draft", 0),
            "ready": status_counts.get("ready", 0)
        }
    except Exception as e:
        logger.error(f"获取统计失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取统计失败: {str(e)}")


# ========== 趋势统计端点 ==========

@router.get("/stats/trend-summary")
async def get_article_trend(
    days: int = 7,
    db: AsyncSession = Depends(get_db)
):
    """
    获取文章创建趋势统计

    Args:
        days: 统计天数（默认7天）
        db: 数据库会话

    Returns:
        趋势数据列表
    """
    try:
        from datetime import timedelta, datetime as dt

        # 计算开始日期
        end_date = dt.utcnow()
        start_date = end_date - timedelta(days - 1)

        # 按日期分组统计
        query = select(
            func.date(Article.created_at).label('date'),
            func.count(Article.id).label('count')
        ).where(
            func.date(Article.created_at) >= start_date.date()
        ).group_by(
            func.date(Article.created_at)
        ).order_by(
            func.date(Article.created_at)
        )

        result = await db.execute(query)
        trend_data = result.all()

        # 构建完整的日期序列（填充缺失的日期）
        trend_dict = {str(date): count for date, count in trend_data}
        full_trend = []

        for i in range(days):
            current_date = start_date + timedelta(days=i)
            date_str = current_date.strftime('%Y-%m-%d')
            full_trend.append({
                "date": date_str,
                "count": trend_dict.get(date_str, 0)
            })

        return {
            "success": True,
            "days": days,
            "trend": full_trend,
            "total": sum(item["count"] for item in full_trend)
        }
    except Exception as e:
        logger.error(f"获取文章趋势失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取趋势数据失败: {str(e)}")


@router.get("/stats/trend")
@router.get("/stats/trend-chart")
async def get_article_trend_chart(days: int = 7, db: AsyncSession = Depends(get_db)):
    """
    获取文章发布趋势图表数据
    
    Args:
        days: 统计天数（默认7天）
        db: 数据库会话
    
    Returns:
        图表数据
    """
    try:
        from datetime import timedelta, datetime as dt

        # 计算开始日期
        end_date = dt.utcnow()
        start_date = end_date - timedelta(days - 1)

        # 获取已发布文章趋势
        published_query = select(
            func.date(Article.created_at).label('date'),
            func.count(Article.id).label('count')
        ).where(
            Article.status == ArticleStatus.PUBLISHED,
            func.date(Article.created_at) >= start_date.date()
        ).group_by(
            func.date(Article.created_at)
        ).order_by(
            func.date(Article.created_at)
        )

        # 获取草稿文章趋势
        draft_query = select(
            func.date(Article.created_at).label('date'),
            func.count(Article.id).label('count')
        ).where(
            Article.status == ArticleStatus.DRAFT,
            func.date(Article.created_at) >= start_date.date()
        ).group_by(
            func.date(Article.created_at)
        ).order_by(
            func.date(Article.created_at)
        )

        published_result = await db.execute(published_query)
        published_data = {str(date): count for date, count in published_result.all()}

        draft_result = await db.execute(draft_query)
        draft_data = {str(date): count for date, count in draft_result.all()}

        # 构建图表数据
        labels = []
        published_values = []
        draft_values = []

        for i in range(days):
            current_date = start_date + timedelta(days=i)
            date_str = current_date.strftime('%m/%d')
            labels.append(date_str)
            published_values.append(published_data.get(str(current_date.date()), 0))
            draft_values.append(draft_data.get(str(current_date.date()), 0))

        return {
            "type": "line",
            "title": "最近7天发布趋势",
            "labels": labels,
            "datasets": [
                {
                    "label": "已发布",
                    "data": published_values,
                    "borderColor": "#3b82f6",
                    "backgroundColor": "#3b82f6",
                    "borderWidth": 2,
                    "fill": False
                },
                {
                    "label": "草稿",
                    "data": draft_values,
                    "borderColor": "#6b7280",
                    "backgroundColor": "#6b7280",
                    "borderWidth": 2,
                    "fill": False
                }
            ]
        }
    except Exception as e:
        logger.error(f"获取趋势图表数据失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取趋势图表数据失败: {str(e)}")


# ========== 平台统计端点 ==========

@router.get("/stats/platform")
async def get_platform_stats(db: AsyncSession = Depends(get_db)):
    """范围内仅微信草稿，不做跨平台阅读统计（规格范围外）。"""
    try:
        wechat_count = (
            await db.execute(
                select(func.count()).select_from(Article).where(
                    Article.wechat_draft_id.isnot(None)
                )
            )
        ).scalar() or 0
        return {
            "type": "bar",
            "title": "微信草稿数量",
            "labels": ["微信公众号草稿"],
            "datasets": [
                {
                    "label": "已推草稿",
                    "data": [wechat_count],
                    "backgroundColor": "#6366f1",
                    "borderColor": "#6366f1",
                    "borderWidth": 0,
                }
            ],
            "summary": {
                "total_articles": wechat_count,
                "total_views": 0,
                "total_likes": 0,
                "platforms_with_articles": 1 if wechat_count else 0,
            },
        }

    except Exception as e:
        logger.error(f"获取平台统计数据失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取平台统计数据失败: {str(e)}")


# ========== 分类统计端点 ==========

@router.get("/stats/category")
async def get_category_stats(db: AsyncSession = Depends(get_db)):
    """
    获取文章分类统计（基于标签）
    
    Returns:
        分类统计数据
    """
    try:
        # 获取所有文章的标签
        query = select(Article.tags).where(
            Article.tags.isnot(None),
            Article.tags != ''
        )
        result = await db.execute(query)
        all_tags_records = result.scalars().all()

        # 统计标签使用次数
        tag_counts = {}
        for tags_str in all_tags_records:
            if tags_str:
                for tag in tags_str.split(','):
                    tag = tag.strip()
                    if tag:
                        tag_counts[tag] = tag_counts.get(tag, 0) + 1

        # 按使用次数排序，取前8个
        sorted_tags = sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)[:8]

        # 构建图表数据
        labels = []
        values = []
        colors = ["#6366f1", "#8b5cf6", "#ec4899", "#22c55e", "#3b82f6", "#f59e0b", "#ef4444", "#14b8a6"]

        for tag, count in sorted_tags:
            labels.append(tag)
            values.append(count)

        return {
            "type": "pie",
            "title": "文章标签分布",
            "labels": labels,
            "datasets": [
                {
                    "label": "数量",
                    "data": values,
                    "backgroundColor": colors[:len(labels)],
                    "borderColor": colors[:len(labels)],
                    "borderWidth": 0
                }
            ],
            "summary": {
                "total_categories": len(labels),
                "total_articles": sum(values)
            }
        }

    except Exception as e:
        logger.error(f"获取分类统计数据失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取分类统计数据失败: {str(e)}")

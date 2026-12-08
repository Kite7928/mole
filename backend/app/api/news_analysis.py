"""
热点新闻分析相关路由。
从 news.py 拆分而来，保持现有接口行为不变。
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..models.news import NewsItem

router = APIRouter()


@router.get("/{news_id}/analysis", response_model=dict)
async def analyze_news(
    news_id: int,
    db: AsyncSession = Depends(get_db),
):
    """分析热点新闻，提供创作建议。"""
    try:
        logger.info(f"分析新闻，新闻ID: {news_id}")

        result = await db.execute(select(NewsItem).where(NewsItem.id == news_id))
        news_item = result.scalar_one_or_none()

        if not news_item:
            raise HTTPException(status_code=404, detail="新闻不存在")

        title = news_item.title

        stop_words = {
            "的", "了", "和", "是", "在", "有", "与", "及", "或", "被", "将", "一", "一个", "中", "为", "对", "等", "把", "着", "没有",
            "但", "自己", "并", "很", "也", "都", "往", "让", "给", "关于", "对于", "由于", "根据", "按照", "通过", "随着", "作为", "为了",
            "为着", "除了", "除开", "除去", "有关", "相关", "涉及", "至于", "就是", "如果", "即使", "即便", "哪里", "尽管", "不管", "无论",
            "不要", "不能", "不会", "不可", "不得", "不必", "不用", "应该", "应当", "可以", "可能", "必须", "必要", "需要", "须", "须得",
            "已经", "还是", "不是", "也许", "或许", "大概", "大约", "比较", "差不多", "几乎", "简直", "根本", "绝对", "完全", "全部", "统统",
            "通共", "通常", "一般", "似的", "是的",
        }

        words = []
        for i in range(len(title)):
            for j in range(i + 2, min(i + 5, len(title) + 1)):
                word = title[i:j]
                if word not in stop_words and len(word) >= 2:
                    words.append(word)

        word_freq = {}
        for word in words:
            word_freq[word] = word_freq.get(word, 0) + 1

        keywords = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:5]
        keywords = [k[0] for k in keywords]

        angles = [
            {
                "type": "深度分析",
                "title": f"{news_item.title}：背后的深层逻辑",
                "description": "从技术/商业/社会角度深入剖析事件本质",
                "suitable_for": ["知乎", "公众号"],
            },
            {
                "type": "快讯解读",
                "title": f"刚刚！{news_item.title}",
                "description": "快速梳理事件要点，提供即时信息",
                "suitable_for": ["微博", "今日头条"],
            },
            {
                "type": "观点评论",
                "title": f"关于{news_item.title}，我的看法是...",
                "description": "结合个人经验或专业知识发表独到见解",
                "suitable_for": ["公众号", "知乎"],
            },
        ]

        source_tips = {
            "ithome": "适合技术解读或产品分析",
            "kr36": "适合商业分析或创业视角",
            "sspai": "适合效率工具或数字生活",
            "huxiu": "适合商业观察或行业分析",
            "infoq": "适合技术架构或开发实践",
            "oschina": "适合开源技术或开发工具",
        }

        source_value = news_item.source.value if hasattr(news_item.source, "value") else str(news_item.source)

        return {
            "success": True,
            "news": {
                "id": news_item.id,
                "title": news_item.title,
                "source": source_value,
                "hot_score": news_item.hot_score,
            },
            "analysis": {
                "keywords": keywords,
                "suggested_angles": angles,
                "source_tip": source_tips.get(source_value, "适合综合解读"),
                "estimated_reading_time": max(3, len(news_item.title) // 10),
                "suggested_tags": [source_value, "热点", "原创"],
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"分析新闻失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"分析失败: {str(e)}")

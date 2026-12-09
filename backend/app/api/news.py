"""
热点新闻 API 路由聚合模块（遗留只读）。

产品主路径已收敛到 /api/hotspots。本模块保留供旧客户端与测试调用；
一键成稿实现在 news_create，hotspots 路由会复用 _create_article_core。
新功能不要往这里加。
"""

from .news_base import router
from .news_create import QuickCreateRequest, create_article_from_news, generate_smart_template
from .news_analysis import analyze_news

__all__ = [
    "router",
    "QuickCreateRequest",
    "create_article_from_news",
    "generate_smart_template",
    "analyze_news",
]

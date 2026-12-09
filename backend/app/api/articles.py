"""
文章管理API路由 - 聚合入口

本文件作为聚合入口，将不同职责拆分到以下子模块：
- articles_schemas.py: 响应模型与请求模型定义
- articles_crud.py: 文章基础 CRUD
- articles_images.py: 封面图生成、批量封面图生成
- articles_batch.py: 批量删除、批量状态更新、批量发布
- articles_tags.py: 标签查询、更新、增删、按标签搜索
- articles_stats.py: 统计概览、趋势、平台、分类统计
"""

from fastapi import APIRouter
from .articles_batch import router as batch_router
from .articles_crud import router as crud_router
from .articles_images import router as images_router
from .articles_quality import router as quality_router
from .articles_tags import router as tags_router
from .articles_stats import router as stats_router

router = APIRouter()

# 注册所有子路由
router.include_router(crud_router, tags=["articles"])
router.include_router(images_router, tags=["articles"])
router.include_router(quality_router, tags=["articles"])
router.include_router(batch_router, tags=["articles"])
router.include_router(tags_router, tags=["articles"])
router.include_router(stats_router, tags=["articles"])

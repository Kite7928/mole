"""
文章标签管理API路由
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..models.article import Article

router = APIRouter()


# ========== 请求模型 ==========

class UpdateTagsRequest(BaseModel):
    """更新标签请求"""
    tags: List[str] = Field(..., description="标签列表")


class AddTagRequest(BaseModel):
    """添加标签请求"""
    tag: str = Field(..., description="标签名称", min_length=1, max_length=50)


class RemoveTagRequest(BaseModel):
    """移除标签请求"""
    tag: str = Field(..., description="要移除的标签")


# ========== 标签操作端点 ==========

@router.get("/{article_id}/tags")
async def get_article_tags(article_id: int, db: AsyncSession = Depends(get_db)):
    """
    获取文章标签
    
    Args:
        article_id: 文章ID
        db: 数据库会话
    
    Returns:
        标签列表
    """
    try:
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()
        
        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")
        
        return {
            "success": True,
            "article_id": article_id,
            "tags": article.get_tags_list()
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取标签失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取标签失败: {str(e)}")


@router.put("/{article_id}/tags")
async def update_article_tags(
    article_id: int,
    request: UpdateTagsRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    更新文章标签（覆盖原有标签）
    
    Args:
        article_id: 文章ID
        request: 标签更新请求
        db: 数据库会话
    
    Returns:
        更新结果
    """
    try:
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()
        
        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")
        
        # 清理标签（去除空白，限制长度）
        cleaned_tags = [tag.strip()[:50] for tag in request.tags if tag.strip()]
        # 去重并保持顺序
        cleaned_tags = list(dict.fromkeys(cleaned_tags))[:10]  # 最多10个标签
        
        article.set_tags_list(cleaned_tags)
        await db.commit()
        
        return {
            "success": True,
            "article_id": article_id,
            "tags": cleaned_tags,
            "message": "标签更新成功"
        }
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"更新标签失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"更新标签失败: {str(e)}")


@router.post("/{article_id}/tags/add")
async def add_article_tag(
    article_id: int,
    request: AddTagRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    添加单个标签到文章
    
    Args:
        article_id: 文章ID
        request: 添加标签请求
        db: 数据库会话
    
    Returns:
        更新结果
    """
    try:
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()
        
        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")
        
        current_tags = article.get_tags_list()
        new_tag = request.tag.strip()[:50]
        
        if new_tag not in current_tags:
            current_tags.append(new_tag)
            article.set_tags_list(current_tags)
            await db.commit()
        
        return {
            "success": True,
            "article_id": article_id,
            "tags": article.get_tags_list(),
            "message": f"标签 '{new_tag}' 添加成功"
        }
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"添加标签失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"添加标签失败: {str(e)}")


@router.post("/{article_id}/tags/remove")
async def remove_article_tag(
    article_id: int,
    request: RemoveTagRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    从文章移除单个标签
    
    Args:
        article_id: 文章ID
        request: 移除标签请求
        db: 数据库会话
    
    Returns:
        更新结果
    """
    try:
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()
        
        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")
        
        current_tags = article.get_tags_list()
        tag_to_remove = request.tag.strip()
        
        if tag_to_remove in current_tags:
            current_tags.remove(tag_to_remove)
            article.set_tags_list(current_tags)
            await db.commit()
        
        return {
            "success": True,
            "article_id": article_id,
            "tags": article.get_tags_list(),
            "message": f"标签 '{tag_to_remove}' 移除成功"
        }
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"移除标签失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"移除标签失败: {str(e)}")


@router.get("/tags/all")
async def get_all_tags(db: AsyncSession = Depends(get_db)):
    """
    获取所有文章标签统计
    
    Returns:
        标签列表及使用次数
    """
    try:
        from sqlalchemy import func
        
        # 获取所有文章的标签
        query = select(Article.tags).where(Article.tags.isnot(None))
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
        
        # 按使用次数排序
        sorted_tags = sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)
        
        return {
            "success": True,
            "tags": [
                {"name": tag, "count": count}
                for tag, count in sorted_tags
            ],
            "total_unique": len(sorted_tags)
        }
    except Exception as e:
        logger.error(f"获取标签统计失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取标签统计失败: {str(e)}")


@router.get("/tags/search")
async def search_articles_by_tag(
    tag: str,
    skip: int = 0,
    limit: int = 20,
    db: AsyncSession = Depends(get_db)
):
    """
    根据标签搜索文章
    
    Args:
        tag: 标签名称
        skip: 跳过数量
        limit: 返回数量
        db: 数据库会话
    
    Returns:
        匹配的文章列表
    """
    try:
        # 使用LIKE进行模糊匹配
        search_pattern = f"%{tag}%"
        query = select(Article).where(
            Article.tags.like(search_pattern)
        ).order_by(Article.created_at.desc()).offset(skip).limit(limit)
        
        result = await db.execute(query)
        articles = result.scalars().all()
        
        return {
            "success": True,
            "tag": tag,
            "articles": articles,
            "total": len(articles)
        }
    except Exception as e:
        logger.error(f"搜索标签失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"搜索标签失败: {str(e)}")

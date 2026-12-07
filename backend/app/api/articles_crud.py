from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from ..core.database import get_db
from ..core.logger import logger
from ..models.article import Article, ArticleStatus
from ..services.content_quality_service import content_quality_service
from ..services.image_generation_service import image_generation_service
from .articles_schemas import (
    ArticleListItem,
    ArticleResponse,
    CreateArticleRequest,
    UpdateArticleRequest,
)

router = APIRouter()


def _refresh_article_quality(article: Article) -> None:
    report = content_quality_service.evaluate(
        title=article.title or "",
        summary=article.summary or "",
        content=article.content or "",
        source_url=article.source_url,
    )
    article.quality_score = report["score"]
    article.quality_check_status = report["status"]
    article.set_quality_check_data(report)
    article.quality_checked_at = datetime.utcnow()


@router.get("/", response_model=List[ArticleListItem])
async def get_articles(
    response: Response,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    search: Optional[str] = None,
    quality_check_status: Optional[str] = None,
    sort_field: str = "created_at",
    sort_order: str = "desc",
    db: AsyncSession = Depends(get_db),
):
    """获取文章列表；不返回正文，分页总数放在 X-Total-Count。"""
    try:
        valid_sort_fields = {"created_at", "updated_at", "like_count"}
        if sort_field not in valid_sort_fields:
            sort_field = "created_at"

        if sort_order not in {"asc", "desc"}:
            sort_order = "desc"

        filters = []
        if status:
            filters.append(Article.status == status)

        if search:
            keyword = search.strip()[:100]
            if keyword:
                pattern = f"%{keyword}%"
                filters.append(
                    or_(
                        Article.title.ilike(pattern),
                        Article.summary.ilike(pattern),
                        Article.source_topic.ilike(pattern),
                    )
                )

        if quality_check_status:
            valid_quality_status = {"unchecked", "pass", "warning", "blocked"}
            if quality_check_status in valid_quality_status:
                filters.append(Article.quality_check_status == quality_check_status)

        base_query = select(Article).where(*filters)
        total = (
            await db.execute(
                select(func.count()).select_from(
                    select(Article.id).where(*filters).subquery()
                )
            )
        ).scalar_one()

        sort_column = getattr(Article, sort_field)
        order = sort_column.asc() if sort_order == "asc" else sort_column.desc()
        query = (
            base_query.options(
                load_only(
                    Article.id,
                    Article.title,
                    Article.summary,
                    Article.status,
                    Article.source_topic,
                    Article.source_url,
                    Article.wechat_draft_id,
                    Article.quality_score,
                    Article.cover_image_url,
                    Article.quality_check_status,
                    Article.quality_checked_at,
                    Article.gzh_theme,
                    Article.tags,
                    Article.view_count,
                    Article.like_count,
                    Article.created_at,
                    Article.updated_at,
                )
            )
            .order_by(order)
            .offset(skip)
            .limit(limit)
        )

        result = await db.execute(query)
        articles = result.scalars().all()
        response.headers["X-Total-Count"] = str(total)
        return [ArticleListItem.from_article(article) for article in articles]
    except Exception as e:
        logger.error(f"获取文章列表失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取文章列表失败: {str(e)}")


@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(article_id: int, db: AsyncSession = Depends(get_db)):
    """获取文章详情"""
    try:
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()

        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")

        return ArticleResponse.from_article(article)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取文章详情失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取文章详情失败: {str(e)}")


@router.post("/", response_model=ArticleResponse)
async def create_article(
    request: CreateArticleRequest,
    db: AsyncSession = Depends(get_db),
):
    """创建文章（支持自动生成封面图）"""
    try:
        resolved_title = (request.title or request.topic or "未命名文章").strip()
        resolved_content = request.content or f"{request.topic or resolved_title}\n\n这是一篇自动创建的文章草稿。"

        logger.info(f"创建文章，标题: {resolved_title}")

        theme_id = (request.gzh_theme or "moyu-green").strip() or "moyu-green"
        try:
            from ..services.gzh_theme_service import gzh_theme_service
            theme_id = gzh_theme_service.resolve_theme_id(theme_id)
        except Exception:
            theme_id = theme_id[:50]

        article = Article(
            title=resolved_title,
            content=resolved_content,
            summary=request.summary,
            source_topic=request.source_topic,
            source_url=request.source_url,
            status=ArticleStatus.DRAFT,
            quality_check_status="unchecked",
            quality_check_data=None,
            quality_checked_at=None,
            quality_score=None,
            wechat_draft_id=None,
            gzh_theme=theme_id,
        )

        if request.tags:
            cleaned_tags = [tag.strip()[:50] for tag in request.tags if tag.strip()]
            cleaned_tags = list(dict.fromkeys(cleaned_tags))[:10]
            article.set_tags_list(cleaned_tags)

        _refresh_article_quality(article)
        db.add(article)
        await db.commit()
        await db.refresh(article)

        if request.generate_cover_image or bool(request.generate_cover):
            try:
                logger.info(
                    f"开始生成封面图，主题: {request.source_topic or request.title}, 提供商: {request.image_provider}, 风格: {request.image_style}"
                )
                topic = request.source_topic or request.title
                cover_image = await image_generation_service.generate_article_cover(
                    topic=topic,
                    style=request.image_style,
                    provider=request.image_provider,
                )

                if cover_image and cover_image.get("url"):
                    article.cover_image_url = cover_image["url"]
                    await db.commit()
                    await db.refresh(article)
                    logger.info(f"封面图生成成功: {article.cover_image_url}")
                else:
                    logger.warning(f"封面图生成失败，返回结果: {cover_image}")
            except Exception as img_error:
                logger.exception(f"生成封面图失败: {str(img_error)}")

        logger.info(f"文章创建成功，ID: {article.id}")
        return ArticleResponse.from_article(article)
    except Exception as e:
        logger.error(f"创建文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"创建文章失败: {str(e)}")


@router.put("/{article_id}", response_model=ArticleResponse)
async def update_article(
    article_id: int,
    request: UpdateArticleRequest,
    db: AsyncSession = Depends(get_db),
):
    """更新文章（支持更新封面图）"""
    try:
        logger.info(f"更新文章，ID: {article_id}")

        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()

        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")

        if request.title is not None:
            article.title = request.title
        if request.content is not None:
            article.content = request.content
        if request.summary is not None:
            article.summary = request.summary
        if request.source_topic is not None:
            article.source_topic = request.source_topic
        if request.source_url is not None:
            article.source_url = request.source_url
        if request.cover_image_url is not None:
            article.cover_image_url = request.cover_image_url
        if request.tags is not None:
            cleaned_tags = [tag.strip()[:50] for tag in request.tags if tag.strip()]
            cleaned_tags = list(dict.fromkeys(cleaned_tags))[:10]
            article.set_tags_list(cleaned_tags)
        if request.gzh_theme is not None:
            theme_id = (request.gzh_theme or "").strip() or "moyu-green"
            try:
                from ..services.gzh_theme_service import gzh_theme_service
                theme_id = gzh_theme_service.resolve_theme_id(theme_id)
            except Exception:
                theme_id = theme_id[:50]
            article.gzh_theme = theme_id

        if request.regenerate_cover_image:
            try:
                logger.info(f"开始重新生成封面图，文章ID: {article_id}")
                topic = article.source_topic or article.title
                cover_image = await image_generation_service.generate_article_cover(
                    topic=topic,
                    style=request.image_style,
                    provider=request.image_provider,
                )

                if cover_image and cover_image.get("url"):
                    article.cover_image_url = cover_image["url"]
                    logger.info(f"封面图重新生成成功: {article.cover_image_url}")
                else:
                    logger.warning("封面图重新生成失败，未返回有效的图片URL")
            except Exception as img_error:
                logger.error(f"重新生成封面图失败: {str(img_error)}")

        _refresh_article_quality(article)
        await db.commit()
        await db.refresh(article)

        logger.info(f"文章更新成功，ID: {article_id}")
        return ArticleResponse.from_article(article)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"更新文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"更新文章失败: {str(e)}")


@router.delete("/{article_id}")
async def delete_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
):
    """删除文章"""
    try:
        logger.info(f"删除文章，ID: {article_id}")
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()

        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")

        await db.delete(article)
        await db.commit()

        logger.info(f"文章删除成功，ID: {article_id}")
        return {"success": True, "message": "文章删除成功"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"删除文章失败: {str(e)}")


@router.post("/{article_id}/copy", response_model=ArticleResponse)
async def copy_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
):
    """复制文章"""
    try:
        logger.info(f"复制文章，ID: {article_id}")

        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        original_article = result.scalar_one_or_none()

        if not original_article:
            raise HTTPException(status_code=404, detail="文章不存在")

        new_article = Article(
            title=f"{original_article.title} (副本)",
            content=original_article.content,
            summary=original_article.summary,
            source_topic=original_article.source_topic,
            source_url=original_article.source_url,
            status=ArticleStatus.DRAFT,
            quality_score=original_article.quality_score,
            quality_check_status="unchecked",
            quality_check_data=None,
            quality_checked_at=None,
            cover_image_url=original_article.cover_image_url,
            tags=original_article.tags,
            gzh_theme=getattr(original_article, "gzh_theme", None) or "moyu-green",
        )

        db.add(new_article)
        await db.commit()
        await db.refresh(new_article)

        logger.info(f"文章复制成功，原ID: {article_id}, 新ID: {new_article.id}")
        return ArticleResponse.from_article(new_article)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"复制文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"复制文章失败: {str(e)}")

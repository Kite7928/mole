from pathlib import Path
from typing import Any, Dict, List
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..models.article import Article
from ..services.image_generation_service import image_generation_service

router = APIRouter()


class GenerateCoverImageRequest(BaseModel):
    """生成封面图请求"""

    topic: str = Field(..., description="文章主题")
    style: str = Field(default="professional", description="图片风格")
    provider: str = Field(default="dalle", description="图片生成提供商")


class GenerateBatchCoverImagesRequest(BaseModel):
    """批量生成封面图请求"""

    topic: str = Field(..., description="文章主题")
    style: str = Field(default="professional", description="图片风格")
    provider: str = Field(default="dalle", description="图片生成提供商")
    n: int = Field(default=3, ge=1, le=5, description="生成数量（1-5）")


@router.post("/generate-batch-covers", response_model=List[Dict[str, Any]])
async def generate_batch_cover_images(request: GenerateBatchCoverImagesRequest):
    """批量生成封面图"""
    try:
        logger.info(f"批量生成封面图，主题: {request.topic}, 数量: {request.n}")

        images = await image_generation_service.generate_batch_article_covers(
            topic=request.topic,
            style=request.style,
            provider=request.provider,
            n=request.n,
        )

        return images
    except Exception as e:
        logger.error(f"批量生成封面图失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"批量生成失败: {str(e)}")


@router.post("/{article_id}/generate-cover", response_model=Dict[str, Any])
async def generate_article_cover_image(
    article_id: int,
    request: GenerateCoverImageRequest,
    db: AsyncSession = Depends(get_db),
):
    """为文章生成封面图"""
    try:
        logger.info(f"为文章生成封面图，ID: {article_id}")

        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()

        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")

        cover_image = await image_generation_service.generate_article_cover(
            topic=request.topic,
            style=request.style,
            provider=request.provider,
        )

        if not cover_image or not cover_image.get("url"):
            raise HTTPException(status_code=500, detail="生成封面图失败")

        image_url = cover_image["url"]
        if image_url.startswith("http"):
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.get(image_url, timeout=60.0)
                    response.raise_for_status()

                    upload_dir = Path("uploads")
                    upload_dir.mkdir(parents=True, exist_ok=True)

                    file_ext = ".png" if ".png" in image_url else ".jpg"
                    local_filename = f"cover_{uuid.uuid4().hex[:16]}{file_ext}"
                    local_path = upload_dir / local_filename

                    with open(local_path, "wb") as f:
                        f.write(response.content)

                    image_url = f"uploads/{local_filename}"
                    logger.info(f"远程图片已下载到本地: {image_url}")
            except Exception as e:
                logger.warning(f"下载远程图片失败，使用原URL: {e}")

        article.cover_image_url = image_url
        await db.commit()
        await db.refresh(article)

        logger.info(f"封面图生成成功: {article.cover_image_url}")

        return {
            "article_id": article_id,
            "cover_image_url": article.cover_image_url,
            "image_style": request.style,
            "image_provider": request.provider,
            "prompt": cover_image.get("prompt"),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"生成封面图失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"生成封面图失败: {str(e)}")

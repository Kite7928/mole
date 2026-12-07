from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..models.article import Article, ArticleStatus

router = APIRouter()


class _BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BatchDeleteRequest(_BatchRequest):
    article_ids: List[int] = Field(..., description="文章ID列表", min_length=1)


class BatchUpdateStatusRequest(_BatchRequest):
    article_ids: List[int] = Field(..., description="文章ID列表", min_length=1)
    status: str = Field(..., description="新状态")


class BatchPublishRequest(_BatchRequest):
    article_ids: List[int] = Field(..., description="文章ID列表", min_length=1)


class BatchOperationResponse(BaseModel):
    success: bool
    message: str
    processed: int
    failed: int
    details: List[Dict[str, Any]] = Field(default_factory=list)


@router.post("/batch/delete", response_model=BatchOperationResponse)
async def batch_delete_articles(
    request: BatchDeleteRequest,
    db: AsyncSession = Depends(get_db),
):
    """批量删除本地文章。"""
    processed = 0
    failed = 0
    details: list[dict[str, Any]] = []
    try:
        for article_id in request.article_ids:
            result = await db.execute(select(Article).where(Article.id == article_id))
            article = result.scalar_one_or_none()
            if article is None:
                failed += 1
                details.append({"id": article_id, "status": "not_found"})
                continue
            await db.delete(article)
            processed += 1
            details.append({"id": article_id, "status": "deleted"})
        await db.commit()
    except Exception as error:
        await db.rollback()
        raise HTTPException(status_code=500, detail="批量删除失败") from error

    return BatchOperationResponse(
        success=failed == 0,
        message=f"批量删除完成：成功 {processed} 个，失败 {failed} 个",
        processed=processed,
        failed=failed,
        details=details,
    )


@router.post("/batch/update-status", response_model=BatchOperationResponse)
async def batch_update_status(
    request: BatchUpdateStatusRequest,
    db: AsyncSession = Depends(get_db),
):
    """仅允许管理员在本地草稿和就绪状态之间切换。"""
    allowed = {ArticleStatus.DRAFT.value, ArticleStatus.READY.value}
    if request.status not in allowed:
        raise HTTPException(
            status_code=403,
            detail={
                "type": "server_owned_article_status",
                "message": "生成、失败、微信草稿和正式发布状态只能由对应服务端流程设置",
            },
        )

    processed = 0
    failed = 0
    details: list[dict[str, Any]] = []
    try:
        for article_id in request.article_ids:
            result = await db.execute(select(Article).where(Article.id == article_id))
            article = result.scalar_one_or_none()
            if article is None:
                failed += 1
                details.append({"id": article_id, "status": "not_found"})
                continue
            article.status = ArticleStatus(request.status)
            processed += 1
            details.append({"id": article_id, "status": "updated"})
        await db.commit()
    except Exception as error:
        await db.rollback()
        raise HTTPException(status_code=500, detail="批量更新失败") from error

    return BatchOperationResponse(
        success=failed == 0,
        message=f"批量更新完成：成功 {processed} 个，失败 {failed} 个",
        processed=processed,
        failed=failed,
        details=details,
    )


@router.post("/batch/publish-wechat", response_model=BatchOperationResponse)
async def batch_publish_wechat(request: BatchPublishRequest):
    """旧批量微信写入在幂等草稿操作完成前保持关闭。"""
    del request
    raise HTTPException(
        status_code=503,
        detail={
            "type": "wechat_draft_write_disabled",
            "message": "批量微信草稿写入已停用，请使用受质量门槛保护的单篇草稿操作",
        },
    )

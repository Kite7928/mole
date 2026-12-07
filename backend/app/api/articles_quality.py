from typing import Any, Dict, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services.content_quality_service import content_quality_service

router = APIRouter()


class ArticleQualityCheckRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    summary: str = Field(default="", max_length=2000)
    content: str = Field(..., min_length=1)
    source_url: Optional[str] = Field(default=None, max_length=1000)


@router.post("/quality/check", response_model=Dict[str, Any])
async def check_article_quality(request: ArticleQualityCheckRequest):
    """Return deterministic, explainable article value checks."""
    return content_quality_service.evaluate(
        title=request.title,
        summary=request.summary,
        content=request.content,
        source_url=request.source_url,
    )

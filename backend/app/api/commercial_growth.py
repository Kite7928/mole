"""商业化增长 API：双分策略与指标回流任务。"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db, async_session_maker
from ..core.logger import logger
from ..services.commercial_growth_service import commercial_growth_service


router = APIRouter()


class ScorePolicyResponse(BaseModel):
    id: int
    click_weight: float
    value_weight: float
    click_threshold: float
    value_threshold: float
    total_threshold: float
    auto_rewrite_title: bool
    auto_rewrite_content: bool
    is_active: bool
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class UpdateScorePolicyRequest(BaseModel):
    click_weight: Optional[float] = Field(default=None, ge=0, le=1)
    value_weight: Optional[float] = Field(default=None, ge=0, le=1)
    click_threshold: Optional[float] = Field(default=None, ge=0, le=100)
    value_threshold: Optional[float] = Field(default=None, ge=0, le=100)
    total_threshold: Optional[float] = Field(default=None, ge=0, le=100)
    auto_rewrite_title: Optional[bool] = None
    auto_rewrite_content: Optional[bool] = None
    is_active: Optional[bool] = None


class ScoreEvaluateRequest(BaseModel):
    click_score: float = Field(..., ge=0, le=100)
    value_score: float = Field(..., ge=0, le=100)


class MetricsSyncJobRequest(BaseModel):
    source: str = Field(default="external_api")
    article_ids: list[int] = Field(default_factory=list)
    date_from: Optional[str] = Field(default=None, description="YYYY-MM-DD")
    date_to: Optional[str] = Field(default=None, description="YYYY-MM-DD")
    dry_run: bool = False
    run_async: bool = True


class PublishGateCheckRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)
    summary: str = Field(default="")
    declared_qualifications: list[str] = Field(default_factory=list)


async def _run_sync_job_background(job_id: int) -> None:
    async with async_session_maker() as session:
        job = await commercial_growth_service.get_sync_job(session, job_id)
        if not job:
            logger.warning(f"商业化回流任务不存在，跳过执行: job_id={job_id}")
            return
        await commercial_growth_service.run_sync_job(session, job)


@router.get("/score-policy", response_model=ScorePolicyResponse)
async def get_score_policy(db: AsyncSession = Depends(get_db)):
    policy = await commercial_growth_service.get_or_create_policy(db)
    return ScorePolicyResponse(**policy.to_dict())


@router.put("/score-policy", response_model=ScorePolicyResponse)
async def update_score_policy(
    request: UpdateScorePolicyRequest,
    db: AsyncSession = Depends(get_db),
):
    updates = request.model_dump(exclude_unset=True)

    click_weight = updates.get("click_weight")
    value_weight = updates.get("value_weight")
    if click_weight is not None and value_weight is not None:
        total_weight = click_weight + value_weight
        if abs(total_weight - 1.0) > 1e-6:
            raise HTTPException(status_code=400, detail="click_weight + value_weight 必须等于 1")

    policy = await commercial_growth_service.update_policy(db, updates)
    return ScorePolicyResponse(**policy.to_dict())


@router.post("/score-policy/evaluate", response_model=dict)
async def evaluate_score(
    request: ScoreEvaluateRequest,
    db: AsyncSession = Depends(get_db),
):
    policy = await commercial_growth_service.get_or_create_policy(db)
    result = commercial_growth_service.evaluate_score(
        click_score=request.click_score,
        value_score=request.value_score,
        policy=policy,
    )
    return {
        "success": True,
        "result": result,
    }


@router.post("/sync-jobs", response_model=dict)
async def create_metrics_sync_job(
    request: MetricsSyncJobRequest,
    db: AsyncSession = Depends(get_db),
):
    payload = request.model_dump()
    job = await commercial_growth_service.create_sync_job(db, request.source, payload)

    if request.run_async:
        asyncio.create_task(_run_sync_job_background(job.id))

    return {
        "success": True,
        "job": job.to_dict(),
    }


@router.get("/sync-jobs/{job_id}", response_model=dict)
async def get_metrics_sync_job(job_id: int, db: AsyncSession = Depends(get_db)):
    job = await commercial_growth_service.get_sync_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="同步任务不存在")

    return {
        "success": True,
        "job": job.to_dict(),
    }


@router.post("/sync-jobs/{job_id}/run", response_model=dict)
async def run_metrics_sync_job(job_id: int, db: AsyncSession = Depends(get_db)):
    job = await commercial_growth_service.get_sync_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="同步任务不存在")

    updated_job = await commercial_growth_service.run_sync_job(db, job)
    return {
        "success": True,
        "job": updated_job.to_dict(),
    }


@router.post("/publish-gate/check", response_model=dict)
async def check_publish_gate(request: PublishGateCheckRequest):
    result = commercial_growth_service.check_publish_compliance(
        title=request.title,
        content=request.content,
        summary=request.summary,
        declared_qualifications=request.declared_qualifications,
    )
    return {
        "success": True,
        "result": result,
    }

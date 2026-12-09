"""Trusted-source and candidate ingestion API."""

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..services.source_service import SourceValidationError, source_service

router = APIRouter()


class SourceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=8, max_length=1000)
    trust_level: str = Field(default="trusted", alias="trustLevel")


class CandidateCreateRequest(BaseModel):
    source_id: int | None = Field(default=None, alias="sourceId")
    url: str = Field(min_length=8, max_length=1000)
    title: str = Field(default="", max_length=500)
    summary: str | None = Field(default=None, max_length=10000)
    body: str | None = Field(default=None, max_length=100000)


class ManualCandidateCreateRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=100000)
    link: str | None = Field(default=None, max_length=1000)


class TrendCandidateCreateRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    evidence_url: str = Field(min_length=8, max_length=1000, alias="evidenceUrl")


def _unprocessable(exc: SourceValidationError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


@router.post("/", status_code=201, response_model=dict)
async def create_source(request: SourceCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        source = await source_service.create_source(
            db,
            name=request.name,
            url=request.url,
            trust_level=request.trust_level,
        )
    except SourceValidationError as exc:
        raise _unprocessable(exc) from exc
    return {"source": source_service.source_to_dict(source)}


@router.post("/candidates", response_model=dict)
async def ingest_candidate(request: CandidateCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        candidate, deduplicated = await source_service.ingest_rss(
            db,
            source_id=request.source_id,
            url=request.url,
            title=request.title,
            summary=request.summary,
            body=request.body,
        )
    except SourceValidationError as exc:
        raise _unprocessable(exc) from exc
    status_code = 200 if deduplicated else 201
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder({"candidate": source_service.candidate_to_dict(candidate), "deduplicated": deduplicated}),
    )


@router.post("/candidates/manual", status_code=201, response_model=dict)
async def ingest_manual_candidate(request: ManualCandidateCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        candidate, deduplicated = await source_service.ingest_manual(
            db,
            topic=request.topic,
            body=request.body,
            link=request.link,
        )
    except SourceValidationError as exc:
        raise _unprocessable(exc) from exc
    return JSONResponse(
        status_code=200 if deduplicated else 201,
        content=jsonable_encoder({"candidate": source_service.candidate_to_dict(candidate), "deduplicated": deduplicated}),
    )


@router.post("/candidates/trend", response_model=dict)
async def ingest_trend_candidate(request: TrendCandidateCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        candidate, deduplicated = await source_service.ingest_trend_signal(
            db,
            topic=request.topic,
            evidence_url=request.evidence_url,
        )
    except SourceValidationError as exc:
        raise _unprocessable(exc) from exc
    return JSONResponse(
        status_code=200 if deduplicated else 201,
        content=jsonable_encoder({"candidate": source_service.candidate_to_dict(candidate), "deduplicated": deduplicated}),
    )

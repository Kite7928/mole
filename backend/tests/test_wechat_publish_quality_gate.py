from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.wechat import _enforce_publish_compliance, publish_article_to_wechat_draft
from app.core.config import settings
from app.services.commercial_growth_service import commercial_growth_service


@pytest.mark.asyncio
async def test_publish_draft_persists_blocked_quality_before_external_write(monkeypatch):
    monkeypatch.setattr(settings, "WECHAT_DRAFT_WRITES_ENABLED", True)

    article = SimpleNamespace(
        id=69,
        title="空泛短文",
        summary="没有说明读者收益",
        content="这是一段很短且没有具体方法、案例或证据的正文。",
        source_url=None,
        quality_score=None,
        quality_check_status="unchecked",
        quality_checked_at=None,
    )
    article.set_quality_check_data = lambda report: setattr(article, "quality_check_data", report)

    class Result:
        def scalar_one_or_none(self):
            return article

    db = SimpleNamespace(
        execute=AsyncMock(return_value=Result()),
        commit=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(HTTPException) as exc_info:
        await publish_article_to_wechat_draft(article_id=69, theme="default", db=db)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail["error"] == "内容价值门禁拦截"
    assert article.quality_check_status == "blocked"
    assert article.quality_score < 60
    assert article.quality_check_data["blocking_issues"]
    db.commit.assert_awaited_once()


def test_publish_compliance_gate_blocks_risky_content(monkeypatch):
    report = {
        "gate_enabled": True,
        "pass_gate": False,
        "block_publish": True,
        "risk_level": "high",
        "blocking_issues": ["命中专项资质风险"],
        "warnings": [],
        "required_qualifications": ["相关业务资质"],
        "declared_qualifications": [],
        "triggered_rules": [],
        "recommended_actions": ["hold_publish"],
    }
    monkeypatch.setattr(
        commercial_growth_service,
        "check_publish_compliance",
        lambda **kwargs: report,
    )

    with pytest.raises(HTTPException) as exc_info:
        _enforce_publish_compliance(
            title="高风险内容",
            content="正文",
            summary="摘要",
            trace_id="test-gate",
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail["error"] == "发布前资质闸门拦截"
    assert exc_info.value.detail["compliance"] == report

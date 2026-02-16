import pytest
from httpx import AsyncClient

from app.models.commercial_policy import CommercialScorePolicy
from app.services.commercial_growth_service import CommercialGrowthService


def build_policy() -> CommercialScorePolicy:
    return CommercialScorePolicy(
        click_weight=0.35,
        value_weight=0.65,
        click_threshold=80.0,
        value_threshold=85.0,
        total_threshold=84.0,
        auto_rewrite_title=True,
        auto_rewrite_content=True,
        is_active=True,
    )


def test_evaluate_score_threshold_pass():
    """evaluate_score: all checks pass when scores exceed thresholds."""
    policy = build_policy()

    result = CommercialGrowthService.evaluate_score(
        click_score=90.0,
        value_score=92.0,
        policy=policy,
    )

    assert result["checks"]["click_pass"] is True
    assert result["checks"]["value_pass"] is True
    assert result["checks"]["total_pass"] is True
    assert result["publish_ready"] is True
    assert result["recommended_actions"] == []


def test_evaluate_score_threshold_fail():
    """evaluate_score: returns rewrite/hold actions when checks fail."""
    policy = build_policy()

    result = CommercialGrowthService.evaluate_score(
        click_score=70.0,
        value_score=90.0,
        policy=policy,
    )

    assert result["checks"]["click_pass"] is False
    assert result["checks"]["value_pass"] is True
    assert result["checks"]["total_pass"] is False
    assert result["publish_ready"] is False
    assert "rewrite_title" in result["recommended_actions"]
    assert "hold_publish" in result["recommended_actions"]
    assert "rewrite_content" not in result["recommended_actions"]


@pytest.mark.asyncio
async def test_create_metrics_sync_job_response_shape(client: AsyncClient):
    """create_metrics_sync_job: returns success + job payload structure."""
    response = await client.post(
        "/api/commercial-growth/sync-jobs",
        json={
            "source": "external_api",
            "article_ids": [1, 2],
            "date_from": "2026-02-01",
            "date_to": "2026-02-10",
            "dry_run": True,
            "run_async": False,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["success"] is True
    assert "job" in data
    assert data["job"]["id"] > 0
    assert data["job"]["source"] == "external_api"
    assert data["job"]["status"] == "pending"
    assert data["job"]["request_payload"]["article_ids"] == [1, 2]
    assert data["job"]["request_payload"]["run_async"] is False


def test_publish_compliance_blocks_medical_marketing_without_qualification():
    service = CommercialGrowthService()
    result = service.check_publish_compliance(
        title="医生推荐的保健食品清单",
        summary="教你如何选择",
        content="这款保健食品疗效显著，今天下单有优惠，点击链接购买。",
        declared_qualifications=[],
    )

    assert result["gate_enabled"] is True
    assert result["block_publish"] is True
    assert len(result["blocking_issues"]) >= 1
    assert "医疗/药械/保健食品广告审查与相关经营资质" in result["required_qualifications"]


def test_publish_compliance_warns_for_marketing_without_ad_disclosure():
    service = CommercialGrowthService()
    result = service.check_publish_compliance(
        title="效率工具推荐",
        summary="",
        content="今天有团购优惠，私信领取购买链接。",
        declared_qualifications=[],
    )

    assert result["block_publish"] is False
    assert any("广告" in item for item in result["warnings"])


@pytest.mark.asyncio
async def test_publish_gate_check_api_returns_blocking_result(client: AsyncClient):
    response = await client.post(
        "/api/commercial-growth/publish-gate/check",
        json={
            "title": "今日头条新闻播报",
            "summary": "每日新闻更新",
            "content": "这里是新闻快讯栏目，持续更新今日要闻。",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["result"]["block_publish"] is True
    assert len(payload["result"]["required_qualifications"]) >= 1

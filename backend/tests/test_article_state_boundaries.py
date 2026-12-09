from __future__ import annotations

import pytest


PROTECTED_CREATE_FIELDS = [
    ("status", "published"),
    ("quality_check_status", "pass"),
    ("quality_check_data", {"passed": True}),
    ("quality_checked_at", "2026-07-19T00:00:00"),
    ("quality_score", 100),
    ("wechat_draft_id", "remote-draft"),
]


@pytest.mark.parametrize(("field", "value"), PROTECTED_CREATE_FIELDS)
async def test_create_article_rejects_server_owned_state(client, field, value):
    response = await client.post(
        "/api/articles/",
        json={"title": "边界测试", "content": "正文", field: value},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(("field", "value"), PROTECTED_CREATE_FIELDS)
async def test_update_article_rejects_server_owned_state(client, field, value):
    created = await client.post(
        "/api/articles/",
        json={"title": "边界测试", "content": "正文", "generate_cover_image": False},
    )
    assert created.status_code == 200
    created_data = created.json()
    article_id = created_data["id"]
    # 质量字段由服务端在创建时计算，记录基线用于对比
    baseline_quality_status = created_data["quality_check_status"]
    baseline_quality_score = created_data.get("quality_score")

    response = await client.put(f"/api/articles/{article_id}", json={field: value})
    assert response.status_code == 422

    current = await client.get(f"/api/articles/{article_id}")
    assert current.json()["status"] == "draft"
    assert current.json()["quality_check_status"] == baseline_quality_status
    assert current.json().get("quality_score") == baseline_quality_score
    assert current.json()["wechat_draft_id"] is None


async def test_update_article_accepts_editable_source_metadata(client):
    created = await client.post(
        "/api/articles/",
        json={"title": "来源边界", "content": "正文", "generate_cover_image": False},
    )
    article_id = created.json()["id"]

    updated = await client.put(
        f"/api/articles/{article_id}",
        json={"source_topic": "热点原题", "source_url": "https://example.com/source"},
    )

    assert updated.status_code == 200
    current = await client.get(f"/api/articles/{article_id}")
    assert current.json()["source_topic"] == "热点原题"
    assert current.json()["source_url"] == "https://example.com/source"


async def test_batch_cannot_mark_articles_published(client):
    created = await client.post(
        "/api/articles/",
        json={"title": "批量边界", "content": "正文", "generate_cover_image": False},
    )
    article_id = created.json()["id"]

    response = await client.post(
        "/api/articles/batch/update-status",
        json={"article_ids": [article_id], "status": "published"},
    )
    assert response.status_code in {403, 422}

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_create_article(client: AsyncClient, db: AsyncSession):
    """Test creating a new article."""
    response = await client.post(
        "/api/articles/",
        json={
            "topic": "测试主题",
            "style": "professional",
            "length": "short",
            "enable_research": False,
            "generate_cover": False,
            "ai_model": "gpt-4"
        }
    )

    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["title"] is not None
    assert data["content"] is not None


@pytest.mark.asyncio
async def test_list_articles(client: AsyncClient):
    """Test listing articles."""
    response = await client.get("/api/articles/")

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)


@pytest.mark.asyncio
async def test_list_articles_is_paginated_without_content(client: AsyncClient, db: AsyncSession):
    """列表只返回元数据，并给出分页总数。"""
    for index in range(2):
        create_response = await client.post(
            "/api/articles/",
            json={
                "title": f"列表文章 {index}",
                "content": f"第 {index} 篇正文",
                "generate_cover_image": False,
            },
        )
        assert create_response.status_code == 200

    first_page = await client.get("/api/articles/?limit=1")
    assert first_page.status_code == 200
    assert first_page.headers["X-Total-Count"] == "2"
    first_items = first_page.json()
    assert len(first_items) == 1
    assert "content" not in first_items[0]

    second_page = await client.get("/api/articles/?skip=1&limit=1")
    assert second_page.status_code == 200
    assert len(second_page.json()) == 1
    assert second_page.json()[0]["id"] != first_items[0]["id"]


@pytest.mark.asyncio
async def test_get_article(client: AsyncClient, db: AsyncSession):
    """Test getting a specific article."""
    # First create an article
    create_response = await client.post(
        "/api/articles/",
        json={
            "topic": "测试主题",
            "style": "professional",
            "length": "short",
            "enable_research": False,
            "generate_cover": False
        }
    )
    article_id = create_response.json()["id"]

    # Then get it
    response = await client.get(f"/api/articles/{article_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == article_id


@pytest.mark.asyncio
async def test_delete_article(client: AsyncClient, db: AsyncSession):
    """Test deleting an article."""
    # First create an article
    create_response = await client.post(
        "/api/articles/",
        json={
            "topic": "测试主题",
            "style": "professional",
            "length": "short",
            "enable_research": False,
            "generate_cover": False
        }
    )
    article_id = create_response.json()["id"]

    # Then delete it
    response = await client.delete(f"/api/articles/{article_id}")

    assert response.status_code == 200

    # Verify it's deleted
    get_response = await client.get(f"/api/articles/{article_id}")
    assert get_response.status_code == 404
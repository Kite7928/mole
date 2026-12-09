"""编辑器图片上传接口测试。"""

import pytest
from httpx import AsyncClient

from app.core.config import settings

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"test-image"


@pytest.mark.asyncio
async def test_upload_image_writes_file(client: AsyncClient, monkeypatch, tmp_path):
    """上传成功后返回同源 URL，文件落盘。"""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))

    response = await client.post(
        "/api/upload",
        files={"file": ("cover.png", PNG_BYTES, "image/png")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["size"] == len(PNG_BYTES)
    assert data["url"] == f"/uploads/{data['filename']}"
    assert (tmp_path / data["filename"]).read_bytes() == PNG_BYTES


@pytest.mark.asyncio
async def test_upload_rejects_non_image(client: AsyncClient):
    """非图片扩展名与 MIME 均被拒绝。"""
    response = await client.post(
        "/api/upload",
        files={"file": ("note.txt", b"plain text", "text/plain")},
    )

    assert response.status_code == 415

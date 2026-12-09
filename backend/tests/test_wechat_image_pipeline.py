"""微信正文图片预检与重试逻辑测试。"""

import os
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from app.api import wechat as wechat_api


def test_prepare_image_for_wechat_upload_keep_valid_small_jpg(tmp_path):
    image_path = tmp_path / "small.jpg"
    Image.new("RGB", (320, 200), color="white").save(image_path, format="JPEG", quality=85)

    upload_path, cleanup_paths, report = wechat_api._prepare_image_for_wechat_upload(
        str(image_path),
        trace_id="test-trace",
        index=1,
    )

    assert upload_path == str(image_path)
    assert cleanup_paths == []
    assert report["prepared_size"] == report["original_size"]


def test_prepare_image_for_wechat_upload_transcode_bmp(tmp_path):
    image_path = tmp_path / "source.bmp"
    Image.new("RGB", (640, 360), color="blue").save(image_path, format="BMP")

    upload_path, cleanup_paths, report = wechat_api._prepare_image_for_wechat_upload(
        str(image_path),
        trace_id="test-trace",
        index=2,
    )

    try:
        assert upload_path.endswith(".jpg")
        assert os.path.exists(upload_path)
        assert len(cleanup_paths) >= 1
        assert report["transcoded"] is True
    finally:
        for cleanup_path in cleanup_paths:
            if os.path.exists(cleanup_path):
                os.remove(cleanup_path)


@pytest.mark.asyncio
async def test_upload_image_with_retry_success_on_second_attempt(monkeypatch):
    upload_mock = AsyncMock(side_effect=[ValueError("first fail"), "https://wechat.example/image.jpg"])
    monkeypatch.setattr(wechat_api.wechat_service, "upload_article_image", upload_mock)

    wechat_url, attempts = await wechat_api._upload_image_with_retry(
        access_token="token",
        file_path="fake.jpg",
        trace_id="test-trace",
        index=3,
        retries=3,
    )

    assert wechat_url == "https://wechat.example/image.jpg"
    assert attempts == 2
    assert upload_mock.await_count == 2


@pytest.mark.asyncio
async def test_upload_image_with_retry_raise_after_exhausted(monkeypatch):
    upload_mock = AsyncMock(side_effect=ValueError("always fail"))
    monkeypatch.setattr(wechat_api.wechat_service, "upload_article_image", upload_mock)

    with pytest.raises(ValueError, match="wechat_operation_failed"):
        await wechat_api._upload_image_with_retry(
            access_token="token",
            file_path="fake.jpg",
            trace_id="test-trace",
            index=4,
            retries=2,
        )

    assert upload_mock.await_count == 2


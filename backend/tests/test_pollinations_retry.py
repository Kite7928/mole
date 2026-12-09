"""测试 Pollinations 重试机制"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
import pytest
import httpx

from app.services.image_providers import PollinationsProvider


@pytest.mark.asyncio
async def test_pollinations_retries_on_read_timeout():
    """测试读取超时时自动重试"""
    provider = PollinationsProvider({})
    call_count = 0

    class _SuccessResp:
        status_code = 200
        headers = {"content-type": "image/jpeg"}
        content = b"\xff\xd8\xff" + b"0" * 100

        def raise_for_status(self):
            return None

    async def fake_get(url, timeout=60.0):
        nonlocal call_count
        call_count += 1
        if call_count < 2:
            raise httpx.ReadTimeout("Read timed out")
        return _SuccessResp()

    provider.http_client.get = fake_get  # type: ignore[method-assign]

    with patch.object(provider, "_generate_temp_path", return_value="tmp.jpg"):
        with patch("builtins.open", MagicMock(
            __enter__=lambda s: s,
            __exit__=lambda *a: None,
            write=lambda data: None
        )):
            path = await provider.generate("测试提示词", width=900, height=500, max_retries=3)

    assert path == "tmp.jpg"
    assert call_count == 2  # 第一次超时，第二次成功
    await provider.close()


@pytest.mark.asyncio
async def test_pollinations_retries_on_http_500():
    """测试 HTTP 5xx 错误时自动重试"""
    provider = PollinationsProvider({})
    call_count = 0

    class _SuccessResp:
        status_code = 200
        headers = {"content-type": "image/jpeg"}
        content = b"\xff\xd8\xff" + b"0" * 100

        def raise_for_status(self):
            return None

    class _ErrorResp:
        status_code = 503

        def raise_for_status(self):
            raise httpx.HTTPStatusError("Service Unavailable", request=None, response=self)

    async def fake_get(url, timeout=60.0):
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return _ErrorResp()
        return _SuccessResp()

    provider.http_client.get = fake_get  # type: ignore[method-assign]

    with patch.object(provider, "_generate_temp_path", return_value="tmp.jpg"):
        with patch("builtins.open", MagicMock(
            __enter__=lambda s: s,
            __exit__=lambda *a: None,
            write=lambda data: None
        )):
            path = await provider.generate("测试提示词", width=900, height=500, max_retries=3)

    assert path == "tmp.jpg"
    assert call_count == 3  # 两次 503，第三次成功
    await provider.close()


@pytest.mark.asyncio
async def test_pollinations_no_retry_on_404():
    """测试 404 错误不重试（提示词问题）"""
    provider = PollinationsProvider({})
    call_count = 0

    class _ErrorResp:
        status_code = 404
        headers = {}
        content = b""

        def raise_for_status(self):
            raise httpx.HTTPStatusError("Not Found", request=None, response=self)

    async def fake_get(url, timeout=60.0):
        nonlocal call_count
        call_count += 1
        return _ErrorResp()

    provider.http_client.get = fake_get  # type: ignore[method-assign]

    path = await provider.generate("测试提示词", width=900, height=500, max_retries=3)

    assert path is None
    assert call_count == 1  # 404 不重试
    assert "404" in provider.last_error
    await provider.close()


@pytest.mark.asyncio
async def test_pollinations_exhausts_retries():
    """测试重试次数用尽后返回 None"""
    provider = PollinationsProvider({})
    call_count = 0

    async def fake_get(url, timeout=60.0):
        nonlocal call_count
        call_count += 1
        raise httpx.ReadTimeout("Always timeout")

    provider.http_client.get = fake_get  # type: ignore[method-assign]

    path = await provider.generate("测试提示词", width=900, height=500, max_retries=3)

    assert path is None
    assert call_count == 3  # 尝试了 3 次
    assert "读取超时" in provider.last_error
    await provider.close()


@pytest.mark.asyncio
async def test_pollinations_exponential_backoff(monkeypatch):
    """测试重试使用指数退避策略"""
    provider = PollinationsProvider({})
    sleep_times = []

    async def fake_sleep(seconds):
        sleep_times.append(seconds)

    monkeypatch.setattr("asyncio.sleep", fake_sleep)

    call_count = 0

    async def fake_get(url, timeout=60.0):
        nonlocal call_count
        call_count += 1
        raise httpx.ReadTimeout("Timeout")

    provider.http_client.get = fake_get  # type: ignore[method-assign]

    path = await provider.generate("测试提示词", width=900, height=500, max_retries=3)

    assert path is None
    assert call_count == 3
    # 第 1 次失败后等待 2^0=1 秒，第 2 次失败后等待 2^1=2 秒
    assert sleep_times == [1, 2]
    await provider.close()

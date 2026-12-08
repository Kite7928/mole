"""延迟创建 httpx.AsyncClient，避免应用导入期同步加载 CA 证书。"""

from __future__ import annotations

from typing import Any, Callable

import httpx


class LazyAsyncClient:
    """首次访问属性时才创建 httpx.AsyncClient。

    服务对象在模块导入时构造；若此时创建 httpx 客户端，CPython 会同步加载
    系统 CA 证书（Windows 上每个客户端约 0.5-1 秒）。把创建推迟到首次真实
    请求可显著缩短本地启动时间；从未使用过的客户端在关闭时不执行任何操作。
    """

    def __init__(self, factory: Callable[[], httpx.AsyncClient]) -> None:
        self._factory = factory
        self._client: httpx.AsyncClient | None = None

    def _ensure(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = self._factory()
        return self._client

    def __getattr__(self, name: str) -> Any:
        # 避免 pydantic/copy/inspect 等框架探测 dunder 属性时误创建客户端。
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return getattr(self._ensure(), name)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

"""Configuration endpoints for non-secret preferences and deployment status."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

import httpx

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.database import get_db
from ..core.logger import logger
from ..services.ai_protocol import (
    describe_api_key,
    is_placeholder_api_key,
    normalize_openai_compatible_base_url,
    openai_compat_headers,
    sanitize_api_key,
    sanitize_model_id,
)
from ..services.config_service import config_service
from ..services.image_provider_manager import image_provider_manager
from ..services.runtime_credentials import runtime_credential_service

router = APIRouter()


class _BrowserConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfigRequest(_BrowserConfigModel):
    ai_provider: str = Field(default="deepseek", max_length=50)
    base_url: str = Field(default="https://api.deepseek.com/v1", max_length=500)
    model: str = Field(default="deepseek-chat", max_length=100)
    api_protocol: Literal["auto", "chat_completions", "responses", "gemini"] = "auto"
    enable_auto_publish: bool = False
    max_news_count: int = Field(default=20, ge=1, le=100)

    @field_validator("enable_auto_publish")
    @classmethod
    def reject_auto_publish(cls, value: bool) -> bool:
        if value:
            raise ValueError("系统不支持自动正式发布")
        return False


class ProviderConfigRequest(_BrowserConfigModel):
    provider: str = Field(max_length=50)
    base_url: Optional[str] = Field(default=None, max_length=500)
    model: Optional[str] = Field(default=None, max_length=100)
    is_enabled: bool = True
    is_default: bool = False


class ModelProbeRequest(_BrowserConfigModel):
    ai_provider: Optional[str] = Field(default=None, max_length=50)
    base_url: str = Field(min_length=1, max_length=500)
    api_key: Optional[str] = Field(default=None, max_length=2000)


def _normalize_model_payload(payload: Any) -> list[dict[str, str]]:
    if isinstance(payload, dict):
        raw_models = payload.get("data") or payload.get("models") or []
    elif isinstance(payload, list):
        raw_models = payload
    else:
        raw_models = []

    seen: set[str] = set()
    models: list[dict[str, str]] = []
    for item in raw_models:
        model_id = ""
        if isinstance(item, str):
            model_id = item
        elif isinstance(item, dict):
            value = item.get("id") or item.get("name") or item.get("model")
            model_id = value if isinstance(value, str) else ""

        model_id = sanitize_model_id(model_id)
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        models.append({"id": model_id, "name": model_id})

    return sorted(models, key=lambda model: model["id"].lower())


async def _safe_call(operation: str, coro):
    try:
        return await coro
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except HTTPException:
        raise
    except Exception as error:
        logger.error("配置接口失败: %s", operation)
        raise HTTPException(status_code=500, detail="配置操作失败，请稍后重试") from error


@router.get("/providers", response_model=dict)
async def get_all_providers(db: AsyncSession = Depends(get_db)):
    providers = await _safe_call("获取 AI 提供商", config_service.get_all_provider_configs(db))
    return {"success": True, "providers": providers, "total": len(providers)}


@router.get("/providers/status/overview", response_model=dict)
async def get_providers_status(db: AsyncSession = Depends(get_db)):
    providers = await _safe_call("获取 AI 提供商状态", config_service.get_configured_providers(db))
    configured = [provider for provider in providers if provider["configured"]]
    enabled = [provider for provider in configured if provider["is_enabled"]]
    recommended = await _safe_call("获取推荐 AI 提供商", config_service.get_recommended_provider(db))
    return {
        "success": True,
        "overview": {
            "total_providers": len(providers),
            "configured_count": len(configured),
            "enabled_count": len(enabled),
            "has_recommended": recommended is not None,
            "recommended_provider": recommended["provider"] if recommended else None,
            "recommended_name": recommended["name"] if recommended else None,
        },
        "providers": providers,
    }


@router.get("/providers/configured", response_model=dict)
async def get_configured_providers(db: AsyncSession = Depends(get_db)):
    providers = await _safe_call("获取已配置 AI 提供商", config_service.get_configured_providers(db))
    configured = [provider for provider in providers if provider["configured"]]
    unconfigured = [provider for provider in providers if not provider["configured"]]
    return {
        "success": True,
        "providers": providers,
        "configured_count": len(configured),
        "unconfigured_count": len(unconfigured),
        "configured": configured,
        "unconfigured": unconfigured,
    }


@router.get("/providers/recommended", response_model=dict)
async def get_recommended_provider(db: AsyncSession = Depends(get_db)):
    provider = await _safe_call("获取推荐 AI 提供商", config_service.get_recommended_provider(db))
    return {
        "success": True,
        "provider": provider,
        "message": "已找到可用 AI 提供商" if provider else "尚未配置部署机密中的 AI 提供商",
    }


@router.get("/providers/{provider}", response_model=dict)
async def get_provider_config(provider: str, db: AsyncSession = Depends(get_db)):
    config = await _safe_call("获取 AI 提供商", config_service.get_provider_config(db, provider))
    if config is None:
        raise HTTPException(status_code=404, detail="AI 提供商不存在")
    return {"success": True, "config": config}


@router.post("/providers", response_model=dict)
async def save_provider_config(request: ProviderConfigRequest, db: AsyncSession = Depends(get_db)):
    config = await _safe_call(
        "保存 AI 提供商元数据",
        config_service.save_provider_config(
            db=db,
            provider=request.provider,
            base_url=request.base_url,
            model=request.model,
            is_enabled=request.is_enabled,
            is_default=request.is_default,
        ),
    )
    return {"success": True, "message": "AI 提供商元数据已保存", "config_id": config.id}


@router.post("/providers/{provider}/activate", response_model=dict)
async def activate_provider(provider: str, db: AsyncSession = Depends(get_db)):
    config = await _safe_call("激活 AI 提供商", config_service.activate_provider(db, provider))
    return {"success": True, "message": "默认 AI 提供商已更新", "config": config}


@router.delete("/providers/{provider}", response_model=dict)
async def delete_provider_config(provider: str, db: AsyncSession = Depends(get_db)):
    deleted = await _safe_call("删除 AI 提供商元数据", config_service.delete_provider_config(db, provider))
    if not deleted:
        raise HTTPException(status_code=404, detail="AI 提供商元数据不存在")
    return {"success": True, "message": "AI 提供商元数据已删除"}


@router.post("/providers/{provider}/test", response_model=dict)
async def test_provider_connection(provider: str, db: AsyncSession = Depends(get_db)):
    return await _safe_call("测试 AI 提供商", config_service.test_provider_connection(db, provider))


@router.get("/providers/{provider}/models", response_model=dict)
async def list_saved_provider_models(provider: str, db: AsyncSession = Depends(get_db)):
    """用设置页已保存的 Base URL + 密钥拉 /v1/models，写作台可自动填入。"""
    meta = await _safe_call("读取 AI 提供商", config_service.get_provider_config(db, provider))
    if not meta:
        raise HTTPException(status_code=404, detail="未找到该 AI 提供商配置")
    base_url = normalize_openai_compatible_base_url(str(meta.get("base_url") or ""))
    api_key = await runtime_credential_service.resolve_ai_provider_api_key(db, provider)
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="请先在设置页填写有效的 Base URL")
    if not api_key:
        raise HTTPException(status_code=422, detail="请先在设置页保存该提供商的完整 API Key")
    logger.info(
        "拉取模型列表 provider=%s url=%s/models key=%s",
        provider,
        base_url,
        describe_api_key(api_key),
    )
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0, read=30.0, write=10.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.get(
                f"{base_url}/models",
                headers=openai_compat_headers(api_key),
            )
            if response.status_code in {401, 403}:
                raise HTTPException(
                    status_code=401,
                    detail=(
                        f"拉取模型鉴权失败（HTTP {response.status_code}）。"
                        f"当前请求 GET {base_url}/models。"
                        "能看到下拉缓存不代表令牌有效，请到设置页重新测试连接。"
                    ),
                )
            response.raise_for_status()
            models = _normalize_model_payload(response.json())
        if not models:
            raise HTTPException(status_code=502, detail="服务未返回可识别的模型列表")
        await config_service.cache_provider_models(db, provider, models)
        return {"success": True, "provider": provider, "base_url": base_url, "models": models, "total": len(models), "cached": False}
    except HTTPException:
        raise
    except httpx.HTTPStatusError as error:
        cached = meta.get("cached_models") if isinstance(meta.get("cached_models"), list) else []
        if cached and error.response.status_code >= 500:
            return {"success": True, "provider": provider, "base_url": base_url, "models": cached, "total": len(cached), "cached": True}
        raise HTTPException(status_code=502, detail=f"模型列表读取失败（{error.response.status_code}）") from error
    except Exception as error:
        cached = meta.get("cached_models") if isinstance(meta.get("cached_models"), list) else []
        if cached:
            return {"success": True, "provider": provider, "base_url": base_url, "models": cached, "total": len(cached), "cached": True}
        raise HTTPException(status_code=502, detail="模型列表读取失败，请检查 Base URL、API Key 和网络") from error


@router.post("/models/probe", response_model=dict)
async def probe_models(request: ModelProbeRequest, db: AsyncSession = Depends(get_db)):
    base_url = normalize_openai_compatible_base_url(request.base_url)
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="Base URL 必须以 http:// 或 https:// 开头")
    api_key = sanitize_api_key(request.api_key)
    if is_placeholder_api_key(api_key):
        api_key = ""
    if not api_key and request.ai_provider:
        api_key = await runtime_credential_service.resolve_ai_provider_api_key(db, request.ai_provider)
    if not api_key:
        raise HTTPException(status_code=422, detail="请填写完整 API Key，或先完成连接测试以加密保存密钥")

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0, read=30.0, write=10.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.get(
                f"{base_url}/models",
                headers=openai_compat_headers(api_key),
            )
            response.raise_for_status()
            models = _normalize_model_payload(response.json())

        if not models:
            raise HTTPException(status_code=502, detail="服务未返回可识别的模型列表")

        if request.ai_provider:
            await config_service.cache_provider_models(db, request.ai_provider, models)
        return {"success": True, "base_url": base_url, "models": models, "total": len(models)}
    except HTTPException:
        raise
    except httpx.HTTPStatusError as error:
        logger.warning("模型列表读取失败，状态码: %s", error.response.status_code)
        raise HTTPException(status_code=502, detail=f"模型列表读取失败（{error.response.status_code}）") from error
    except Exception as error:
        logger.warning("模型列表读取失败")
        raise HTTPException(status_code=502, detail="模型列表读取失败，请检查 Base URL、API Key 和网络") from error


@router.get("/readiness", response_model=dict)
async def get_settings_readiness(db: AsyncSession = Depends(get_db)):
    """聚合设置就绪状态：写作 AI / 配图 / 微信（不回传任何密钥）。"""
    providers = await _safe_call("获取 AI 提供商状态", config_service.get_configured_providers(db))
    configured_providers = [item for item in providers if item.get("configured")]
    recommended = await _safe_call("获取推荐 AI 提供商", config_service.get_recommended_provider(db))
    ai_ready = len(configured_providers) > 0
    ai_detail = (
        f"{recommended['name']} 等 {len(configured_providers)} 个可用"
        if recommended and ai_ready
        else (f"{len(configured_providers)} 个提供商已配置密钥" if ai_ready else "尚未配置写作 AI 密钥")
    )

    image_configs = await _safe_call("获取配图配置", image_provider_manager.get_all_configs(db))
    ready_images = [
        item
        for item in image_configs
        if item.get("is_enabled") and item.get("configured")
    ]
    image_ready = len(ready_images) > 0
    image_names = "、".join(str(item.get("name") or item.get("provider_type") or "") for item in ready_images[:2] if item)
    image_detail = (
        f"{image_names}{' 等' if len(ready_images) > 2 else ''}可用"
        if image_ready
        else "尚未启用可用配图渠道"
    )

    wechat_ready = bool(settings.WECHAT_APP_ID and settings.WECHAT_APP_SECRET)
    wechat_detail = "AppID / AppSecret 已配置" if wechat_ready else "尚未配置微信公众号凭据"

    checks = [
        {
            "id": "ai",
            "label": "写作 AI",
            "ready": ai_ready,
            "required_for_write": True,
            "detail": ai_detail,
            "href": "/settings",
        },
        {
            "id": "image",
            "label": "配图",
            "ready": image_ready,
            "required_for_write": False,
            "detail": image_detail,
            "href": "/settings",
        },
        {
            "id": "wechat",
            "label": "微信",
            "ready": wechat_ready,
            "required_for_write": False,
            "detail": wechat_detail,
            "href": "/settings",
        },
    ]
    ready_count = sum(1 for item in checks if item["ready"])
    write_ready = all(item["ready"] for item in checks if item["required_for_write"])
    fully_ready = ready_count == len(checks)

    return {
        "success": True,
        "ready": write_ready,
        "fully_ready": fully_ready,
        "ready_count": ready_count,
        "total_count": len(checks),
        "checks": checks,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def _normalize_http_url(value: str, *, field_name: str) -> str:
    url = (value or "").strip().rstrip("/")
    if not url:
        raise HTTPException(status_code=422, detail=f"{field_name} 不能为空")
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail=f"{field_name} 必须以 http:// 或 https:// 开头")
    return url


def _normalize_fallback_urls(values: list[str] | str | None) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        raw_items = [item.strip() for item in values.split(",")]
    else:
        raw_items = [str(item).strip() for item in values]
    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        if not item:
            continue
        url = _normalize_http_url(item, field_name="兜底 RSSHub 地址")
        if url in seen:
            continue
        seen.add(url)
        normalized.append(url)
    return normalized


def _effective_rsshub_urls(base_url: str, fallback_urls: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in [base_url, *fallback_urls]:
        normalized = (item or "").strip().rstrip("/")
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
    return ordered


class RssHubConfigRequest(_BrowserConfigModel):
    base_url: str = Field(..., max_length=500, description="主 RSSHub 实例")
    fallback_urls: list[str] = Field(default_factory=list, description="兜底实例列表")


@router.get("/rsshub", response_model=dict)
async def get_rsshub_config(db: AsyncSession = Depends(get_db)):
    """读取 RSSHub 主地址与兜底源（非密钥）。"""
    stored = await runtime_credential_service.get(db, "rsshub")
    base_url = str(stored.get("base_url") or settings.RSSHUB_BASE_URL or "").strip().rstrip("/")
    raw_fallbacks = stored.get("fallback_urls")
    if isinstance(raw_fallbacks, list):
        fallback_urls = [str(item).strip().rstrip("/") for item in raw_fallbacks if str(item).strip()]
    elif isinstance(raw_fallbacks, str) and raw_fallbacks.strip():
        fallback_urls = [item.strip().rstrip("/") for item in raw_fallbacks.split(",") if item.strip()]
    else:
        fallback_urls = list(settings.RSSHUB_FALLBACK_URLS or [])

    return {
        "success": True,
        "config": {
            "base_url": base_url,
            "fallback_urls": fallback_urls,
            "effective_urls": _effective_rsshub_urls(base_url, fallback_urls),
            "source": "database" if stored else "env",
        },
    }


@router.post("/rsshub", response_model=dict)
async def save_rsshub_config(request: RssHubConfigRequest, db: AsyncSession = Depends(get_db)):
    """保存 RSSHub 主地址与兜底源，立即写入进程配置。"""
    base_url = _normalize_http_url(request.base_url, field_name="主 RSSHub 地址")
    fallback_urls = _normalize_fallback_urls(request.fallback_urls)
    # 主源不要重复出现在兜底列表
    fallback_urls = [item for item in fallback_urls if item != base_url]

    await runtime_credential_service.save(
        db,
        "rsshub",
        {
            "base_url": base_url,
            "fallback_urls": fallback_urls,
        },
    )
    settings.RSSHUB_BASE_URL = base_url
    settings.RSSHUB_FALLBACK_URLS = fallback_urls
    logger.info("RSSHub 配置已更新 base=%s fallbacks=%s", base_url, len(fallback_urls))
    return {
        "success": True,
        "message": "RSSHub 配置已保存",
        "config": {
            "base_url": base_url,
            "fallback_urls": fallback_urls,
            "effective_urls": _effective_rsshub_urls(base_url, fallback_urls),
            "source": "database",
        },
    }


@router.post("/rsshub/test", response_model=dict)
async def test_rsshub_config(request: RssHubConfigRequest | None = None):
    """探测 RSSHub 实例是否可访问（使用 /ithome/rss 做轻量探测）。"""
    base_url = _normalize_http_url(
        (request.base_url if request else None) or settings.RSSHUB_BASE_URL,
        field_name="主 RSSHub 地址",
    )
    fallback_urls = _normalize_fallback_urls(
        request.fallback_urls if request is not None else settings.RSSHUB_FALLBACK_URLS
    )
    targets = _effective_rsshub_urls(base_url, fallback_urls)
    results: list[dict[str, Any]] = []
    any_ok = False
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(8.0, connect=4.0),
        follow_redirects=True,
        trust_env=settings.RSS_FETCH_TRUST_ENV,
    ) as client:
        for target in targets:
            probe_url = f"{target}/ithome/rss"
            try:
                response = await client.get(probe_url)
                ok = response.status_code < 500 and bool((response.text or "").strip())
                any_ok = any_ok or ok
                results.append(
                    {
                        "base_url": target,
                        "probe_url": probe_url,
                        "ok": ok,
                        "status_code": response.status_code,
                        "bytes": len(response.content or b""),
                    }
                )
            except Exception as error:
                results.append(
                    {
                        "base_url": target,
                        "probe_url": probe_url,
                        "ok": False,
                        "error": type(error).__name__,
                    }
                )
    return {
        "success": any_ok,
        "message": "至少一个 RSSHub 实例可用" if any_ok else "所有 RSSHub 实例均不可用",
        "results": results,
    }


@router.get("/", response_model=dict)
async def get_config(db: AsyncSession = Depends(get_db)):
    config = await _safe_call("读取应用配置", config_service.get_config(db))
    return {"success": True, "config": config}


@router.post("/", response_model=dict)
async def save_config(request: ConfigRequest, db: AsyncSession = Depends(get_db)):
    config = await _safe_call(
        "保存应用配置",
        config_service.save_config(
            db=db,
            ai_provider=request.ai_provider,
            base_url=request.base_url,
            model=request.model,
            api_protocol=request.api_protocol,
            enable_auto_publish=request.enable_auto_publish,
            max_news_count=request.max_news_count,
        ),
    )
    return {"success": True, "message": "非敏感配置已保存", "config_id": config.id}


class TestApiRequest(_BrowserConfigModel):
    ai_provider: Optional[str] = None
    base_url: Optional[str] = Field(default=None, max_length=500)
    model: Optional[str] = Field(default=None, max_length=100)
    api_key: Optional[str] = Field(default=None, max_length=2000)
    api_protocol: Literal["auto", "chat_completions", "responses", "gemini"] = "auto"


@router.post("/test-api", response_model=dict)
async def test_api_connection(request: TestApiRequest | None = None, db: AsyncSession = Depends(get_db)):
    config = request or TestApiRequest()
    result = await _safe_call(
        "测试 AI 连接",
        config_service.test_api_connection(
            db,
            ai_provider=config.ai_provider,
            base_url=config.base_url,
            model=config.model,
            api_key=config.api_key,
            api_protocol=config.api_protocol,
        ),
    )
    return result


@router.post("/test-wechat", response_model=dict)
async def test_wechat_connection():
    return await _safe_call("测试微信连接", config_service.test_wechat_connection())

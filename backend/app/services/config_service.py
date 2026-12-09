"""Persist non-secret runtime preferences and report deployment-secret status."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_ai_provider_api_key, set_ai_provider_api_key, settings
from ..core.logger import logger
from ..models.ai_provider_config import AIProviderConfig, DEFAULT_AI_PROVIDERS
from ..models.config import AppConfig
from .ai_protocol import (
    is_auth_error,
    is_official_openai_endpoint,
    is_placeholder_api_key,
    normalize_openai_compatible_base_url,
    post_openai_chat_completion,
    sanitize_api_key,
    sanitize_model_id,
    should_use_responses_api,
    uses_max_completion_tokens,
)
from .runtime_credentials import runtime_credential_service


class ConfigService:
    """Configuration service for non-secret preferences and encrypted runtime credentials."""

    @staticmethod
    def _provider_protocol(config: AIProviderConfig | None) -> str:
        if config and config.extra_config:
            try:
                payload = json.loads(config.extra_config)
                protocol = payload.get("api_protocol") if isinstance(payload, dict) else None
                if protocol in {"auto", "chat_completions", "responses", "gemini"}:
                    return protocol
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        return "auto"

    @staticmethod
    def _extra_payload(config: AIProviderConfig | None) -> dict[str, Any]:
        if not config or not config.extra_config:
            return {}
        try:
            payload = json.loads(config.extra_config)
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _cached_models(config: AIProviderConfig | None) -> list[dict[str, str]]:
        raw = ConfigService._extra_payload(config).get("cached_models")
        if not isinstance(raw, list):
            return []
        models: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in raw:
            model_id = ""
            name = ""
            if isinstance(item, str):
                model_id = item.strip()
                name = model_id
            elif isinstance(item, dict):
                value = item.get("id") or item.get("name") or item.get("model")
                model_id = value.strip() if isinstance(value, str) else ""
                label = item.get("name") if isinstance(item.get("name"), str) else model_id
                name = label.strip() if isinstance(label, str) else model_id
            model_id = sanitize_model_id(model_id)
            if not model_id or model_id in seen:
                continue
            seen.add(model_id)
            models.append({"id": model_id, "name": model_id})
        return models

    async def cache_provider_models(
        self,
        db: AsyncSession,
        provider: str,
        models: list[dict[str, str]],
    ) -> None:
        result = await db.execute(
            select(AIProviderConfig).where(AIProviderConfig.provider == provider)
        )
        config = result.scalar_one_or_none()
        if config is None:
            return
        payload = self._extra_payload(config)
        payload["cached_models"] = models[:200]
        config.extra_config = json.dumps(payload, ensure_ascii=False)
        await db.commit()

    @staticmethod
    def _provider_payload(
        provider: str,
        default_info: dict[str, Any],
        config: AIProviderConfig | None = None,
    ) -> dict[str, Any]:
        return {
            "id": config.id if config else None,
            "provider": provider,
            "name": default_info["name"],
            "description": default_info["description"],
            "icon": default_info["icon"],
            "is_enabled": config.is_enabled if config else False,
            "configured": bool(get_ai_provider_api_key(provider)) and not is_placeholder_api_key(get_ai_provider_api_key(provider)),
            "base_url": config.base_url if config and config.base_url else default_info["base_url"],
            "model": sanitize_model_id(config.model if config and config.model else default_info["model"]),
            "api_protocol": ConfigService._provider_protocol(config),
            "is_default": config.is_default if config else False,
            "cached_models": ConfigService._cached_models(config),
        }

    async def get_all_provider_configs(self, db: AsyncSession) -> list[dict[str, Any]]:
        result = await db.execute(select(AIProviderConfig))
        by_provider = {config.provider: config for config in result.scalars().all()}
        return [
            self._provider_payload(provider, info, by_provider.get(provider))
            for provider, info in DEFAULT_AI_PROVIDERS.items()
        ]

    async def get_provider_config(self, db: AsyncSession, provider: str) -> dict[str, Any] | None:
        default_info = DEFAULT_AI_PROVIDERS.get(provider)
        if default_info is None:
            return None
        result = await db.execute(
            select(AIProviderConfig).where(AIProviderConfig.provider == provider)
        )
        return self._provider_payload(provider, default_info, result.scalar_one_or_none())

    async def save_provider_config(
        self,
        db: AsyncSession,
        provider: str,
        base_url: str | None = None,
        model: str | None = None,
        is_enabled: bool = True,
        is_default: bool = False,
        api_protocol: str = "auto",
    ) -> AIProviderConfig:
        if provider not in DEFAULT_AI_PROVIDERS:
            raise ValueError("不支持的 AI 提供商")

        result = await db.execute(
            select(AIProviderConfig).where(AIProviderConfig.provider == provider)
        )
        config = result.scalar_one_or_none()
        defaults = DEFAULT_AI_PROVIDERS[provider]
        if config is None:
            config = AIProviderConfig(provider=provider)
            db.add(config)

        config.base_url = normalize_openai_compatible_base_url(base_url or defaults["base_url"]) or defaults["base_url"]
        config.model = sanitize_model_id(model or defaults["model"]) or defaults["model"]
        config.is_enabled = is_enabled
        config.is_default = is_default
        normalized_protocol = api_protocol if api_protocol in {"auto", "chat_completions", "responses", "gemini"} else "auto"
        extra = self._extra_payload(config)
        extra["api_protocol"] = normalized_protocol
        config.extra_config = json.dumps(extra, ensure_ascii=False)

        if is_default:
            defaults_result = await db.execute(
                select(AIProviderConfig).where(AIProviderConfig.provider != provider)
            )
            for other in defaults_result.scalars().all():
                other.is_default = False

        await db.commit()
        await db.refresh(config)
        logger.info("AI 提供商元数据已保存: %s", provider)
        return config

    async def delete_provider_config(self, db: AsyncSession, provider: str) -> bool:
        result = await db.execute(
            select(AIProviderConfig).where(AIProviderConfig.provider == provider)
        )
        config = result.scalar_one_or_none()
        if config is None:
            return False
        await db.delete(config)
        await db.commit()
        logger.info("AI 提供商元数据已删除: %s", provider)
        return True

    async def get_configured_providers(self, db: AsyncSession) -> list[dict[str, Any]]:
        providers = await self.get_all_provider_configs(db)
        return sorted(
            providers,
            key=lambda item: (
                not item["configured"],
                not item["is_default"],
                item["provider"],
            ),
        )

    async def get_recommended_provider(self, db: AsyncSession) -> dict[str, Any] | None:
        providers = await self.get_configured_providers(db)
        return next((provider for provider in providers if provider["configured"]), None)

    async def get_enabled_providers(self, db: AsyncSession) -> list[dict[str, Any]]:
        return [
            provider
            for provider in await self.get_configured_providers(db)
            if provider["configured"] and provider["is_enabled"]
        ]

    async def activate_provider(self, db: AsyncSession, provider: str) -> dict[str, Any]:
        config = await self.save_provider_config(
            db,
            provider,
            is_enabled=True,
            is_default=True,
        )
        app_config = await self._latest_app_config(db)
        if app_config is None:
            app_config = AppConfig(
                ai_provider=provider,
                base_url=config.base_url,
                model=config.model,
                enable_auto_publish=False,
                max_news_count=20,
            )
            db.add(app_config)
        else:
            app_config.ai_provider = provider
            app_config.base_url = config.base_url
            app_config.model = config.model
        await db.commit()
        return await self.get_config(db)

    async def _latest_app_config(self, db: AsyncSession) -> AppConfig | None:
        result = await db.execute(select(AppConfig).order_by(AppConfig.id.desc()))
        return result.scalar_one_or_none()

    async def get_config(self, db: AsyncSession) -> dict[str, Any]:
        config = await self._latest_app_config(db)
        provider = config.ai_provider if config and config.ai_provider in DEFAULT_AI_PROVIDERS else "deepseek"
        provider_config = await self.get_provider_config(db, provider)
        return {
            "id": config.id if config else None,
            "ai_provider": provider,
            "base_url": config.base_url if config else DEFAULT_AI_PROVIDERS[provider]["base_url"],
            "model": sanitize_model_id(config.model if config else DEFAULT_AI_PROVIDERS[provider]["model"]),
            "api_protocol": provider_config["api_protocol"] if provider_config else "auto",
            "enable_auto_publish": config.enable_auto_publish if config else False,
            "max_news_count": config.max_news_count if config else 20,
            "ai_configured": bool(get_ai_provider_api_key(provider)) and not is_placeholder_api_key(get_ai_provider_api_key(provider)),
            "wechat_configured": bool(settings.WECHAT_APP_ID and settings.WECHAT_APP_SECRET),
        }

    async def save_config(
        self,
        db: AsyncSession,
        ai_provider: str,
        base_url: str,
        model: str,
        api_protocol: str,
        enable_auto_publish: bool,
        max_news_count: int,
    ) -> AppConfig:
        if ai_provider not in DEFAULT_AI_PROVIDERS:
            raise ValueError("不支持的 AI 提供商")
        config = await self._latest_app_config(db)
        if config is None:
            config = AppConfig()
            db.add(config)
        config.ai_provider = ai_provider
        config.base_url = normalize_openai_compatible_base_url(base_url) or base_url
        config.model = sanitize_model_id(model) or model
        if enable_auto_publish:
            raise ValueError("系统不支持自动正式发布")
        config.enable_auto_publish = False
        config.max_news_count = max_news_count
        await db.commit()
        await db.refresh(config)
        await self.save_provider_config(
            db,
            ai_provider,
            base_url=base_url,
            model=model,
            is_enabled=True,
            is_default=True,
            api_protocol=api_protocol,
        )
        logger.info("应用非敏感配置已保存: %s", config.id)
        return config

    async def test_provider_connection(self, db: AsyncSession, provider: str) -> dict[str, Any]:
        config = await self.get_provider_config(db, provider)
        if config is None:
            return {"success": False, "message": "不支持的 AI 提供商"}
        api_key = get_ai_provider_api_key(provider)
        if not api_key:
            return {"success": False, "message": "该提供商尚未在部署机密中配置"}
        return await self._test_api_connection(
            api_key=api_key,
            base_url=config["base_url"],
            model=config["model"],
            api_protocol=config["api_protocol"],
        )

    async def test_api_connection(
        self,
        db: AsyncSession,
        ai_provider: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        api_protocol: str = "auto",
    ) -> dict[str, Any]:
        config = await self.get_config(db)
        provider = (ai_provider or config["ai_provider"] or "deepseek").strip()
        defaults = DEFAULT_AI_PROVIDERS.get(provider) or DEFAULT_AI_PROVIDERS["deepseek"]
        resolved_base_url = normalize_openai_compatible_base_url(
            base_url or config["base_url"] or defaults["base_url"]
        )
        resolved_model = sanitize_model_id(model or config["model"] or defaults["model"]) or defaults["model"]
        resolved_api_key = sanitize_api_key(api_key) or await runtime_credential_service.resolve_ai_provider_api_key(db, provider)

        if not resolved_api_key:
            return {"success": False, "message": "请先填写 API Key，或在部署环境中配置对应提供商的密钥"}
        if not resolved_base_url.startswith(("http://", "https://")):
            return {"success": False, "message": "Base URL 无效，请检查输入"}

        result = await self._test_api_connection(
            api_key=resolved_api_key,
            base_url=resolved_base_url,
            model=resolved_model,
            api_protocol=api_protocol,
        )
        if result.get("success") is True:
            if api_key and api_key.strip():
                await runtime_credential_service.save(
                    db,
                    f"ai_provider:{provider}",
                    {"api_key": resolved_api_key},
                )
                set_ai_provider_api_key(provider, resolved_api_key)
                result["credential_saved"] = True

            await self.save_config(
                db,
                ai_provider=provider,
                base_url=resolved_base_url,
                model=resolved_model,
                api_protocol=api_protocol,
                enable_auto_publish=False,
                max_news_count=config["max_news_count"],
            )
            from .unified_ai_service import unified_ai_service

            await unified_ai_service.reload_configs()
            result["configuration_saved"] = True
        return result

    @staticmethod
    def _looks_like_gemini_endpoint(base_url: str, model: str) -> bool:
        value = f"{base_url} {model}".lower()
        return "gemini" in value or model.strip().startswith("models/")

    @staticmethod
    def _gemini_model_path(model: str) -> str:
        normalized = model.strip().lstrip("/")
        return normalized if normalized.startswith("models/") else f"models/{normalized}"

    async def _test_gemini_connection(self, http_client: Any, api_key: str, base_url: str, model: str) -> None:
        response = await http_client.post(
            f"{base_url.rstrip('/')}/{self._gemini_model_path(model)}:generateContent",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "x-goog-api-key": api_key,
            },
            json={
                "contents": [{"role": "user", "parts": [{"text": "Hello"}]}],
                "generationConfig": {"maxOutputTokens": 10},
            },
        )
        response.raise_for_status()

    @staticmethod
    def _connection_error_message(error: Exception) -> str:
        status_code = getattr(error, "status_code", None)
        if status_code is None:
            response = getattr(error, "response", None)
            status_code = getattr(response, "status_code", None)
        hints = {
            400: "模型或请求参数不兼容",
            401: "令牌无效。请确认设置页 Key 与其他平台一致，Base URL 形如 https://host/v1，协议为 Chat Completions",
            403: "API Key 没有访问该模型的权限",
            404: "Base URL、接口路径或模型路由不存在",
            429: "额度不足或请求频率受限",
        }
        if status_code:
            hint = hints.get(status_code, "服务商拒绝了请求")
            return f"AI 连接测试失败（HTTP {status_code}）：{hint}"
        return "AI 连接测试失败，请检查当前页面配置、API Key 与网络"

    async def _test_chat_connection(self, client: Any, model: str, base_url: str = "") -> None:
        model = sanitize_model_id(model) or model
        completion_options = (
            {"max_completion_tokens": 10}
            if uses_max_completion_tokens(base_url, model)
            else {"max_tokens": 10}
        )
        await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "Hello"}],
            **completion_options,
        )

    async def _test_responses_connection(self, client: Any, model: str) -> None:
        await client.responses.create(
            model=sanitize_model_id(model) or model,
            input="Hello",
            max_output_tokens=10,
        )

    async def _test_api_connection(
        self,
        api_key: str,
        base_url: str,
        model: str,
        api_protocol: str = "auto",
    ) -> dict[str, Any]:
        try:
            import httpx
            from openai import AsyncOpenAI

            protocol = api_protocol if api_protocol in {"auto", "chat_completions", "responses", "gemini"} else "auto"
            model = sanitize_model_id(model) or model
            api_key = sanitize_api_key(api_key)
            base_url = normalize_openai_compatible_base_url(base_url) or base_url
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, connect=15.0, read=60.0, write=30.0),
                follow_redirects=False,
                trust_env=False,
            ) as http_client:
                if protocol == "gemini":
                    await self._test_gemini_connection(http_client, api_key, base_url, model)
                elif (
                    protocol != "responses"
                    and not is_official_openai_endpoint(base_url)
                    and not self._looks_like_gemini_endpoint(base_url, model)
                ):
                    await post_openai_chat_completion(
                        http_client,
                        api_key=api_key,
                        base_url=base_url,
                        model=model,
                        messages=[{"role": "user", "content": "Hello"}],
                        temperature=0.7,
                        max_tokens=10,
                    )
                else:
                    try:
                        async with AsyncOpenAI(
                            api_key=api_key,
                            base_url=base_url,
                            organization=None,
                            project=None,
                            http_client=http_client,
                        ) as client:
                            if protocol == "chat_completions":
                                await self._test_chat_connection(client, model, base_url)
                            elif protocol == "responses":
                                await self._test_responses_connection(client, model)
                            else:
                                try:
                                    await self._test_chat_connection(client, model, base_url)
                                except Exception as chat_error:
                                    if is_auth_error(chat_error) or not should_use_responses_api(protocol, base_url, model):
                                        raise
                                    logger.info(
                                        "Chat Completions 连接测试失败，尝试 Responses API: %s",
                                        type(chat_error).__name__,
                                    )
                                    await self._test_responses_connection(client, model)
                    except Exception as openai_error:
                        if protocol != "auto" or not self._looks_like_gemini_endpoint(base_url, model):
                            raise
                        logger.info("OpenAI 兼容连接测试失败，尝试 Gemini 原生连接测试: %s", type(openai_error).__name__)
                        await self._test_gemini_connection(http_client, api_key, base_url, model)
            return {"success": True, "message": "AI 连接测试成功", "model": model, "api_protocol": protocol}
        except Exception as error:
            logger.warning("AI 连接测试失败 type=%s", type(error).__name__)
            return {"success": False, "message": self._connection_error_message(error)}

    async def test_wechat_connection(self) -> dict[str, Any]:
        if not settings.WECHAT_APP_ID or not settings.WECHAT_APP_SECRET:
            return {"success": False, "message": "微信凭据尚未在部署机密中配置"}
        try:
            from .wechat_service import wechat_service

            await wechat_service.get_access_token(
                settings.WECHAT_APP_ID,
                settings.WECHAT_APP_SECRET,
            )
            return {"success": True, "message": "微信连接测试成功"}
        except ValueError as error:
            error_code = str(error)
            if error_code.startswith("wechat_access_token_rejected:"):
                errcode = error_code.split(":", 1)[1]
                if errcode == "40013":
                    message = "微信连接测试失败：AppID 无效，请检查 WECHAT_APP_ID"
                elif errcode == "40001":
                    message = "微信连接测试失败：AppSecret 无效，请检查 WECHAT_APP_SECRET"
                elif errcode == "40164":
                    message = "微信连接测试失败：IP 白名单不匹配，请检查微信平台白名单"
                else:
                    message = f"微信连接测试失败：微信接口拒绝请求（errcode={errcode}）"
                logger.warning("微信连接测试失败 errcode=%s", errcode)
                return {"success": False, "message": message}
            logger.warning("微信连接测试失败")
            return {"success": False, "message": "微信连接测试失败，请检查部署机密与网络配置"}
        except Exception:
            logger.warning("微信连接测试失败")
            return {"success": False, "message": "微信连接测试失败，请检查部署机密与网络配置"}


config_service = ConfigService()

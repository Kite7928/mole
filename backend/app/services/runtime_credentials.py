"""Encrypted persistence for runtime credentials entered through the admin UI."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_ai_provider_api_key, get_ai_provider_names, set_ai_provider_api_key, settings
from ..models.runtime_credential import RuntimeCredential
from .ai_protocol import is_placeholder_api_key, sanitize_api_key


class RuntimeCredentialService:
    _CONTEXT = b"guwen-runtime-credentials-v1"

    @classmethod
    def _fernet(cls) -> Fernet:
        secret = settings.CREDENTIAL_ENCRYPTION_SECRET or settings.ADMIN_SESSION_SECRET
        if not secret:
            raise RuntimeError("缺少 CREDENTIAL_ENCRYPTION_SECRET 或 ADMIN_SESSION_SECRET")
        digest = hashlib.sha256(cls._CONTEXT + secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    @classmethod
    def _encrypt(cls, payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return cls._fernet().encrypt(raw).decode("ascii")

    @classmethod
    def _decrypt(cls, value: str) -> dict[str, Any]:
        try:
            payload = json.loads(cls._fernet().decrypt(value.encode("ascii")).decode("utf-8"))
        except (InvalidToken, ValueError, TypeError, json.JSONDecodeError) as error:
            raise RuntimeError("运行时凭据无法解密，请检查凭据加密密钥") from error
        if not isinstance(payload, dict):
            raise RuntimeError("运行时凭据格式无效")
        return payload

    async def get(self, db: AsyncSession, scope: str) -> dict[str, Any]:
        result = await db.execute(select(RuntimeCredential).where(RuntimeCredential.scope == scope))
        record = result.scalar_one_or_none()
        if record is None:
            return {}
        return self._decrypt(record.encrypted_payload)

    async def save(self, db: AsyncSession, scope: str, payload: dict[str, Any]) -> None:
        encrypted = self._encrypt(payload)
        result = await db.execute(select(RuntimeCredential).where(RuntimeCredential.scope == scope))
        record = result.scalar_one_or_none()
        if record is None:
            db.add(RuntimeCredential(scope=scope, encrypted_payload=encrypted))
        else:
            record.encrypted_payload = encrypted
        await db.commit()

    async def delete(self, db: AsyncSession, scope: str) -> None:
        result = await db.execute(select(RuntimeCredential).where(RuntimeCredential.scope == scope))
        record = result.scalar_one_or_none()
        if record is not None:
            await db.delete(record)
            await db.commit()

    async def hydrate_settings(self, db: AsyncSession) -> None:
        """Load encrypted values into process memory for existing runtime services."""
        wechat = await self.get(db, "wechat")
        if wechat.get("app_id"):
            settings.WECHAT_APP_ID = str(wechat["app_id"])
        if wechat.get("app_secret"):
            settings.WECHAT_APP_SECRET = str(wechat["app_secret"])
        if "draft_writes_enabled" in wechat:
            settings.WECHAT_DRAFT_WRITES_ENABLED = bool(wechat["draft_writes_enabled"])

        for provider in get_ai_provider_names():
            payload = await self.get(db, f"ai_provider:{provider}")
            api_key = sanitize_api_key(payload.get("api_key"))
            if api_key:
                set_ai_provider_api_key(provider, api_key)

        provider_keys = {
            "tongyi_wanxiang": ("COGVIEW_API_KEY", "TONGYI_WANXIANG_API_KEY"),
            "pexels": ("PEXELS_API_KEY",),
            "leonardo": ("LEONARDO_API_KEY",),
            "stable_diffusion": ("STABLE_DIFFUSION_API_KEY",),
        }
        for provider_type, setting_names in provider_keys.items():
            payload = await self.get(db, f"image_provider:{provider_type}")
            api_key = payload.get("api_key")
            if api_key:
                for setting_name in setting_names:
                    setattr(settings, setting_name, str(api_key))

        rsshub = await self.get(db, "rsshub")
        base_url = str(rsshub.get("base_url") or "").strip().rstrip("/")
        if base_url:
            settings.RSSHUB_BASE_URL = base_url
        raw_fallbacks = rsshub.get("fallback_urls")
        if isinstance(raw_fallbacks, list):
            settings.RSSHUB_FALLBACK_URLS = [
                str(item).strip().rstrip("/")
                for item in raw_fallbacks
                if str(item).strip()
            ]
        elif isinstance(raw_fallbacks, str) and raw_fallbacks.strip():
            settings.RSSHUB_FALLBACK_URLS = [
                item.strip().rstrip("/")
                for item in raw_fallbacks.split(",")
                if item.strip()
            ]

    async def resolve_ai_provider_api_key(self, db: AsyncSession, provider: str) -> str:
        """Prefer the encrypted settings-page key over a stale process env value."""
        provider_id = (provider or "").strip().lower()
        stored_key = ""
        try:
            payload = await self.get(db, f"ai_provider:{provider_id}")
            stored_key = sanitize_api_key(payload.get("api_key") if isinstance(payload, dict) else None)
        except Exception:
            stored_key = ""
        memory_key = sanitize_api_key(get_ai_provider_api_key(provider_id))
        if stored_key and not is_placeholder_api_key(stored_key):
            if stored_key != memory_key:
                set_ai_provider_api_key(provider_id, stored_key)
            return stored_key
        if memory_key and not is_placeholder_api_key(memory_key):
            return memory_key
        return ""


runtime_credential_service = RuntimeCredentialService()

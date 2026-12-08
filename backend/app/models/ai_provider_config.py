"""AI provider metadata. Runtime credentials are environment-only."""

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from ..core.config import get_ai_provider_api_key
from ..core.database import Base


class AIProviderConfig(Base):
    __tablename__ = "ai_provider_configs"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(50), unique=True, index=True, nullable=False)
    is_enabled = Column(Boolean, default=True)
    base_url = Column(String(500), nullable=True)
    model = Column(String(100), nullable=True)
    extra_config = Column(Text, nullable=True)
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    @property
    def api_key(self) -> str | None:
        """Compatibility accessor; no credential is persisted in this table."""
        return get_ai_provider_api_key(self.provider)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "is_enabled": self.is_enabled,
            "configured": bool(self.api_key),
            "base_url": self.base_url,
            "model": self.model,
            "is_default": self.is_default,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


DEFAULT_AI_PROVIDERS = {
    "openai": {"name": "OpenAI 兼容", "base_url": "https://api.openai.com/v1", "model": "gpt-5-nano", "description": "OpenAI 兼容协议（官方或三方中转，模型名按渠道填写）", "icon": "🤖"},
    "deepseek": {"name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "description": "DeepSeek 模型", "icon": "🐋"},
    "claude": {"name": "Claude", "base_url": "https://api.anthropic.com/v1", "model": "claude-3-opus-20240229", "description": "Anthropic 模型", "icon": "🧠"},
    "gemini": {"name": "Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-pro", "description": "Google 模型", "icon": "💎"},
    "qwen": {"name": "通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-max", "description": "阿里云模型", "icon": "🌐"},
    "moonshot": {"name": "Moonshot", "base_url": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k", "description": "月之暗面模型", "icon": "🌙"},
    "zhipu": {"name": "智谱 AI", "base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash", "description": "智谱模型", "icon": "🔮"},
    "stepfun": {"name": "阶跃星辰", "base_url": "https://api.stepfun.com/v1", "model": "step-2-mini", "description": "阶跃星辰 Step 模型", "icon": "🌌"},
}

"""Application metadata persisted without runtime credentials."""

from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.sql import func

from ..core.config import get_ai_provider_api_key, settings
from ..core.database import Base


class AppConfig(Base):
    """Non-secret application preferences only."""

    __tablename__ = "app_config"

    id = Column(Integer, primary_key=True, index=True)
    ai_provider = Column(String(50), default="deepseek")
    base_url = Column(String(500), default="https://api.deepseek.com/v1")
    model = Column(String(100), default="deepseek-chat")
    enable_auto_publish = Column(Boolean, default=False)
    max_news_count = Column(Integer, default=20)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    @property
    def api_key(self) -> str | None:
        """Compatibility accessor: always resolves from deployment environment."""
        return get_ai_provider_api_key(self.ai_provider)

    @property
    def wechat_app_id(self) -> str | None:
        return settings.WECHAT_APP_ID

    @property
    def wechat_app_secret(self) -> str | None:
        return settings.WECHAT_APP_SECRET

    def __repr__(self) -> str:
        return f"<AppConfig(id={self.id}, ai_provider={self.ai_provider})>"

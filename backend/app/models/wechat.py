from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.sql import func

from ..core.database import Base


class WeChatConfig(Base):
    """仅保留非敏感的旧微信公众号元数据；运行时凭据来自部署环境。"""

    __tablename__ = "wechat_config"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False, default="我的公众号")
    app_id = Column(String(100), unique=True, nullable=False, index=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    last_sync_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<WeChatConfig(id={self.id}, name='{self.name}', app_id='{self.app_id}')>"

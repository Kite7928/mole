"""商业化评分策略配置模型。"""

from sqlalchemy import Column, Integer, Float, Boolean, DateTime
from sqlalchemy.sql import func

from ..core.database import Base


class CommercialScorePolicy(Base):
    """ClickScore + ValueScore 阈值策略。"""

    __tablename__ = "commercial_score_policies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    click_weight = Column(Float, default=0.35, nullable=False)
    value_weight = Column(Float, default=0.65, nullable=False)
    click_threshold = Column(Float, default=80.0, nullable=False)
    value_threshold = Column(Float, default=85.0, nullable=False)
    total_threshold = Column(Float, default=84.0, nullable=False)
    auto_rewrite_title = Column(Boolean, default=True, nullable=False)
    auto_rewrite_content = Column(Boolean, default=True, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "click_weight": self.click_weight,
            "value_weight": self.value_weight,
            "click_threshold": self.click_threshold,
            "value_threshold": self.value_threshold,
            "total_threshold": self.total_threshold,
            "auto_rewrite_title": self.auto_rewrite_title,
            "auto_rewrite_content": self.auto_rewrite_content,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


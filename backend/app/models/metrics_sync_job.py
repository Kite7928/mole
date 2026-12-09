"""商业化指标回流任务模型。"""

from datetime import datetime
from enum import Enum
import json

from sqlalchemy import Column, Integer, String, Text, DateTime, Enum as SQLEnum

from ..core.database import Base


class MetricsSyncStatus(str, Enum):
    """回流任务状态。"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class MetricsSyncJob(Base):
    """外部指标同步任务记录。"""

    __tablename__ = "metrics_sync_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    source = Column(String(100), nullable=False, default="external_api")
    status = Column(SQLEnum(MetricsSyncStatus), default=MetricsSyncStatus.PENDING, nullable=False)
    request_payload = Column(Text, nullable=True)
    result_payload = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "status": self.status.value if self.status else None,
            "request_payload": json.loads(self.request_payload) if self.request_payload else None,
            "result_payload": json.loads(self.result_payload) if self.result_payload else None,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


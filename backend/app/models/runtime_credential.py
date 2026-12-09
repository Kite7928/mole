from sqlalchemy import Column, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.sql import func

from ..core.database import Base


class RuntimeCredential(Base):
    """Encrypted runtime credentials; plaintext is never returned by APIs."""

    __tablename__ = "runtime_credentials"
    __table_args__ = (UniqueConstraint("scope", name="uq_runtime_credentials_scope"),)

    id = Column(Integer, primary_key=True, index=True)
    scope = Column(String(120), nullable=False, index=True)
    encrypted_payload = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

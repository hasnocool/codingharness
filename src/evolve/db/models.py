"""Initial persistent metadata model. Filename: models.py."""

from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from evolve.db.base import Base


class RuntimeMetadata(Base):
    """Small key/value table for runtime-owned metadata."""

    __tablename__ = "runtime_metadata"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

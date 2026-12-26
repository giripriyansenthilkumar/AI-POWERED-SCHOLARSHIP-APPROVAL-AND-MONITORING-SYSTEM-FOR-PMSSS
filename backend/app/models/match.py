from datetime import datetime
import enum
from typing import TYPE_CHECKING, Any, Optional
import uuid

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.application import Application


class MatchStatus(str, enum.Enum):
    """Cross-source field comparison classification."""

    MATCH = "MATCH"
    REVIEW = "REVIEW"
    MISMATCH = "MISMATCH"


class Match(Base):
    """Cross-check result comparing a field across form data and documents."""

    __tablename__ = "matches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    source_a: Mapped[str] = mapped_column(String(100), nullable=False)
    source_b: Mapped[str] = mapped_column(String(100), nullable=False)
    value_a: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    value_b: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    match_score: Mapped[float] = mapped_column(Float, nullable=False)
    match_methods: Mapped[Optional[dict[str, Any] | list[Any]]] = mapped_column(
        JSONB, nullable=True
    )
    status: Mapped[MatchStatus] = mapped_column(
        Enum(
            MatchStatus,
            name="match_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        index=True,
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    application: Mapped["Application"] = relationship(
        "Application", back_populates="matches"
    )

from datetime import datetime
import enum
from typing import TYPE_CHECKING, Any, Optional
import uuid

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.audit_log import AuditLog
    from app.models.decision import Decision
    from app.models.document import Document
    from app.models.flag import Flag
    from app.models.fraud_link import FraudLink
    from app.models.match import Match
    from app.models.user import User


class ApplicationStatus(str, enum.Enum):
    """Lifecycle states of a loan application."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PROCESSING = "PROCESSING"
    AUTO_VERIFIED = "AUTO_VERIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CORRECTION_REQUESTED = "CORRECTION_REQUESTED"


class Application(Base):
    """Loan application submitted by an applicant for document verification."""

    __tablename__ = "applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    applicant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    application_number: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    loan_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="education", server_default="education"
    )
    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(
            ApplicationStatus,
            name="application_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=ApplicationStatus.DRAFT,
        server_default=ApplicationStatus.DRAFT.value,
        index=True,
    )
    form_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    risk_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    assigned_officer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    applicant: Mapped["User"] = relationship(
        "User",
        foreign_keys=[applicant_id],
        back_populates="applications",
    )
    assigned_officer: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[assigned_officer_id],
        back_populates="assigned_applications",
    )
    documents: Mapped[list["Document"]] = relationship(
        "Document",
        back_populates="application",
        cascade="all, delete-orphan",
    )
    matches: Mapped[list["Match"]] = relationship(
        "Match",
        back_populates="application",
        cascade="all, delete-orphan",
    )
    flags: Mapped[list["Flag"]] = relationship(
        "Flag",
        back_populates="application",
        cascade="all, delete-orphan",
    )
    decisions: Mapped[list["Decision"]] = relationship(
        "Decision",
        back_populates="application",
        cascade="all, delete-orphan",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="application",
    )
    fraud_links_a: Mapped[list["FraudLink"]] = relationship(
        "FraudLink",
        foreign_keys="FraudLink.application_a",
        back_populates="app_a",
        cascade="all, delete-orphan",
    )
    fraud_links_b: Mapped[list["FraudLink"]] = relationship(
        "FraudLink",
        foreign_keys="FraudLink.application_b",
        back_populates="app_b",
        cascade="all, delete-orphan",
    )

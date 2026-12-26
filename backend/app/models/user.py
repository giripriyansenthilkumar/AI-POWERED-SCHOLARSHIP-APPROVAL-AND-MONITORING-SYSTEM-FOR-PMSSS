from datetime import datetime
import enum
from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import Boolean, DateTime, Enum, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.audit_log import AuditLog
    from app.models.decision import Decision
    from app.models.flag import Flag
    from app.models.threshold import Threshold


class UserRole(str, enum.Enum):
    """User authorization roles in the approval portal."""

    APPLICANT = "applicant"
    OFFICER = "officer"
    ADMIN = "admin"


class User(Base):
    """Registered portal user (applicant, loan officer, or administrator)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    phone: Mapped[Optional[str]] = mapped_column(
        String(20), unique=True, index=True, nullable=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            name="user_role",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=UserRole.APPLICANT,
        server_default=UserRole.APPLICANT.value,
        index=True,
    )
    language_pref: Mapped[str] = mapped_column(
        String(10), nullable=False, default="en", server_default="en"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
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

    applications: Mapped[list["Application"]] = relationship(
        "Application",
        foreign_keys="Application.applicant_id",
        back_populates="applicant",
    )
    assigned_applications: Mapped[list["Application"]] = relationship(
        "Application",
        foreign_keys="Application.assigned_officer_id",
        back_populates="assigned_officer",
    )
    resolved_flags: Mapped[list["Flag"]] = relationship(
        "Flag",
        foreign_keys="Flag.resolved_by",
        back_populates="resolver",
    )
    decisions: Mapped[list["Decision"]] = relationship(
        "Decision",
        foreign_keys="Decision.decided_by",
        back_populates="decider",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        foreign_keys="AuditLog.user_id",
        back_populates="user",
    )
    updated_thresholds: Mapped[list["Threshold"]] = relationship(
        "Threshold",
        foreign_keys="Threshold.updated_by",
        back_populates="updater",
    )

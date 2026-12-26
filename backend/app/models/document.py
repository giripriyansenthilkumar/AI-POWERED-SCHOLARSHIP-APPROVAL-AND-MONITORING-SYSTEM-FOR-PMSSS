from datetime import datetime
import enum
from typing import TYPE_CHECKING, Any, Optional
import uuid

from sqlalchemy import BigInteger, DateTime, Enum, Float, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.embedding import Embedding
    from app.models.extraction import Extraction
    from app.models.flag import Flag
    from app.models.similarity_score import SimilarityScore
    from app.models.tamper_result import TamperResult
    from app.models.validation import Validation


class DocumentStatus(str, enum.Enum):
    """Processing and verification states for an uploaded document."""

    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    VERIFIED = "VERIFIED"
    FLAGGED = "FLAGGED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class Document(Base):
    """Uploaded identity, academic, or income document linked to an application."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_type: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, index=True
    )
    classification_confidence: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    phash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    ocr_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    quality_scores: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True
    )
    preprocessing_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="PENDING", server_default="PENDING"
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(
            DocumentStatus,
            name="document_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=DocumentStatus.UPLOADED,
        server_default=DocumentStatus.UPLOADED.value,
        index=True,
    )
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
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

    application: Mapped["Application"] = relationship(
        "Application", back_populates="documents"
    )
    extractions: Mapped[list["Extraction"]] = relationship(
        "Extraction",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    validations: Mapped[list["Validation"]] = relationship(
        "Validation",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    flags: Mapped[list["Flag"]] = relationship(
        "Flag",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    embeddings: Mapped[list["Embedding"]] = relationship(
        "Embedding",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    similarity_scores: Mapped[list["SimilarityScore"]] = relationship(
        "SimilarityScore",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    tamper_results: Mapped[list["TamperResult"]] = relationship(
        "TamperResult",
        back_populates="document",
        cascade="all, delete-orphan",
    )

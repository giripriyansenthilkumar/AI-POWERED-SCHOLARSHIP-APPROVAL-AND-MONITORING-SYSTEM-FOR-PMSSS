from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from app.models.document import DocumentStatus
from app.models.validation import ValidationStatus
from app.schemas.common import PaginatedResponse
from app.schemas.extraction import ExtractionResponse
from app.schemas.flag import FlagResponse


class ValidationSummaryResponse(BaseModel):
    """Rule-based validation check result attached to a document."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    rule_name: str
    field_name: Optional[str] = None
    status: ValidationStatus
    reason: Optional[str] = None
    details: Optional[dict[str, Any]] = None
    created_at: datetime


class TamperResultResponse(BaseModel):
    """Forensic tamper detection check result attached to a document."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    check_type: str
    score: float
    is_flagged: bool
    details: Optional[dict[str, Any]] = None
    created_at: datetime


class SimilarityScoreResponse(BaseModel):
    """Similarity comparison score attached to a document."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    comparison_type: str
    compared_with: UUID
    score: float
    method: str
    details: Optional[dict[str, Any]] = None
    created_at: datetime


class DocumentResponse(BaseModel):
    """Uploaded document summary returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    application_id: UUID
    document_type: Optional[str] = None
    classification_confidence: Optional[float] = None
    original_filename: str
    mime_type: str
    file_size_bytes: int
    storage_path: str
    sha256_hash: str
    phash: Optional[str] = None
    ocr_confidence: Optional[float] = None
    quality_scores: Optional[dict[str, Any]] = None
    preprocessing_status: str
    status: DocumentStatus
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentResponse):
    """Detailed document view including extractions, validations, flags, and forensics."""

    extractions: list[ExtractionResponse] = Field(default_factory=list)
    validations: list[ValidationSummaryResponse] = Field(default_factory=list)
    flags: list[FlagResponse] = Field(default_factory=list)
    tamper_results: list[TamperResultResponse] = Field(default_factory=list)
    similarity_scores: list[SimilarityScoreResponse] = Field(default_factory=list)
    download_url: Optional[str] = None


class DocumentListResponse(PaginatedResponse[DocumentResponse]):
    """Paginated list of documents."""

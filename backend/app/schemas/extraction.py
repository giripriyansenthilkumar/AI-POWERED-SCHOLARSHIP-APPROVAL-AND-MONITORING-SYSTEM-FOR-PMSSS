from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ExtractionResponse(BaseModel):
    """Extracted document field representation returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    field_name: str
    raw_value: Optional[str] = None
    normalized_value: Optional[str] = None
    confidence: Optional[float] = None
    extraction_method: str
    bbox: Optional[dict[str, Any] | list[Any]] = None
    alternatives: Optional[list[Any] | dict[str, Any]] = None
    model_version_id: Optional[UUID] = None
    raw_extraction: Optional[dict[str, Any]] = None
    created_at: datetime

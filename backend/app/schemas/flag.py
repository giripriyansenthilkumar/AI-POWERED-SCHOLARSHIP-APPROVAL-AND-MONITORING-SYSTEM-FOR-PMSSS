from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.flag import FlagSeverity, FlagStatus


class FlagResponse(BaseModel):
    """Verification or anomaly flag representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    document_id: Optional[UUID] = None
    flag_type: str
    severity: FlagSeverity
    field_name: Optional[str] = None
    title: str
    description: str
    evidence: Optional[dict[str, Any]] = None
    status: FlagStatus
    resolved_by: Optional[UUID] = None
    resolution_note: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None


class FlagOverride(BaseModel):
    """Request payload for an officer to resolve or override a flag."""

    status: FlagStatus = Field(default=FlagStatus.OVERRIDDEN)
    resolution_note: str = Field(..., min_length=3, max_length=2000)

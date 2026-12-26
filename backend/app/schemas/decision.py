from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.decision import DecisionOutcome


class DecisionResponse(BaseModel):
    """Decision record returned by application review and decision endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    decision_type: str
    decision: DecisionOutcome
    risk_score: Optional[float] = None
    reason_codes: Optional[list[str] | dict[str, Any]] = None
    explanation: Optional[str] = None
    decided_by: Optional[UUID] = None
    created_at: datetime


class ApproveRequest(BaseModel):
    """Request payload for an officer approving an application."""

    explanation: Optional[str] = Field(default=None, max_length=2000)
    reason_codes: list[str] = Field(default_factory=list)
    override_open_flags: bool = False
    override_note: Optional[str] = Field(default=None, max_length=2000)


class RejectRequest(BaseModel):
    """Request payload for an officer rejecting an application with mandatory reasons."""

    reason_codes: list[str] = Field(..., min_length=1)
    explanation: str = Field(..., min_length=5, max_length=2000)


class CorrectionRequest(BaseModel):
    """Request payload asking the applicant to re-upload or correct specific fields."""

    fields_to_correct: list[str] = Field(..., min_length=1)
    document_ids: list[UUID] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    explanation: str = Field(..., min_length=5, max_length=2000)

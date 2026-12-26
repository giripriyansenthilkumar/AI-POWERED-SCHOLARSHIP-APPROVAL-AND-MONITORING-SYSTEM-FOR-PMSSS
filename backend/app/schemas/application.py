from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.application import ApplicationStatus
from app.schemas.common import PaginatedResponse


class ApplicationCreate(BaseModel):
    """Schema for creating a new loan application in DRAFT status."""

    loan_type: str = Field(default="education", min_length=1, max_length=50)
    form_data: dict[str, Any] = Field(default_factory=dict)


class ApplicationUpdate(BaseModel):
    """Schema for updating an existing application's details or form fields."""

    loan_type: Optional[str] = Field(default=None, min_length=1, max_length=50)
    form_data: Optional[dict[str, Any]] = None


class ApplicationSubmit(BaseModel):
    """Schema for submitting an application into the automated verification pipeline."""

    confirm_accuracy: bool = Field(
        default=True,
        description="Applicant confirmation that submitted form data and documents are accurate.",
    )
    form_data: Optional[dict[str, Any]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)


class ApplicationResponse(BaseModel):
    """Loan application representation returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    applicant_id: UUID
    application_number: str
    loan_type: str
    status: ApplicationStatus
    form_data: dict[str, Any]
    risk_score: Optional[float] = None
    assigned_officer_id: Optional[UUID] = None
    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class ApplicationListResponse(PaginatedResponse[ApplicationResponse]):
    """Paginated list of loan applications."""

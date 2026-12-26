from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.user import UserRole


class ThresholdResponse(BaseModel):
    """Configurable verification threshold representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    value: float
    description: Optional[str] = None
    updated_by: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime


class ThresholdUpdate(BaseModel):
    """Request payload to update a verification threshold value."""

    value: float
    description: Optional[str] = Field(default=None, max_length=1000)


class UserUpdateAdmin(BaseModel):
    """Administrative payload to update a user's profile, role, or activation state."""

    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=20)
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    language_pref: Optional[str] = Field(default=None, min_length=2, max_length=10)


class ModelVersionResponse(BaseModel):
    """ML model registry version representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model_name: str
    version: str
    mlflow_run_id: Optional[str] = None
    metrics: Optional[dict[str, Any]] = None
    is_active: bool
    promoted_at: Optional[datetime] = None
    created_at: datetime


class AnalyticsResponse(BaseModel):
    """Operational and pipeline verification metrics summary."""

    total_applications: int = 0
    applications_by_status: dict[str, int] = Field(default_factory=dict)
    auto_verified_rate: float = 0.0
    needs_review_rate: float = 0.0
    rejection_rate: float = 0.0
    average_risk_score: Optional[float] = None
    average_processing_seconds: Optional[float] = None
    total_documents: int = 0
    open_flags_count: int = 0
    flags_by_severity: dict[str, int] = Field(default_factory=dict)
    fraud_clusters_count: int = 0
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None

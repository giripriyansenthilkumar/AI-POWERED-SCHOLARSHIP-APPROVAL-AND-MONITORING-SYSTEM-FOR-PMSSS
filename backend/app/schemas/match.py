from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.match import MatchStatus


class MatchResponse(BaseModel):
    """Cross-source field comparison result representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    field_name: str
    source_a: str
    source_b: str
    value_a: Optional[str] = None
    value_b: Optional[str] = None
    match_score: float
    match_methods: Optional[dict[str, Any] | list[Any]] = None
    status: MatchStatus
    reason: Optional[str] = None
    created_at: datetime

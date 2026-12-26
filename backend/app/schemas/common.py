from datetime import datetime
import math
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated list response envelope."""

    items: list[T]
    total: int = Field(..., ge=0)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1)
    pages: int = Field(default=1, ge=1)

    @classmethod
    def create(
        cls,
        items: list[T],
        total: int,
        page: int = 1,
        page_size: int = 20,
    ) -> "PaginatedResponse[T]":
        """Build a paginated response with computed total page count."""
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return cls(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            pages=total_pages,
        )


class MessageResponse(BaseModel):
    """Standard acknowledgement response containing a message."""

    message: str
    detail: Optional[Any] = None


class HealthResponse(BaseModel):
    """Service health status payload."""

    status: str
    version: str
    database: str = "unknown"
    redis: str = "unknown"
    timestamp: datetime
    details: Optional[dict[str, Any]] = None

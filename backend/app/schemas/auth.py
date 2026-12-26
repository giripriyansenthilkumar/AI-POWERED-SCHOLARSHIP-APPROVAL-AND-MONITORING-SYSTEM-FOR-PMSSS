from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.user import UserRole


class UserCreate(BaseModel):
    """Schema for registering a new user account."""

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=20)
    language_pref: str = Field(default="en", min_length=2, max_length=10)
    role: UserRole = UserRole.APPLICANT


class UserLogin(BaseModel):
    """Schema for authenticating a user via email and password."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    """Public user representation returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    phone: Optional[str] = None
    full_name: str
    role: UserRole
    language_pref: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    """JWT access and refresh token pair response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., gt=0, description="Access token lifetime in seconds")
    user: Optional[UserResponse] = None


class TokenPayload(BaseModel):
    """Decoded JWT claims payload."""

    sub: str
    role: str
    exp: datetime
    type: Literal["access", "refresh"]
    iat: Optional[datetime] = None
    jti: Optional[str] = None

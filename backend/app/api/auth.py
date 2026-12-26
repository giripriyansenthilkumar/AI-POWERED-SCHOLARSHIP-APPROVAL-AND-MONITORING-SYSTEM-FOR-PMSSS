"""Authentication and session management API routes."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_active_user, get_current_user
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    verify_password,
)
from app.models.user import User, UserRole
from app.schemas.auth import TokenResponse, UserCreate, UserLogin, UserResponse
from app.schemas.common import MessageResponse
from app.services.application_service import normalize_role, normalize_value
from app.services.audit_service import log_action
from app.services.notification_service import get_redis

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class RefreshTokenRequest(BaseModel):
    """Request payload containing a JWT refresh token."""

    refresh_token: str = Field(..., min_length=1)


class LogoutRequest(BaseModel):
    """Request payload specifying the refresh token to revoke on logout."""

    refresh_token: str = Field(..., min_length=1)


def _blacklist_key(token: str, jti: str | None) -> str:
    """Compute a deterministic Redis key for a revoked refresh token."""
    identifier = jti or hashlib.sha256(token.encode("utf-8")).hexdigest()
    return f"auth:blacklist:refresh:{identifier}"


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new applicant account",
)
async def register(
    payload: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Register a new user account in the approval portal.

    Public registration is restricted to ``applicant`` accounts. Officer and
    administrator roles must be assigned by an existing administrator.
    """
    if payload.role != UserRole.APPLICANT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is only permitted for applicant accounts",
        )

    normalized_email = payload.email.strip().lower()
    existing_email = await db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    if existing_email.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    normalized_phone = payload.phone.strip() if payload.phone and payload.phone.strip() else None
    if normalized_phone is not None:
        existing_phone = await db.execute(
            select(User).where(User.phone == normalized_phone)
        )
        if existing_phone.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this phone number already exists",
            )

    user = User(
        email=normalized_email,
        phone=normalized_phone,
        password_hash=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        role=UserRole.APPLICANT,
        language_pref=payload.language_pref,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)

    await log_action(
        db,
        action="USER_REGISTERED",
        entity_type="user",
        user_id=user.id,
        entity_id=user.id,
        new_value={"email": user.email, "role": normalize_role(user.role)},
        request=request,
    )

    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate user and issue JWT tokens",
)
async def login(
    payload: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Authenticate an existing user with email and password and return JWT tokens."""
    normalized_email = payload.email.strip().lower()
    result = await db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    role_value = normalize_value(user.role)
    access_token = create_access_token(subject=str(user.id), role=role_value)
    refresh_token = create_refresh_token(subject=str(user.id), role=role_value)

    await log_action(
        db,
        action="USER_LOGIN",
        entity_type="user",
        user_id=user.id,
        entity_id=user.id,
        new_value={"email": user.email, "role": role_value},
        request=request,
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh JWT access token",
)
async def refresh_access_token(
    payload: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> TokenResponse:
    """Validate a non-revoked refresh token and issue a fresh token pair."""
    try:
        token_data = decode_token(payload.refresh_token, expected_type="refresh")
        user_id = UUID(token_data.sub)
    except (TokenError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) if isinstance(exc, TokenError) else "Invalid refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    revoked = await redis_client.exists(
        _blacklist_key(payload.refresh_token, token_data.jti)
    )
    if revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    role_value = normalize_value(user.role)
    access_token = create_access_token(subject=str(user.id), role=role_value)
    new_refresh_token = create_refresh_token(subject=str(user.id), role=role_value)

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Logout and blacklist refresh token",
)
async def logout(
    payload: LogoutRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> MessageResponse:
    """Revoke the supplied refresh token by storing its JTI in Redis until expiry."""
    try:
        token_data = decode_token(payload.refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if token_data.sub != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Refresh token does not belong to the authenticated user",
        )

    remaining_seconds = int(
        token_data.exp.timestamp() - datetime.now(timezone.utc).timestamp()
    )
    ttl = max(1, remaining_seconds)
    await redis_client.set(
        _blacklist_key(payload.refresh_token, token_data.jti),
        str(current_user.id),
        ex=ttl,
    )

    await log_action(
        db,
        action="USER_LOGOUT",
        entity_type="user",
        user_id=current_user.id,
        entity_id=current_user.id,
        new_value={"jti": token_data.jti},
        request=request,
    )

    return MessageResponse(message="Successfully logged out")


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current authenticated user profile",
)
async def get_me(
    current_user: User = Depends(get_current_active_user),
) -> UserResponse:
    """Return the profile of the currently authenticated user."""
    return UserResponse.model_validate(current_user)

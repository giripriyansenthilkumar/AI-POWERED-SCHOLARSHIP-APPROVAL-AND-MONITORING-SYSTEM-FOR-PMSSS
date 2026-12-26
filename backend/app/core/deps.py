from collections.abc import Sequence
from typing import Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import TokenError, decode_token
from app.models.user import User, UserRole

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Decode the Bearer JWT from the Authorization header and load the User."""
    auth_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise auth_error

    try:
        payload = decode_token(credentials.credentials, expected_type="access")
        user_id = UUID(payload.sub)
    except (TokenError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) if isinstance(exc, TokenError) else "Invalid token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise auth_error
    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user account is currently active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )
    return current_user


class RoleChecker:
    """FastAPI dependency callable enforcing role-based access control."""

    def __init__(self, allowed_roles: Sequence[UserRole | str]) -> None:
        if not allowed_roles:
            raise ValueError("allowed_roles must contain at least one role")
        self.allowed_roles: set[str] = {
            role.value if isinstance(role, UserRole) else str(role).lower()
            for role in allowed_roles
        }

    async def __call__(
        self,
        current_user: User = Depends(get_current_active_user),
    ) -> User:
        user_role = (
            current_user.role.value
            if isinstance(current_user.role, UserRole)
            else str(current_user.role)
        ).lower()
        if user_role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Insufficient permissions. Required role(s): "
                    f"{', '.join(sorted(self.allowed_roles))}"
                ),
            )
        return current_user


def require_role(
    *roles: UserRole | str | Sequence[UserRole | str],
) -> RoleChecker:
    """Dependency factory returning a RoleChecker for the requested role(s)."""
    normalized: list[UserRole | str] = []
    for item in roles:
        if isinstance(item, (list, tuple, set, frozenset)):
            normalized.extend(item)
        else:
            normalized.append(item)
    if not normalized:
        raise ValueError("At least one role must be provided to require_role")
    return RoleChecker(normalized)

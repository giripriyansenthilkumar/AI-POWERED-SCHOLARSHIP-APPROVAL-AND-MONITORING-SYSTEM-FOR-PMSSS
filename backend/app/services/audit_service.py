"""Audit logging service for tracking state-changing operations."""

from __future__ import annotations

from typing import Any, Optional
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


def extract_request_metadata(
    request: Optional[Request],
) -> tuple[Optional[str], Optional[str]]:
    """Extract client IP address and User-Agent header from an incoming request."""
    if request is None:
        return None, None

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        ip_address = forwarded_for.split(",")[0].strip()[:45]
    elif request.client is not None:
        ip_address = request.client.host[:45]
    else:
        ip_address = None

    user_agent = request.headers.get("user-agent")
    if user_agent is not None:
        user_agent = user_agent[:512]
    return ip_address, user_agent


async def log_action(
    db: AsyncSession,
    *,
    action: str,
    entity_type: str,
    user_id: Optional[UUID] = None,
    application_id: Optional[UUID] = None,
    entity_id: Optional[str | UUID] = None,
    old_value: Optional[dict[str, Any]] = None,
    new_value: Optional[dict[str, Any]] = None,
    details: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    request: Optional[Request] = None,
    commit: bool = False,
) -> AuditLog:
    """Create and persist an immutable audit log entry.

    Args:
        db: Async SQLAlchemy session.
        action: Canonical action identifier (e.g. ``APPLICATION_SUBMITTED``).
        entity_type: Target entity type (e.g. ``application``, ``document``).
        user_id: Acting user UUID, if authenticated.
        application_id: Associated application UUID, when applicable.
        entity_id: Identifier of the affected entity.
        old_value: Previous state snapshot, if applicable.
        new_value: New state snapshot or action metadata.
        details: Alias for ``new_value`` when ``new_value`` is not supplied.
        ip_address: Explicit client IP address (overrides request extraction).
        user_agent: Explicit User-Agent string (overrides request extraction).
        request: Optional FastAPI Request for extracting IP and User-Agent.
        commit: Whether to commit immediately instead of flushing.

    Returns:
        The created ``AuditLog`` ORM instance.
    """
    req_ip, req_ua = extract_request_metadata(request)
    resolved_ip = ip_address if ip_address is not None else req_ip
    resolved_ua = user_agent if user_agent is not None else req_ua
    resolved_new_value = new_value if new_value is not None else details

    audit_entry = AuditLog(
        user_id=user_id,
        application_id=application_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        old_value=old_value,
        new_value=resolved_new_value,
        ip_address=resolved_ip,
        user_agent=resolved_ua,
    )
    db.add(audit_entry)

    if commit:
        await db.commit()
        await db.refresh(audit_entry)
    else:
        await db.flush()

    return audit_entry

"""Loan officer review, decision, flag override, assignment, and comment API routes."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_active_user, require_role
from app.models.application import Application, ApplicationStatus
from app.models.audit_log import AuditLog
from app.models.decision import Decision, DecisionOutcome
from app.models.flag import Flag, FlagStatus
from app.models.user import User, UserRole
from app.schemas.application import ApplicationResponse
from app.schemas.decision import ApproveRequest, DecisionResponse
from app.schemas.flag import FlagResponse
from app.services import application_service, notification_service
from app.services.application_service import (
    TERMINAL_STATUSES,
    is_withdrawn,
    normalize_role,
    normalize_value,
    verify_application_access,
)
from app.services.audit_service import log_action
from app.services.notification_service import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/applications", tags=["officer"])

PRE_PROCESSING_STATUSES = {
    ApplicationStatus.DRAFT.value,
    ApplicationStatus.SUBMITTED.value,
    ApplicationStatus.PROCESSING.value,
}


class RejectPayload(BaseModel):
    """Request payload for rejecting an application with reason code(s) and commentary."""

    reason_codes: Optional[list[str]] = None
    reason_code: Optional[str] = Field(default=None, max_length=100)
    explanation: Optional[str] = Field(default=None, max_length=2000)
    comment: Optional[str] = Field(default=None, max_length=2000)


class CorrectionPayload(BaseModel):
    """Request payload asking the applicant to correct flagged fields or documents."""

    fields_to_correct: Optional[list[str]] = None
    flagged_fields: Optional[list[str]] = None
    document_ids: list[UUID] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    explanation: Optional[str] = Field(default=None, max_length=2000)
    message: Optional[str] = Field(default=None, max_length=2000)


class FlagOverridePayload(BaseModel):
    """Request payload for overriding or resolving a verification flag."""

    status: Optional[FlagStatus] = None
    resolution: Optional[FlagStatus] = None
    resolution_note: Optional[str] = Field(default=None, max_length=2000)
    note: Optional[str] = Field(default=None, max_length=2000)


class AssignApplicationRequest(BaseModel):
    """Request payload assigning an application to an officer (defaults to self)."""

    officer_id: Optional[UUID] = Field(
        default=None,
        description="Target officer UUID. If omitted by an officer, self-assigns.",
    )


class CommentCreateRequest(BaseModel):
    """Request payload for adding a review comment to an application."""

    content: str = Field(..., min_length=1, max_length=4000)
    is_internal: bool = Field(
        default=False,
        description="If true, visible only to officers and admins.",
    )


class CommentResponse(BaseModel):
    """Application review comment entry."""

    id: str
    application_id: UUID
    user_id: Optional[UUID] = None
    author_name: Optional[str] = None
    author_role: Optional[str] = None
    content: str
    is_internal: bool = False
    created_at: datetime


def _ensure_officer_can_decide(application: Application, officer: User) -> None:
    """Validate that the application is eligible for an officer decision."""
    if is_withdrawn(application):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot decide on a withdrawn application",
        )

    app_status = normalize_value(application.status).upper()
    if app_status in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Application has already reached terminal status '{app_status}'",
        )
    if app_status in PRE_PROCESSING_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Application cannot be decided while in '{app_status}' status",
        )

    if (
        application.assigned_officer_id is not None
        and application.assigned_officer_id != officer.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Application is assigned to a different officer",
        )


async def _publish_decision_events(
    redis_client: Redis,
    application: Application,
    event_name: str,
    decision: Decision,
) -> None:
    """Best-effort publish of application and queue SSE notifications."""
    payload = {
        "status": normalize_value(application.status),
        "decision": normalize_value(decision.decision),
        "decision_id": str(decision.id),
    }
    try:
        await notification_service.publish_application_event(
            redis_client, application.id, event_name, payload
        )
        await notification_service.publish_queue_event(
            redis_client,
            "queue.updated",
            {"application_id": str(application.id), **payload},
        )
    except Exception:
        logger.warning(
            "Failed publishing SSE event '%s' for application %s",
            event_name,
            application.id,
            exc_info=True,
        )


@router.post(
    "/{application_id}/approve",
    response_model=DecisionResponse,
    summary="Approve a loan application",
)
async def approve_application(
    application_id: UUID,
    request: Request,
    payload: Optional[ApproveRequest] = Body(default=None),
    current_user: User = Depends(require_role(UserRole.OFFICER)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> DecisionResponse:
    """Approve an application (officer only), create a Decision record, and log an audit event."""
    application = await application_service.get_application(
        db, application_id, include_relations=True
    )
    _ensure_officer_can_decide(application, current_user)

    open_flags = [
        flag
        for flag in application.flags
        if normalize_value(flag.status).upper()
        in {FlagStatus.OPEN.value, FlagStatus.ACKNOWLEDGED.value}
    ]
    override_open = bool(payload and payload.override_open_flags)
    if open_flags and not override_open:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{len(open_flags)} open flag(s) remain. Resolve or override them "
                "first, or pass override_open_flags=true."
            ),
        )

    now = datetime.now(timezone.utc)
    if open_flags and override_open:
        override_note = (
            (payload.override_note if payload else None)
            or (payload.explanation if payload else None)
            or "Overridden upon officer approval"
        )
        for flag in open_flags:
            flag.status = FlagStatus.OVERRIDDEN
            flag.resolved_by = current_user.id
            flag.resolution_note = override_note
            flag.resolved_at = now

    old_status = normalize_value(application.status)
    application.status = ApplicationStatus.APPROVED
    application.completed_at = now
    if application.assigned_officer_id is None:
        application.assigned_officer_id = current_user.id

    reason_codes = (
        list(payload.reason_codes)
        if payload and payload.reason_codes
        else ["OFFICER_APPROVED"]
    )
    explanation = payload.explanation if payload else None

    decision = Decision(
        application_id=application.id,
        decision_type="OFFICER_REVIEW",
        decision=DecisionOutcome.APPROVED,
        risk_score=application.risk_score,
        reason_codes=reason_codes,
        explanation=explanation,
        decided_by=current_user.id,
    )
    db.add(decision)
    await db.flush()
    await db.refresh(decision)

    await log_action(
        db,
        action="APPLICATION_APPROVED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        old_value={"status": old_status},
        new_value={
            "status": ApplicationStatus.APPROVED.value,
            "decision_id": str(decision.id),
            "reason_codes": reason_codes,
            "overridden_flags": len(open_flags) if override_open else 0,
        },
        request=request,
    )

    await _publish_decision_events(
        redis_client, application, "application.approved", decision
    )
    applicant_email_result = await db.execute(
        select(User.email).where(User.id == application.applicant_id)
    )
    applicant_email = applicant_email_result.scalar_one_or_none()
    if applicant_email:
        await notification_service.send_email_notification(
            applicant_email,
            f"Application {application.application_number} Approved",
            "application_approved",
            {"application_number": application.application_number},
        )

    return DecisionResponse.model_validate(decision)


@router.post(
    "/{application_id}/reject",
    response_model=DecisionResponse,
    summary="Reject a loan application",
)
async def reject_application(
    application_id: UUID,
    payload: RejectPayload,
    request: Request,
    current_user: User = Depends(require_role(UserRole.OFFICER)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> DecisionResponse:
    """Reject an application (officer only); requires reason code(s) and comment."""
    reason_codes = [
        code.strip()
        for code in (
            payload.reason_codes
            if payload.reason_codes is not None
            else ([payload.reason_code] if payload.reason_code else [])
        )
        if code and code.strip()
    ]
    explanation = (payload.explanation or payload.comment or "").strip()

    if not reason_codes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one reason_code or reason_codes entry is required",
        )
    if len(explanation) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection comment/explanation (min 3 characters) is required",
        )

    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    _ensure_officer_can_decide(application, current_user)

    now = datetime.now(timezone.utc)
    old_status = normalize_value(application.status)
    application.status = ApplicationStatus.REJECTED
    application.completed_at = now
    if application.assigned_officer_id is None:
        application.assigned_officer_id = current_user.id

    decision = Decision(
        application_id=application.id,
        decision_type="OFFICER_REVIEW",
        decision=DecisionOutcome.REJECTED,
        risk_score=application.risk_score,
        reason_codes=reason_codes,
        explanation=explanation,
        decided_by=current_user.id,
    )
    db.add(decision)
    await db.flush()
    await db.refresh(decision)

    await log_action(
        db,
        action="APPLICATION_REJECTED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        old_value={"status": old_status},
        new_value={
            "status": ApplicationStatus.REJECTED.value,
            "decision_id": str(decision.id),
            "reason_codes": reason_codes,
            "explanation": explanation,
        },
        request=request,
    )

    await _publish_decision_events(
        redis_client, application, "application.rejected", decision
    )
    return DecisionResponse.model_validate(decision)


@router.post(
    "/{application_id}/request-correction",
    response_model=DecisionResponse,
    summary="Request corrections from the applicant",
)
async def request_correction(
    application_id: UUID,
    payload: CorrectionPayload,
    request: Request,
    current_user: User = Depends(require_role(UserRole.OFFICER)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> DecisionResponse:
    """Ask the applicant to correct specified flagged fields or re-upload documents."""
    flagged_fields = [
        field.strip()
        for field in (
            payload.fields_to_correct
            if payload.fields_to_correct is not None
            else (payload.flagged_fields or [])
        )
        if field and field.strip()
    ]
    message_text = (payload.explanation or payload.message or "").strip()

    if not flagged_fields:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field must be specified in flagged_fields/fields_to_correct",
        )
    if len(message_text) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A correction message/explanation (min 3 characters) is required",
        )

    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    _ensure_officer_can_decide(application, current_user)

    now = datetime.now(timezone.utc)
    old_status = normalize_value(application.status)
    application.status = ApplicationStatus.CORRECTION_REQUESTED
    if application.assigned_officer_id is None:
        application.assigned_officer_id = current_user.id

    form_data = dict(application.form_data or {})
    form_data["_correction_request"] = {
        "flagged_fields": flagged_fields,
        "document_ids": [str(doc_id) for doc_id in payload.document_ids],
        "message": message_text,
        "requested_by": str(current_user.id),
        "requested_at": now.isoformat(),
    }
    application.form_data = form_data

    reason_codes = (
        list(payload.reason_codes)
        if payload.reason_codes
        else ["CORRECTION_REQUESTED"]
    )
    decision = Decision(
        application_id=application.id,
        decision_type="OFFICER_REVIEW",
        decision=DecisionOutcome.CORRECTION_REQUESTED,
        risk_score=application.risk_score,
        reason_codes=reason_codes,
        explanation=message_text,
        decided_by=current_user.id,
    )
    db.add(decision)
    await db.flush()
    await db.refresh(decision)

    await log_action(
        db,
        action="CORRECTION_REQUESTED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        old_value={"status": old_status},
        new_value={
            "status": ApplicationStatus.CORRECTION_REQUESTED.value,
            "flagged_fields": flagged_fields,
            "document_ids": [str(doc_id) for doc_id in payload.document_ids],
            "decision_id": str(decision.id),
        },
        request=request,
    )

    await _publish_decision_events(
        redis_client, application, "application.correction_requested", decision
    )
    return DecisionResponse.model_validate(decision)


@router.post(
    "/flags/{flag_id}/override",
    response_model=FlagResponse,
    summary="Override or resolve a verification flag",
)
async def override_flag(
    flag_id: UUID,
    payload: FlagOverridePayload,
    request: Request,
    current_user: User = Depends(require_role(UserRole.OFFICER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> FlagResponse:
    """Override or resolve an application verification flag (officer/admin)."""
    result = await db.execute(select(Flag).where(Flag.id == flag_id))
    flag = result.scalar_one_or_none()
    if flag is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Flag {flag_id} not found",
        )

    application = await application_service.get_application(
        db, flag.application_id, include_relations=False
    )
    role = normalize_role(current_user.role)
    if (
        role == "officer"
        and application.assigned_officer_id is not None
        and application.assigned_officer_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot override flag on an application assigned to another officer",
        )

    target_status = payload.status or payload.resolution or FlagStatus.OVERRIDDEN
    if target_status == FlagStatus.OPEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Override resolution must be RESOLVED, OVERRIDDEN, or ACKNOWLEDGED",
        )

    note = (payload.resolution_note or payload.note or "").strip()
    if len(note) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A resolution note (min 3 characters) is required",
        )

    old_status = normalize_value(flag.status)
    now = datetime.now(timezone.utc)
    flag.status = target_status
    flag.resolved_by = current_user.id
    flag.resolution_note = note
    flag.resolved_at = now
    await db.flush()
    await db.refresh(flag)

    await log_action(
        db,
        action="FLAG_OVERRIDDEN",
        entity_type="flag",
        user_id=current_user.id,
        application_id=flag.application_id,
        entity_id=flag.id,
        old_value={"status": old_status},
        new_value={
            "status": normalize_value(flag.status),
            "resolution_note": note,
        },
        request=request,
    )

    try:
        await notification_service.publish_application_event(
            redis_client,
            flag.application_id,
            "flag.updated",
            {"flag_id": str(flag.id), "status": normalize_value(flag.status)},
        )
    except Exception:
        logger.warning("Failed publishing flag SSE event for %s", flag.id, exc_info=True)

    return FlagResponse.model_validate(flag)


@router.post(
    "/{application_id}/assign",
    response_model=ApplicationResponse,
    summary="Assign application to an officer",
)
async def assign_application(
    application_id: UUID,
    request: Request,
    payload: Optional[AssignApplicationRequest] = Body(default=None),
    current_user: User = Depends(require_role(UserRole.OFFICER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> ApplicationResponse:
    """Assign an application to an officer for manual review."""
    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    if is_withdrawn(application):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot assign a withdrawn application",
        )

    role = normalize_role(current_user.role)
    requested_officer_id = payload.officer_id if payload else None

    if requested_officer_id is None:
        if role != "officer":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="officer_id is required when assigning as an administrator",
            )
        target_officer = current_user
    else:
        if role == "officer" and requested_officer_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Officers may only self-assign applications",
            )
        user_result = await db.execute(
            select(User).where(User.id == requested_officer_id)
        )
        target_officer = user_result.scalar_one_or_none()
        if target_officer is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Officer user {requested_officer_id} not found",
            )
        if normalize_role(target_officer.role) != "officer":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target user does not hold the officer role",
            )
        if not target_officer.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target officer account is inactive",
            )

    old_officer_id = (
        str(application.assigned_officer_id)
        if application.assigned_officer_id is not None
        else None
    )
    application.assigned_officer_id = target_officer.id
    await db.flush()
    await db.refresh(application)

    await log_action(
        db,
        action="APPLICATION_ASSIGNED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        old_value={"assigned_officer_id": old_officer_id},
        new_value={"assigned_officer_id": str(target_officer.id)},
        request=request,
    )

    try:
        await notification_service.publish_queue_event(
            redis_client,
            "queue.updated",
            {
                "application_id": str(application.id),
                "assigned_officer_id": str(target_officer.id),
                "status": normalize_value(application.status),
            },
        )
    except Exception:
        logger.warning(
            "Failed publishing queue assignment SSE event for %s",
            application.id,
            exc_info=True,
        )

    return ApplicationResponse.model_validate(application)


@router.post(
    "/{application_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a comment to an application",
)
async def add_comment(
    application_id: UUID,
    payload: CommentCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CommentResponse:
    """Append a review comment entry stored in the immutable application audit trail."""
    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    verify_application_access(application, current_user)

    role = normalize_role(current_user.role)
    is_internal = bool(payload.is_internal and role in {"officer", "admin"})
    comment_id = str(uuid4())
    content = payload.content.strip()

    audit_entry = await log_action(
        db,
        action="COMMENT_ADDED",
        entity_type="comment",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=comment_id,
        new_value={
            "id": comment_id,
            "content": content,
            "is_internal": is_internal,
            "author_name": current_user.full_name,
            "author_role": role,
        },
        request=request,
    )
    await db.refresh(audit_entry)

    return CommentResponse(
        id=comment_id,
        application_id=application.id,
        user_id=current_user.id,
        author_name=current_user.full_name,
        author_role=role,
        content=content,
        is_internal=is_internal,
        created_at=audit_entry.created_at,
    )


@router.get(
    "/{application_id}/comments",
    response_model=list[CommentResponse],
    summary="List comments for an application",
)
async def list_comments(
    application_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[CommentResponse]:
    """Return chronological comments for an application (filtering internal notes for applicants)."""
    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    verify_application_access(application, current_user)

    role = normalize_role(current_user.role)
    result = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.application_id == application.id,
            AuditLog.entity_type == "comment",
            AuditLog.action == "COMMENT_ADDED",
        )
        .order_by(AuditLog.created_at.asc())
    )

    comments: list[CommentResponse] = []
    for entry in result.scalars().all():
        data = entry.new_value or {}
        is_internal = bool(data.get("is_internal", False))
        if role == "applicant" and is_internal:
            continue
        comments.append(
            CommentResponse(
                id=str(data.get("id") or entry.entity_id or entry.id),
                application_id=application.id,
                user_id=entry.user_id,
                author_name=data.get("author_name"),
                author_role=data.get("author_role"),
                content=str(data.get("content", "")),
                is_internal=is_internal,
                created_at=entry.created_at,
            )
        )
    return comments

"""Loan application CRUD, submission, and withdrawal API routes."""

from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_active_user, require_role
from app.models.user import User, UserRole
from app.schemas.application import (
    ApplicationCreate,
    ApplicationListResponse,
    ApplicationResponse,
    ApplicationUpdate,
)
from app.schemas.document import DocumentResponse
from app.schemas.flag import FlagResponse
from app.services import application_service, notification_service
from app.services.application_service import (
    normalize_role,
    normalize_value,
)
from app.services.audit_service import log_action
from app.services.notification_service import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/applications", tags=["applications"])


class ApplicationDetailResponse(ApplicationResponse):
    """Detailed application view including attached documents and verification flags."""

    documents: list[DocumentResponse] = Field(default_factory=list)
    flags: list[FlagResponse] = Field(default_factory=list)


class ApplicationSubmitPayload(BaseModel):
    """Request payload for submitting an application with explicit applicant consent."""

    consent: Optional[bool] = Field(
        default=None,
        description="Explicit applicant consent (must be true to submit).",
    )
    confirm_accuracy: Optional[bool] = Field(
        default=None,
        description="Confirmation flag indicating submitted form data is accurate.",
    )
    form_data: Optional[dict[str, Any]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)


class ApplicationSubmitResponse(ApplicationResponse):
    """Application state returned after submission and pipeline dispatch."""

    task_id: Optional[str] = None


class ApplicationWithdrawRequest(BaseModel):
    """Optional request payload supplying a withdrawal reason."""

    reason: Optional[str] = Field(default=None, max_length=1000)


def _sanitize_flags_for_role(
    flags: list[Any],
    role: str,
) -> list[FlagResponse]:
    """Serialize flags and redact internal review notes/evidence for applicants."""
    serialized: list[FlagResponse] = []
    for flag in flags:
        item = FlagResponse.model_validate(flag)
        if role == "applicant":
            item = item.model_copy(
                update={
                    "evidence": None,
                    "resolved_by": None,
                    "resolution_note": None,
                }
            )
        serialized.append(item)
    return serialized


@router.post(
    "",
    response_model=ApplicationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft loan application",
)
async def create_application(
    payload: ApplicationCreate,
    request: Request,
    current_user: User = Depends(require_role(UserRole.APPLICANT)),
    db: AsyncSession = Depends(get_db),
) -> ApplicationResponse:
    """Create a new loan application in ``DRAFT`` status (applicant only)."""
    application = await application_service.create_application(
        db, current_user.id, payload
    )

    await log_action(
        db,
        action="APPLICATION_CREATED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        new_value={
            "application_number": application.application_number,
            "loan_type": application.loan_type,
            "status": normalize_value(application.status),
        },
        request=request,
    )

    return ApplicationResponse.model_validate(application)


@router.get(
    "",
    response_model=ApplicationListResponse,
    summary="List loan applications",
)
async def list_applications(
    page: int = Query(default=1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(
        default=20, ge=1, le=100, description="Number of items per page"
    ),
    status_filter: Optional[str] = Query(
        default=None,
        alias="status",
        description="Filter applications by lifecycle status",
    ),
    search: Optional[str] = Query(
        default=None,
        max_length=100,
        description="Search by application number or loan type",
    ),
    assigned_to_me: Optional[bool] = Query(
        default=None,
        description="Filter by whether application is assigned to the current officer",
    ),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ApplicationListResponse:
    """List applications filtered by role visibility, status, and search query.

    - Applicants see only their own applications.
    - Officers see applications assigned to them plus unassigned ``NEEDS_REVIEW`` items.
    - Administrators see all applications.
    """
    items, total = await application_service.list_applications(
        db,
        current_user,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        search=search,
        assigned_to_me=assigned_to_me,
    )
    return ApplicationListResponse.create(
        items=[ApplicationResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{application_id}",
    response_model=ApplicationDetailResponse,
    summary="Get application detail",
)
async def get_application_detail(
    application_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ApplicationDetailResponse:
    """Return detailed application state including attached documents and flags."""
    application = await application_service.get_application(
        db, application_id, include_relations=True
    )
    application_service.verify_application_access(application, current_user)

    role = normalize_role(current_user.role)
    base = ApplicationResponse.model_validate(application)
    return ApplicationDetailResponse(
        **base.model_dump(),
        documents=[
            DocumentResponse.model_validate(doc) for doc in application.documents
        ],
        flags=_sanitize_flags_for_role(application.flags, role),
    )


@router.put(
    "/{application_id}",
    response_model=ApplicationResponse,
    summary="Update draft application form data",
)
@router.patch(
    "/{application_id}",
    response_model=ApplicationResponse,
    summary="Partially update draft application form data",
)
async def update_application(
    application_id: UUID,
    payload: ApplicationUpdate,
    request: Request,
    current_user: User = Depends(require_role(UserRole.APPLICANT)),
    db: AsyncSession = Depends(get_db),
) -> ApplicationResponse:
    """Update draft form data on an applicant-owned ``DRAFT`` application."""
    application = await application_service.update_application(
        db, application_id, current_user, payload
    )

    await log_action(
        db,
        action="APPLICATION_UPDATED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        new_value={
            "loan_type": application.loan_type,
            "updated_keys": sorted((payload.form_data or {}).keys()),
        },
        request=request,
    )

    return ApplicationResponse.model_validate(application)


@router.post(
    "/{application_id}/submit",
    response_model=ApplicationSubmitResponse,
    summary="Submit application for AI verification",
)
async def submit_application(
    application_id: UUID,
    request: Request,
    payload: Optional[ApplicationSubmitPayload] = Body(default=None),
    current_user: User = Depends(require_role(UserRole.APPLICANT)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> ApplicationSubmitResponse:
    """Submit a draft or correction-requested application and dispatch the Celery pipeline.

    Requires ``consent=true`` in the request body.
    """
    if payload is None:
        accepted_consent = False
    elif payload.consent is not None:
        accepted_consent = payload.consent is True
    else:
        accepted_consent = payload.confirm_accuracy is True

    if not accepted_consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Applicant consent (consent=true) is required to submit an application",
        )

    application, task_id = await application_service.submit_application(
        db,
        application_id,
        current_user,
        accepted_consent,
        form_data=payload.form_data if payload else None,
        notes=payload.notes if payload else None,
    )

    await log_action(
        db,
        action="APPLICATION_SUBMITTED",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        new_value={
            "status": normalize_value(application.status),
            "task_id": task_id,
            "consent": True,
        },
        request=request,
        commit=True,
    )

    status_value = normalize_value(application.status)
    try:
        await notification_service.publish_application_event(
            redis_client,
            application.id,
            "application.submitted",
            {"status": status_value, "task_id": task_id},
        )
        await notification_service.publish_queue_event(
            redis_client,
            "queue.updated",
            {"application_id": str(application.id), "status": status_value},
        )
    except Exception:
        logger.warning(
            "Failed publishing SSE event after submitting application %s",
            application.id,
            exc_info=True,
        )

    base = ApplicationResponse.model_validate(application)
    return ApplicationSubmitResponse(**base.model_dump(), task_id=task_id)


@router.post(
    "/{application_id}/withdraw",
    response_model=ApplicationResponse,
    summary="Withdraw a loan application",
)
async def withdraw_application(
    application_id: UUID,
    request: Request,
    payload: Optional[ApplicationWithdrawRequest] = Body(default=None),
    current_user: User = Depends(require_role(UserRole.APPLICANT)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> ApplicationResponse:
    """Withdraw a non-terminal application owned by the authenticated applicant."""
    reason = payload.reason if payload else None
    application = await application_service.withdraw_application(
        db, application_id, current_user, reason=reason
    )

    status_value = normalize_value(application.status)
    await log_action(
        db,
        action="APPLICATION_WITHDRAWN",
        entity_type="application",
        user_id=current_user.id,
        application_id=application.id,
        entity_id=application.id,
        new_value={
            "status": status_value,
            "withdrawn": True,
            "reason": reason,
        },
        request=request,
    )

    try:
        await notification_service.publish_application_event(
            redis_client,
            application.id,
            "application.withdrawn",
            {"status": status_value, "withdrawn": True},
        )
        await notification_service.publish_queue_event(
            redis_client,
            "queue.updated",
            {
                "application_id": str(application.id),
                "status": status_value,
                "withdrawn": True,
            },
        )
    except Exception:
        logger.warning(
            "Failed publishing SSE event after withdrawing application %s",
            application.id,
            exc_info=True,
        )

    return ApplicationResponse.model_validate(application)

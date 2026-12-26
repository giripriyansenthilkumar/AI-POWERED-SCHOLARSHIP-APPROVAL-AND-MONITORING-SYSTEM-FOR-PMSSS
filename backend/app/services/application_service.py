"""Business logic for loan application lifecycle management."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.application import Application, ApplicationStatus
from app.models.decision import Decision, DecisionOutcome
from app.models.user import User
from app.schemas.application import ApplicationCreate, ApplicationUpdate
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

EDITABLE_STATUSES = {ApplicationStatus.DRAFT.value}
SUBMITTABLE_STATUSES = {
    ApplicationStatus.DRAFT.value,
    ApplicationStatus.CORRECTION_REQUESTED.value,
}
TERMINAL_STATUSES = {
    ApplicationStatus.APPROVED.value,
    ApplicationStatus.REJECTED.value,
}


def normalize_value(value: Any) -> str:
    """Return string value from an Enum member or raw string."""
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def normalize_role(role: Any) -> str:
    """Return lowercase role name regardless of Enum or str representation."""
    return normalize_value(role).lower()


def is_withdrawn(application: Application) -> bool:
    """Check whether an application was withdrawn by its applicant."""
    return bool((application.form_data or {}).get("_withdrawn"))


def _generate_application_number() -> str:
    """Generate a unique human-readable loan application number."""
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = uuid4().hex[:6].upper()
    return f"APP-{date_part}-{suffix}"


def verify_application_access(application: Application, current_user: User) -> None:
    """Verify whether the current user is permitted to access an application.

    Raises:
        HTTPException: 403 Forbidden if access is denied for the user's role.
    """
    role = normalize_role(current_user.role)
    app_status = normalize_value(application.status).upper()

    if role == "admin":
        return

    if role == "applicant":
        if application.applicant_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this application",
            )
        return

    if role == "officer":
        is_assigned = application.assigned_officer_id == current_user.id
        is_unassigned_review = (
            application.assigned_officer_id is None
            and app_status == ApplicationStatus.NEEDS_REVIEW.value
        )
        if not (is_assigned or is_unassigned_review):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Application is not in your review queue",
            )
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Insufficient permissions to access application",
    )


async def create_application(
    db: AsyncSession,
    applicant_id: UUID,
    data: ApplicationCreate,
) -> Application:
    """Create a new draft loan application for an applicant."""
    application = Application(
        applicant_id=applicant_id,
        application_number=_generate_application_number(),
        loan_type=data.loan_type,
        status=ApplicationStatus.DRAFT,
        form_data=dict(data.form_data or {}),
    )
    db.add(application)
    await db.flush()
    await db.refresh(application)
    return application


async def get_application(
    db: AsyncSession,
    application_id: UUID,
    *,
    include_relations: bool = True,
) -> Application:
    """Fetch a single application by ID, optionally eager-loading documents and flags.

    Raises:
        HTTPException: 404 Not Found if no application exists with the given ID.
    """
    stmt = select(Application).where(Application.id == application_id)
    if include_relations:
        stmt = stmt.options(
            selectinload(Application.documents),
            selectinload(Application.flags),
        )

    result = await db.execute(stmt)
    application = result.scalar_one_or_none()
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application {application_id} not found",
        )
    return application


async def list_applications(
    db: AsyncSession,
    current_user: User,
    *,
    page: int = 1,
    page_size: int = 20,
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
    assigned_to_me: Optional[bool] = None,
) -> tuple[list[Application], int]:
    """List applications with pagination and role-aware visibility filtering.

    Visibility rules:
    - Applicants see only their own applications.
    - Officers see applications assigned to them or unassigned ``NEEDS_REVIEW`` items.
    - Admins see all applications.
    """
    role = normalize_role(current_user.role)
    stmt = select(Application)

    if role == "applicant":
        stmt = stmt.where(Application.applicant_id == current_user.id)
    elif role == "officer":
        stmt = stmt.where(
            or_(
                Application.assigned_officer_id == current_user.id,
                and_(
                    Application.assigned_officer_id.is_(None),
                    Application.status == ApplicationStatus.NEEDS_REVIEW,
                ),
            )
        )
    elif role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported user role",
        )

    if status_filter:
        normalized_status = status_filter.strip().upper()
        try:
            enum_status = ApplicationStatus(normalized_status)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid application status filter '{status_filter}'",
            ) from exc
        stmt = stmt.where(Application.status == enum_status)

    if assigned_to_me is True:
        stmt = stmt.where(Application.assigned_officer_id == current_user.id)
    elif assigned_to_me is False:
        stmt = stmt.where(Application.assigned_officer_id.is_(None))

    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Application.application_number.ilike(pattern),
                Application.loan_type.ilike(pattern),
            )
        )

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await db.execute(count_stmt)
    total = int(total_result.scalar_one() or 0)

    offset = (page - 1) * page_size
    paginated_stmt = (
        stmt.order_by(Application.updated_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    items_result = await db.execute(paginated_stmt)
    items = list(items_result.scalars().all())
    return items, total


async def update_application(
    db: AsyncSession,
    application_id: UUID,
    current_user: User,
    data: ApplicationUpdate,
) -> Application:
    """Update draft form data on an application owned by the applicant.

    Raises:
        HTTPException: 403 if not owned by user; 409 if status is not ``DRAFT``.
    """
    application = await get_application(db, application_id, include_relations=False)

    if application.applicant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the application owner can update this draft",
        )

    current_status = normalize_value(application.status).upper()
    if current_status not in EDITABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot update application in '{current_status}' status; "
                "only DRAFT applications may be edited"
            ),
        )

    update_payload = data.model_dump(exclude_unset=True)
    if update_payload.get("loan_type") is not None:
        application.loan_type = update_payload["loan_type"]
    if update_payload.get("form_data") is not None:
        merged_form_data = dict(application.form_data or {})
        merged_form_data.update(update_payload["form_data"])
        application.form_data = merged_form_data

    await db.flush()
    await db.refresh(application)
    return application


async def submit_application(
    db: AsyncSession,
    application_id: UUID,
    current_user: User,
    consent: bool,
    *,
    form_data: Optional[dict[str, Any]] = None,
    notes: Optional[str] = None,
) -> tuple[Application, Optional[str]]:
    """Submit an application for AI verification and dispatch the Celery pipeline.

    Requires explicit applicant consent (``consent=True``), transitions status
    to ``SUBMITTED``, commits the transaction so workers observe the committed
    state, and enqueues ``app.workers.pipeline.process_application``.
    """
    if consent is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Applicant consent (consent=true) is required to submit an application",
        )

    application = await get_application(db, application_id, include_relations=True)

    if application.applicant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the application owner can submit this application",
        )

    current_status = normalize_value(application.status).upper()
    if current_status not in SUBMITTABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Application cannot be submitted from '{current_status}' status",
        )

    now = datetime.now(timezone.utc)
    updated_form_data = dict(application.form_data or {})
    if form_data:
        updated_form_data.update(form_data)
    updated_form_data["_consent"] = {
        "accepted": True,
        "accepted_at": now.isoformat(),
        "user_id": str(current_user.id),
    }
    if notes:
        updated_form_data["_submission_notes"] = notes

    application.form_data = updated_form_data
    application.status = ApplicationStatus.SUBMITTED
    application.submitted_at = now

    await db.commit()
    await db.refresh(application)

    task_id: Optional[str] = None
    try:
        async_result = celery_app.send_task(
            "app.workers.pipeline.process_application",
            args=[str(application.id)],
            queue="cpu",
        )
        task_id = str(async_result.id) if async_result else None
    except Exception:
        logger.exception(
            "Failed to dispatch Celery pipeline for application %s",
            application.id,
        )

    return application, task_id


async def withdraw_application(
    db: AsyncSession,
    application_id: UUID,
    current_user: User,
    reason: Optional[str] = None,
) -> Application:
    """Withdraw a draft or pending application owned by the applicant."""
    application = await get_application(db, application_id, include_relations=False)

    if application.applicant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the application owner can withdraw this application",
        )

    if is_withdrawn(application):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Application has already been withdrawn",
        )

    current_status = normalize_value(application.status).upper()
    if current_status in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot withdraw application in '{current_status}' status",
        )

    now = datetime.now(timezone.utc)
    form_data = dict(application.form_data or {})
    form_data["_withdrawn"] = True
    form_data["_withdrawn_at"] = now.isoformat()
    if reason:
        form_data["_withdrawal_reason"] = reason

    application.form_data = form_data
    application.status = ApplicationStatus.REJECTED
    application.completed_at = now

    withdrawal_decision = Decision(
        application_id=application.id,
        decision_type="APPLICANT_WITHDRAWAL",
        decision=DecisionOutcome.REJECTED,
        risk_score=application.risk_score,
        reason_codes=["WITHDRAWN_BY_APPLICANT"],
        explanation=reason or "Application withdrawn by applicant",
        decided_by=current_user.id,
    )
    db.add(withdrawal_decision)

    await db.flush()
    await db.refresh(application)
    return application

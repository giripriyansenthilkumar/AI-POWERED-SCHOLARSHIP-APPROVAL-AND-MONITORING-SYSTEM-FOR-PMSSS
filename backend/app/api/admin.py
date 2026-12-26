"""Administrative routes for user management, thresholds, templates, audit logs, analytics, and ML models."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from minio.error import S3Error
from pydantic import BaseModel, ConfigDict
from redis.asyncio import Redis
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_role
from app.models.application import Application, ApplicationStatus
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.flag import Flag, FlagStatus
from app.models.fraud_link import FraudLink
from app.models.model_version import ModelVersion
from app.models.threshold import Threshold
from app.models.user import User, UserRole
from app.schemas.admin import (
    AnalyticsResponse,
    ModelVersionResponse,
    ThresholdResponse,
    ThresholdUpdate,
    UserUpdateAdmin,
)
from app.schemas.auth import UserResponse
from app.schemas.common import MessageResponse, PaginatedResponse
from app.services import document_service
from app.services.application_service import normalize_value
from app.services.audit_service import log_action
from app.services.notification_service import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

TEMPLATE_REGISTRY_KEY = "admin:templates"


class TemplateResponse(BaseModel):
    """Document template library metadata record."""

    id: str
    name: str
    document_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    storage_path: str
    bucket: str
    description: Optional[str] = None
    uploaded_by: Optional[str] = None
    created_at: datetime


class AuditLogResponse(BaseModel):
    """Immutable audit log entry returned by administrative search endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: Optional[UUID] = None
    application_id: Optional[UUID] = None
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    old_value: Optional[dict[str, Any]] = None
    new_value: Optional[dict[str, Any]] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    created_at: datetime


@router.get(
    "/users",
    response_model=PaginatedResponse[UserResponse],
    summary="List portal users",
)
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    role: Optional[UserRole] = Query(default=None),
    is_active: Optional[bool] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=100),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[UserResponse]:
    """List user accounts with pagination and role/status/search filters (admin only)."""
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.email.ilike(pattern),
                User.full_name.ilike(pattern),
                User.phone.ilike(pattern),
            )
        )

    total_result = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(total_result.scalar_one() or 0)

    offset = (page - 1) * page_size
    items_result = await db.execute(
        stmt.order_by(User.created_at.desc()).offset(offset).limit(page_size)
    )
    users = [UserResponse.model_validate(item) for item in items_result.scalars().all()]
    return PaginatedResponse.create(
        items=users,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.put(
    "/users/{user_id}",
    response_model=UserResponse,
    summary="Update user role, profile, or status",
)
async def update_user(
    user_id: UUID,
    payload: UserUpdateAdmin,
    request: Request,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Update a user's role, active status, name, phone, or language preference."""
    result = await db.execute(select(User).where(User.id == user_id))
    target_user = result.scalar_one_or_none()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user_id} not found",
        )

    update_data = payload.model_dump(exclude_unset=True)
    if target_user.id == current_user.id:
        if update_data.get("is_active") is False:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Administrators cannot deactivate their own account",
            )
        if (
            update_data.get("role") is not None
            and update_data["role"] != UserRole.ADMIN
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Administrators cannot downgrade their own role",
            )

    if "phone" in update_data:
        raw_phone = update_data["phone"]
        normalized_phone = (
            raw_phone.strip() if raw_phone and raw_phone.strip() else None
        )
        if normalized_phone is not None and normalized_phone != target_user.phone:
            dup_phone = await db.execute(
                select(User).where(
                    User.phone == normalized_phone, User.id != target_user.id
                )
            )
            if dup_phone.scalar_one_or_none() is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Another account already uses this phone number",
                )
        update_data["phone"] = normalized_phone

    old_snapshot = {
        "full_name": target_user.full_name,
        "phone": target_user.phone,
        "role": normalize_value(target_user.role),
        "is_active": target_user.is_active,
        "language_pref": target_user.language_pref,
    }

    for field_name, field_value in update_data.items():
        if field_name == "full_name" and field_value is not None:
            field_value = field_value.strip()
        setattr(target_user, field_name, field_value)

    await db.flush()
    await db.refresh(target_user)

    new_snapshot = {
        "full_name": target_user.full_name,
        "phone": target_user.phone,
        "role": normalize_value(target_user.role),
        "is_active": target_user.is_active,
        "language_pref": target_user.language_pref,
    }

    await log_action(
        db,
        action="ADMIN_USER_UPDATED",
        entity_type="user",
        user_id=current_user.id,
        entity_id=target_user.id,
        old_value=old_snapshot,
        new_value=new_snapshot,
        request=request,
    )

    return UserResponse.model_validate(target_user)


@router.get(
    "/thresholds",
    response_model=list[ThresholdResponse],
    summary="List verification thresholds",
)
async def list_thresholds(
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> list[ThresholdResponse]:
    """Return all configured risk, matching, and verification thresholds."""
    result = await db.execute(select(Threshold).order_by(Threshold.name.asc()))
    return [ThresholdResponse.model_validate(row) for row in result.scalars().all()]


@router.put(
    "/thresholds/{threshold_id}",
    response_model=ThresholdResponse,
    summary="Update verification threshold value",
)
async def update_threshold(
    threshold_id: UUID,
    payload: ThresholdUpdate,
    request: Request,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> ThresholdResponse:
    """Update a configurable verification threshold and record an audit entry."""
    if not math.isfinite(payload.value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Threshold value must be a finite number",
        )

    result = await db.execute(
        select(Threshold).where(Threshold.id == threshold_id)
    )
    threshold = result.scalar_one_or_none()
    if threshold is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Threshold {threshold_id} not found",
        )

    old_value = {
        "name": threshold.name,
        "value": threshold.value,
        "description": threshold.description,
    }

    threshold.value = payload.value
    if payload.description is not None:
        threshold.description = payload.description
    threshold.updated_by = current_user.id

    await db.flush()
    await db.refresh(threshold)

    await log_action(
        db,
        action="THRESHOLD_UPDATED",
        entity_type="threshold",
        user_id=current_user.id,
        entity_id=threshold.id,
        old_value=old_value,
        new_value={
            "name": threshold.name,
            "value": threshold.value,
            "description": threshold.description,
        },
        request=request,
    )

    return ThresholdResponse.model_validate(threshold)


@router.get(
    "/templates",
    response_model=list[TemplateResponse],
    summary="List reference document templates",
)
async def list_templates(
    _: User = Depends(require_role(UserRole.ADMIN)),
    redis_client: Redis = Depends(get_redis),
) -> list[TemplateResponse]:
    """List reference templates stored in the template library (placeholder metadata store)."""
    raw_entries = await redis_client.hgetall(TEMPLATE_REGISTRY_KEY)
    templates: list[TemplateResponse] = []
    for raw_json in raw_entries.values():
        try:
            templates.append(TemplateResponse.model_validate_json(raw_json))
        except Exception:
            logger.warning("Skipping malformed template registry entry", exc_info=True)
    templates.sort(key=lambda item: item.created_at, reverse=True)
    return templates


@router.post(
    "/templates",
    response_model=TemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a reference template",
)
async def upload_template(
    request: Request,
    file: UploadFile = File(..., description="Reference template file (PDF or image)"),
    document_type: str = Form(default="other", max_length=64),
    name: Optional[str] = Form(default=None, max_length=255),
    description: Optional[str] = Form(default=None, max_length=1000),
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> TemplateResponse:
    """Validate and store a reference document template in MinIO and Redis registry."""
    mime_type = (file.content_type or "").lower()
    if mime_type not in document_service.ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported template MIME type '{mime_type}'. Allowed: "
                + ", ".join(sorted(document_service.ALLOWED_MIME_TYPES))
            ),
        )

    max_bytes = settings.max_upload_size_bytes
    content = await file.read(max_bytes + 1)
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Template file is empty",
        )
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Template exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB",
        )

    template_id = str(uuid4())
    safe_filename = document_service.sanitize_filename(file.filename)
    storage_path = f"templates/{template_id}/{safe_filename}"
    bucket_name = settings.MINIO_BUCKET
    sha256_hash = hashlib.sha256(content).hexdigest()

    minio_client = document_service.get_minio_client()
    try:
        await asyncio.to_thread(
            document_service.put_object_sync,
            minio_client,
            bucket_name,
            storage_path,
            content,
            mime_type,
        )
    except S3Error as exc:
        logger.exception("MinIO template upload failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Template object storage upload failed: {exc.code}",
        ) from exc

    template = TemplateResponse(
        id=template_id,
        name=(name.strip() if name and name.strip() else safe_filename),
        document_type=document_type.strip().lower(),
        original_filename=safe_filename,
        mime_type=mime_type,
        file_size_bytes=len(content),
        sha256_hash=sha256_hash,
        storage_path=storage_path,
        bucket=bucket_name,
        description=description.strip() if description and description.strip() else None,
        uploaded_by=str(current_user.id),
        created_at=datetime.now(timezone.utc),
    )

    try:
        await redis_client.hset(
            TEMPLATE_REGISTRY_KEY, template_id, template.model_dump_json()
        )
    except Exception:
        await asyncio.to_thread(
            document_service.remove_object_sync,
            minio_client,
            bucket_name,
            storage_path,
        )
        raise

    await log_action(
        db,
        action="TEMPLATE_UPLOADED",
        entity_type="template",
        user_id=current_user.id,
        entity_id=template_id,
        new_value={
            "name": template.name,
            "document_type": template.document_type,
            "storage_path": template.storage_path,
            "sha256_hash": template.sha256_hash,
        },
        request=request,
    )

    return template


@router.delete(
    "/templates/{template_id}",
    response_model=MessageResponse,
    summary="Remove a template from the library",
)
async def delete_template(
    template_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> MessageResponse:
    """Remove a reference template from MinIO storage and Redis registry."""
    template_key = str(template_id)
    raw_json = await redis_client.hget(TEMPLATE_REGISTRY_KEY, template_key)
    if not raw_json:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template {template_id} not found",
        )

    metadata = json.loads(raw_json)
    bucket_name = metadata.get("bucket") or settings.MINIO_BUCKET
    storage_path = metadata.get("storage_path")

    if storage_path:
        minio_client = document_service.get_minio_client()
        try:
            await asyncio.to_thread(
                document_service.remove_object_sync,
                minio_client,
                bucket_name,
                storage_path,
            )
        except S3Error as exc:
            logger.exception("MinIO template deletion failed for %s", template_id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Template object storage deletion failed: {exc.code}",
            ) from exc

    await redis_client.hdel(TEMPLATE_REGISTRY_KEY, template_key)

    await log_action(
        db,
        action="TEMPLATE_DELETED",
        entity_type="template",
        user_id=current_user.id,
        entity_id=template_key,
        old_value={
            "name": metadata.get("name"),
            "storage_path": storage_path,
        },
        request=request,
    )

    return MessageResponse(
        message="Template removed successfully",
        detail={"template_id": template_key},
    )


@router.get(
    "/audit-logs",
    response_model=PaginatedResponse[AuditLogResponse],
    summary="Search audit logs",
)
async def search_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user_id: Optional[UUID] = Query(default=None),
    application_id: Optional[UUID] = Query(default=None),
    action: Optional[str] = Query(default=None, max_length=100),
    entity_type: Optional[str] = Query(default=None, max_length=100),
    entity_id: Optional[str] = Query(default=None, max_length=128),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AuditLogResponse]:
    """Search paginated immutable audit log entries by user, action, entity, or date range."""
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from must be earlier than or equal to date_to",
        )

    stmt = select(AuditLog)
    if user_id is not None:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if application_id is not None:
        stmt = stmt.where(AuditLog.application_id == application_id)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip())
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id.strip())
    if date_from is not None:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(AuditLog.created_at <= date_to)

    total_result = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(total_result.scalar_one() or 0)

    offset = (page - 1) * page_size
    logs_result = await db.execute(
        stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(page_size)
    )
    items = [AuditLogResponse.model_validate(row) for row in logs_result.scalars().all()]
    return PaginatedResponse.create(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/analytics",
    response_model=AnalyticsResponse,
    summary="Get portal analytics summary",
)
async def get_analytics(
    period_start: Optional[datetime] = Query(default=None),
    period_end: Optional[datetime] = Query(default=None),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> AnalyticsResponse:
    """Compute operational volume, approval/review/rejection rates, risk, and flag counts."""
    if period_start is not None and period_end is not None and period_start > period_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="period_start must be earlier than or equal to period_end",
        )

    app_filters = []
    doc_filters = []
    flag_filters = []
    if period_start is not None:
        app_filters.append(Application.created_at >= period_start)
        doc_filters.append(Document.created_at >= period_start)
        flag_filters.append(Flag.created_at >= period_start)
    if period_end is not None:
        app_filters.append(Application.created_at <= period_end)
        doc_filters.append(Document.created_at <= period_end)
        flag_filters.append(Flag.created_at <= period_end)

    status_rows = (
        await db.execute(
            select(Application.status, func.count(Application.id))
            .where(*app_filters)
            .group_by(Application.status)
        )
    ).all()

    applications_by_status: dict[str, int] = {
        normalize_value(status_val): int(cnt) for status_val, cnt in status_rows
    }
    total_applications = sum(applications_by_status.values())

    if total_applications > 0:
        auto_verified_rate = round(
            applications_by_status.get(ApplicationStatus.AUTO_VERIFIED.value, 0)
            / total_applications,
            4,
        )
        needs_review_rate = round(
            applications_by_status.get(ApplicationStatus.NEEDS_REVIEW.value, 0)
            / total_applications,
            4,
        )
        rejection_rate = round(
            applications_by_status.get(ApplicationStatus.REJECTED.value, 0)
            / total_applications,
            4,
        )
    else:
        auto_verified_rate = 0.0
        needs_review_rate = 0.0
        rejection_rate = 0.0

    avg_risk_raw = (
        await db.execute(
            select(func.avg(Application.risk_score)).where(
                *app_filters, Application.risk_score.is_not(None)
            )
        )
    ).scalar_one()
    average_risk_score = round(float(avg_risk_raw), 4) if avg_risk_raw is not None else None

    avg_proc_raw = (
        await db.execute(
            select(
                func.avg(
                    func.extract(
                        "epoch", Application.completed_at - Application.submitted_at
                    )
                )
            ).where(
                *app_filters,
                Application.submitted_at.is_not(None),
                Application.completed_at.is_not(None),
            )
        )
    ).scalar_one()
    average_processing_seconds = (
        round(float(avg_proc_raw), 2) if avg_proc_raw is not None else None
    )

    total_documents = int(
        (
            await db.execute(select(func.count(Document.id)).where(*doc_filters))
        ).scalar_one()
        or 0
    )

    open_flags_count = int(
        (
            await db.execute(
                select(func.count(Flag.id)).where(
                    *flag_filters,
                    Flag.status.in_([FlagStatus.OPEN, FlagStatus.ACKNOWLEDGED]),
                )
            )
        ).scalar_one()
        or 0
    )

    severity_rows = (
        await db.execute(
            select(Flag.severity, func.count(Flag.id))
            .where(*flag_filters)
            .group_by(Flag.severity)
        )
    ).all()
    flags_by_severity = {
        normalize_value(severity_val): int(cnt) for severity_val, cnt in severity_rows
    }

    fraud_clusters_count = int(
        (
            await db.execute(
                select(func.count(func.distinct(FraudLink.cluster_id))).where(
                    FraudLink.cluster_id.is_not(None)
                )
            )
        ).scalar_one()
        or 0
    )

    return AnalyticsResponse(
        total_applications=total_applications,
        applications_by_status=applications_by_status,
        auto_verified_rate=auto_verified_rate,
        needs_review_rate=needs_review_rate,
        rejection_rate=rejection_rate,
        average_risk_score=average_risk_score,
        average_processing_seconds=average_processing_seconds,
        total_documents=total_documents,
        open_flags_count=open_flags_count,
        flags_by_severity=flags_by_severity,
        fraud_clusters_count=fraud_clusters_count,
        period_start=period_start,
        period_end=period_end,
    )


@router.get(
    "/models",
    response_model=list[ModelVersionResponse],
    summary="List registered ML model versions",
)
async def list_model_versions(
    model_name: Optional[str] = Query(default=None, max_length=128),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> list[ModelVersionResponse]:
    """List registered ML model versions ordered by model name and recency."""
    stmt = select(ModelVersion)
    if model_name:
        stmt = stmt.where(ModelVersion.model_name == model_name.strip())
    result = await db.execute(
        stmt.order_by(ModelVersion.model_name.asc(), ModelVersion.created_at.desc())
    )
    return [ModelVersionResponse.model_validate(row) for row in result.scalars().all()]


@router.post(
    "/models/{model_id}/promote",
    response_model=ModelVersionResponse,
    summary="Promote a model version to active",
)
async def promote_model_version(
    model_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> ModelVersionResponse:
    """Promote the selected model version to active and deactivate sibling versions."""
    result = await db.execute(
        select(ModelVersion).where(ModelVersion.id == model_id)
    )
    model_version = result.scalar_one_or_none()
    if model_version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model version {model_id} not found",
        )

    if model_version.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Model '{model_version.model_name}' version '{model_version.version}' "
                "is already active"
            ),
        )

    await db.execute(
        update(ModelVersion)
        .where(
            ModelVersion.model_name == model_version.model_name,
            ModelVersion.id != model_version.id,
            ModelVersion.is_active.is_(True),
        )
        .values(is_active=False)
    )

    model_version.is_active = True
    model_version.promoted_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(model_version)

    await log_action(
        db,
        action="MODEL_PROMOTED",
        entity_type="model_version",
        user_id=current_user.id,
        entity_id=model_version.id,
        new_value={
            "model_name": model_version.model_name,
            "version": model_version.version,
            "mlflow_run_id": model_version.mlflow_run_id,
            "is_active": True,
        },
        request=request,
    )

    return ModelVersionResponse.model_validate(model_version)

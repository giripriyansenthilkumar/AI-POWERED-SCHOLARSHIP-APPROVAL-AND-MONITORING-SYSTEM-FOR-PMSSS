"""Document upload, inspection, preview, download, and reprocessing API routes."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_active_user, require_role
from app.models.user import User, UserRole
from app.schemas.common import MessageResponse
from app.schemas.document import (
    DocumentDetailResponse,
    DocumentResponse,
    SimilarityScoreResponse,
    TamperResultResponse,
    ValidationSummaryResponse,
)
from app.schemas.extraction import ExtractionResponse
from app.schemas.flag import FlagResponse
from app.services import document_service, notification_service
from app.services.application_service import (
    normalize_role,
    normalize_value,
    verify_application_access,
)
from app.services.audit_service import log_action
from app.services.notification_service import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["documents"])


def _infer_preview_media_type(object_key: str) -> str:
    """Infer MIME type from a preprocessed preview object key suffix."""
    lower = object_key.lower()
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".webp"):
        return "image/webp"
    if lower.endswith(".pdf"):
        return "application/pdf"
    return "image/png"


def _sanitize_flags_for_role(flags: list[Any], role: str) -> list[FlagResponse]:
    """Serialize flags and redact internal reviewer fields for applicants."""
    items: list[FlagResponse] = []
    for flag in flags:
        serialized = FlagResponse.model_validate(flag)
        if role == "applicant":
            serialized = serialized.model_copy(
                update={
                    "evidence": None,
                    "resolved_by": None,
                    "resolution_note": None,
                }
            )
        items.append(serialized)
    return items


@router.post(
    "/applications/{application_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document to an application",
)
async def upload_document(
    application_id: UUID,
    request: Request,
    file: UploadFile = File(..., description="Document file (PDF or image)"),
    document_type: str = Form(
        default="other",
        max_length=64,
        description="Document category (e.g. id_proof, income_proof, admission_letter, other)",
    ),
    current_user: User = Depends(require_role(UserRole.APPLICANT, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    """Validate MIME/size, hash SHA-256, upload to MinIO, and record document metadata."""
    document = await document_service.upload_document(
        db=db,
        application_id=application_id,
        current_user=current_user,
        file=file,
        document_type=document_type,
    )

    await log_action(
        db,
        action="DOCUMENT_UPLOADED",
        entity_type="document",
        user_id=current_user.id,
        application_id=application_id,
        entity_id=document.id,
        new_value={
            "original_filename": document.original_filename,
            "document_type": document.document_type,
            "mime_type": document.mime_type,
            "file_size_bytes": document.file_size_bytes,
            "sha256_hash": document.sha256_hash,
            "status": normalize_value(document.status),
        },
        request=request,
    )

    return DocumentResponse.model_validate(document)


@router.get(
    "/applications/{application_id}/documents",
    response_model=list[DocumentResponse],
    summary="List documents for an application",
)
async def list_application_documents(
    application_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentResponse]:
    """Return all uploaded documents attached to the specified application."""
    documents = await document_service.list_documents(db, application_id, current_user)
    return [DocumentResponse.model_validate(doc) for doc in documents]


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get document detail",
)
async def get_document_detail(
    document_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentDetailResponse:
    """Return document metadata alongside extractions, validations, flags, and forensics."""
    document = await document_service.get_document(
        db, document_id, include_relations=True
    )
    verify_application_access(document.application, current_user)

    role = normalize_role(current_user.role)
    base = DocumentResponse.model_validate(document)
    return DocumentDetailResponse(
        **base.model_dump(),
        extractions=[
            ExtractionResponse.model_validate(item) for item in document.extractions
        ],
        validations=[
            ValidationSummaryResponse.model_validate(item)
            for item in document.validations
        ],
        flags=_sanitize_flags_for_role(document.flags, role),
        tamper_results=[
            TamperResultResponse.model_validate(item) for item in document.tamper_results
        ],
        similarity_scores=[
            SimilarityScoreResponse.model_validate(item)
            for item in document.similarity_scores
        ],
        download_url=f"/api/v1/documents/{document.id}/file",
    )


@router.get(
    "/documents/{document_id}/file",
    response_model=None,
    responses={
        200: {
            "description": "Original uploaded document file stream",
            "content": {"application/octet-stream": {}},
        }
    },
    summary="Download original document file",
)
async def download_document_file(
    document_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Stream the original uploaded file from MinIO object storage."""
    document = await document_service.get_document(db, document_id)
    verify_application_access(document.application, current_user)

    bucket_name = (document.metadata_ or {}).get("bucket")
    file_stream = await document_service.get_file_from_minio(
        document.storage_path, bucket_name=bucket_name
    )
    headers = {
        "Content-Disposition": f'inline; filename="{document.original_filename}"'
    }
    return StreamingResponse(
        file_stream,
        media_type=document.mime_type or "application/octet-stream",
        headers=headers,
    )


@router.get(
    "/documents/{document_id}/preview",
    response_model=None,
    responses={
        200: {
            "description": "Preprocessed document preview image stream",
            "content": {"image/png": {}},
        }
    },
    summary="Download preprocessed document preview",
)
async def download_document_preview(
    document_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Stream the preprocessed preview image from MinIO object storage."""
    document = await document_service.get_document(db, document_id)
    verify_application_access(document.application, current_user)

    preview_key = document_service.resolve_preview_storage_key(document)
    if not preview_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preprocessed preview is not available for this document yet",
        )

    bucket_name = (document.metadata_ or {}).get("bucket")
    preview_stream = await document_service.get_file_from_minio(
        preview_key, bucket_name=bucket_name
    )
    return StreamingResponse(
        preview_stream,
        media_type=_infer_preview_media_type(preview_key),
        headers={"Content-Disposition": f'inline; filename="preview_{document.id}.png"'},
    )


@router.delete(
    "/documents/{document_id}",
    response_model=MessageResponse,
    summary="Delete a document prior to submission",
)
async def delete_document(
    document_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(UserRole.APPLICANT, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an uploaded document from a ``DRAFT`` application and MinIO storage."""
    document = await document_service.delete_document(db, document_id, current_user)

    await log_action(
        db,
        action="DOCUMENT_DELETED",
        entity_type="document",
        user_id=current_user.id,
        application_id=document.application_id,
        entity_id=document.id,
        old_value={
            "original_filename": document.original_filename,
            "sha256_hash": document.sha256_hash,
            "storage_path": document.storage_path,
        },
        request=request,
    )

    return MessageResponse(
        message="Document deleted successfully",
        detail={"document_id": str(document_id)},
    )


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentResponse,
    summary="Re-trigger processing for a document",
)
async def reprocess_document(
    document_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(UserRole.OFFICER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> DocumentResponse:
    """Re-enqueue a document's application through the verification pipeline (officer/admin)."""
    document = await document_service.reprocess_document(db, document_id, current_user)

    await log_action(
        db,
        action="DOCUMENT_REPROCESS_TRIGGERED",
        entity_type="document",
        user_id=current_user.id,
        application_id=document.application_id,
        entity_id=document.id,
        new_value={"status": normalize_value(document.status)},
        request=request,
        commit=True,
    )

    try:
        await notification_service.publish_application_event(
            redis_client,
            document.application_id,
            "document.reprocessing",
            {
                "document_id": str(document.id),
                "status": normalize_value(document.status),
            },
        )
    except Exception:
        logger.warning(
            "Failed publishing SSE reprocess event for document %s",
            document.id,
            exc_info=True,
        )

    return DocumentResponse.model_validate(document)

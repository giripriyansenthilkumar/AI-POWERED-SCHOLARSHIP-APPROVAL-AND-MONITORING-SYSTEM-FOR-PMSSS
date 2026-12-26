"""Business logic for document upload, MinIO object storage, and reprocessing."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from minio import Minio
from minio.error import S3Error
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models.application import ApplicationStatus
from app.models.document import Document, DocumentStatus
from app.models.user import User
from app.services.application_service import (
    get_application,
    is_withdrawn,
    normalize_role,
    normalize_value,
    verify_application_access,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

ALLOWED_MIME_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "image/jpeg",
        "image/png",
        "image/tiff",
        "image/webp",
    }
)

UPLOADABLE_APPLICATION_STATUSES = {
    ApplicationStatus.DRAFT.value,
    ApplicationStatus.CORRECTION_REQUESTED.value,
}
DELETABLE_APPLICATION_STATUSES = {ApplicationStatus.DRAFT.value}


def get_minio_client() -> Minio:
    """Instantiate a MinIO S3 client from application settings."""
    return Minio(
        settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=settings.MINIO_SECURE,
    )


def ensure_bucket_exists(client: Minio, bucket_name: str) -> None:
    """Create the target MinIO bucket if it does not already exist."""
    if not client.bucket_exists(bucket_name):
        client.make_bucket(bucket_name)


def sanitize_filename(filename: Optional[str]) -> str:
    """Strip path segments and unsafe characters from an uploaded filename."""
    raw_name = Path(filename or "document").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
    return cleaned or "document"


def put_object_sync(
    client: Minio,
    bucket_name: str,
    object_key: str,
    data: bytes,
    content_type: str,
) -> None:
    """Synchronously ensure bucket existence and upload bytes to MinIO."""
    ensure_bucket_exists(client, bucket_name)
    client.put_object(
        bucket_name=bucket_name,
        object_name=object_key,
        data=io.BytesIO(data),
        length=len(data),
        content_type=content_type,
    )


def remove_object_sync(client: Minio, bucket_name: str, object_key: str) -> None:
    """Synchronously remove an object from MinIO, ignoring missing keys."""
    try:
        client.remove_object(bucket_name, object_key)
    except S3Error as exc:
        if exc.code not in {"NoSuchKey", "NoSuchBucket"}:
            raise


def _open_minio_object_sync(client: Minio, bucket_name: str, object_key: str):
    """Fetch a streaming response handle from MinIO."""
    return client.get_object(bucket_name, object_key)


def _iter_minio_response(response) -> Iterator[bytes]:
    """Yield chunks from a MinIO HTTPResponse and always release the connection."""
    try:
        for chunk in response.stream(amt=64 * 1024):
            yield chunk
    finally:
        response.close()
        response.release_conn()


def resolve_preview_storage_key(document: Document) -> Optional[str]:
    """Resolve the MinIO key for a document's preprocessed preview image."""
    metadata = document.metadata_ or {}
    for key in ("preprocessed_path", "preprocessed_key", "preview_object_key"):
        if metadata.get(key):
            return str(metadata[key])
    if document.preprocessing_status and document.preprocessing_status.upper() != "PENDING":
        return f"preprocessed/{document.application_id}/{document.id}.png"
    return None


async def upload_document(
    db: AsyncSession,
    application_id: UUID,
    current_user: User,
    file: UploadFile,
    document_type: str,
) -> Document:
    """Validate, hash, upload to MinIO, and persist a document record."""
    application = await get_application(db, application_id, include_relations=False)

    role = normalize_role(current_user.role)
    if role != "admin" and application.applicant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to upload documents for this application",
        )

    app_status = normalize_value(application.status).upper()
    if is_withdrawn(application) or app_status not in UPLOADABLE_APPLICATION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot upload documents when application is in '{app_status}' status",
        )

    mime_type = (file.content_type or "").lower()
    if mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file type '{mime_type}'. Allowed types: "
                + ", ".join(sorted(ALLOWED_MIME_TYPES))
            ),
        )

    max_bytes = settings.max_upload_size_bytes
    content = await file.read(max_bytes + 1)
    file_size = len(content)
    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )
    if file_size > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB",
        )

    sha256_hash = hashlib.sha256(content).hexdigest()
    safe_filename = sanitize_filename(file.filename)
    doc_id = uuid4()
    bucket_name = settings.MINIO_BUCKET
    storage_path = f"applications/{application_id}/documents/{doc_id}/{safe_filename}"

    minio_client = get_minio_client()
    try:
        await asyncio.to_thread(
            put_object_sync,
            minio_client,
            bucket_name,
            storage_path,
            content,
            mime_type,
        )
    except S3Error as exc:
        logger.exception("MinIO upload failed for application %s", application_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Object storage upload failed: {exc.code}",
        ) from exc

    quality_placeholder = {
        "blur_score": None,
        "glare_score": None,
        "crop_score": None,
        "overall_quality": None,
        "status": "pending",
    }

    document = Document(
        id=doc_id,
        application_id=application_id,
        document_type=document_type.strip().lower(),
        original_filename=safe_filename,
        mime_type=mime_type,
        file_size_bytes=file_size,
        storage_path=storage_path,
        sha256_hash=sha256_hash,
        quality_scores=quality_placeholder,
        preprocessing_status="PENDING",
        status=DocumentStatus.UPLOADED,
        metadata_={"bucket": bucket_name},
    )

    try:
        db.add(document)
        await db.flush()
        await db.refresh(document)
    except Exception:
        await asyncio.to_thread(remove_object_sync, minio_client, bucket_name, storage_path)
        raise

    return document


async def get_document(
    db: AsyncSession,
    document_id: UUID,
    *,
    include_relations: bool = False,
) -> Document:
    """Fetch a document by ID, optionally eager-loading analysis relations."""
    stmt = (
        select(Document)
        .options(selectinload(Document.application))
        .where(Document.id == document_id)
    )
    if include_relations:
        stmt = stmt.options(
            selectinload(Document.extractions),
            selectinload(Document.validations),
            selectinload(Document.flags),
            selectinload(Document.tamper_results),
            selectinload(Document.similarity_scores),
        )

    result = await db.execute(stmt)
    document = result.scalar_one_or_none()
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {document_id} not found",
        )
    return document


async def list_documents(
    db: AsyncSession,
    application_id: UUID,
    current_user: User,
) -> list[Document]:
    """List all documents attached to an application after checking access."""
    application = await get_application(db, application_id, include_relations=False)
    verify_application_access(application, current_user)

    stmt = (
        select(Document)
        .where(Document.application_id == application_id)
        .order_by(Document.created_at.asc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def delete_document(
    db: AsyncSession,
    document_id: UUID,
    current_user: User,
) -> Document:
    """Delete a document before application submission and remove its MinIO objects."""
    document = await get_document(db, document_id, include_relations=False)
    application = document.application

    role = normalize_role(current_user.role)
    if role != "admin" and application.applicant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to delete this document",
        )

    app_status = normalize_value(application.status).upper()
    if is_withdrawn(application) or app_status not in DELETABLE_APPLICATION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Documents can only be deleted before the application is submitted",
        )

    bucket_name = (document.metadata_ or {}).get("bucket") or settings.MINIO_BUCKET
    minio_client = get_minio_client()
    try:
        await asyncio.to_thread(
            remove_object_sync,
            minio_client,
            bucket_name,
            document.storage_path,
        )
        preview_key = resolve_preview_storage_key(document)
        if preview_key:
            await asyncio.to_thread(
                remove_object_sync,
                minio_client,
                bucket_name,
                preview_key,
            )
    except S3Error as exc:
        logger.exception("Failed deleting MinIO object for document %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Object storage deletion failed: {exc.code}",
        ) from exc

    await db.delete(document)
    await db.flush()
    return document


async def get_file_from_minio(
    object_key: str,
    bucket_name: Optional[str] = None,
) -> Iterator[bytes]:
    """Open a streaming iterator for an object stored in MinIO.

    Raises:
        HTTPException: 404 if the object is absent, 502 on unexpected MinIO errors.
    """
    resolved_bucket = bucket_name or settings.MINIO_BUCKET
    minio_client = get_minio_client()
    try:
        response = await asyncio.to_thread(
            _open_minio_object_sync,
            minio_client,
            resolved_bucket,
            object_key,
        )
    except S3Error as exc:
        if exc.code in {"NoSuchKey", "NoSuchBucket"}:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Requested file was not found in storage",
            ) from exc
        logger.exception("MinIO retrieval failed for %s/%s", resolved_bucket, object_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Object storage retrieval failed: {exc.code}",
        ) from exc

    return _iter_minio_response(response)


async def reprocess_document(
    db: AsyncSession,
    document_id: UUID,
    current_user: User,
) -> Document:
    """Re-trigger the verification pipeline for a document (officer/admin only)."""
    role = normalize_role(current_user.role)
    if role not in {"officer", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only officers and admins can reprocess documents",
        )

    document = await get_document(db, document_id, include_relations=False)
    app_status = normalize_value(document.application.status).upper()
    if is_withdrawn(document.application) or app_status == ApplicationStatus.DRAFT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reprocess document while application is '{app_status}'",
        )

    document.status = DocumentStatus.PROCESSING
    document.preprocessing_status = "PENDING"
    await db.commit()
    await db.refresh(document)

    try:
        celery_app.send_task(
            "app.workers.pipeline.process_application",
            args=[str(document.application_id)],
            queue="cpu",
        )
    except Exception:
        logger.exception(
            "Failed to enqueue reprocess task for document %s",
            document.id,
        )

    return document

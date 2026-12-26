"""Celery application configuration and shared worker infrastructure helpers."""

from __future__ import annotations

import asyncio
import enum
import json
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Callable, Coroutine
from urllib.parse import urlparse

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import delete as sa_delete, inspect as sa_inspect, select as sa_select, update as sa_update
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

logger = logging.getLogger(__name__)


class _FallbackSettings:
    """Fallback settings loaded from environment when app.core.config is absent."""

    APP_NAME: str = os.getenv("APP_NAME", "AI Approval Process Portal")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://portal:portal@postgres:5432/approval_portal",
    )
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://redis:6379/0")
    MINIO_ENDPOINT: str = os.getenv("MINIO_ENDPOINT", "minio:9000")
    MINIO_ACCESS_KEY: str = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    MINIO_SECRET_KEY: str = os.getenv("MINIO_SECRET_KEY", "minioadmin")
    MINIO_BUCKET: str = os.getenv("MINIO_BUCKET", "documents")
    MINIO_SECURE: bool = os.getenv("MINIO_SECURE", "false").lower() == "true"
    MLFLOW_TRACKING_URI: str = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "15"))
    MODEL_DIR: str = os.getenv("MODEL_DIR", "/app/ml/models")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    AUTO_VERIFY_THRESHOLD: float = float(os.getenv("AUTO_VERIFY_THRESHOLD", "0.25"))
    REJECT_THRESHOLD: float = float(os.getenv("REJECT_THRESHOLD", "0.70"))
    TEMP_RETENTION_HOURS: int = int(os.getenv("TEMP_RETENTION_HOURS", "24"))


def get_settings() -> Any:
    """Return application settings, falling back to environment variables."""
    try:
        from app.core.config import settings as app_settings

        return app_settings
    except ImportError:
        return _FallbackSettings()


settings = get_settings()


def _resolve_redis_url() -> str:
    return getattr(settings, "REDIS_URL", None) or os.getenv(
        "REDIS_URL", "redis://redis:6379/0"
    )


BROKER_URL = os.getenv("CELERY_BROKER_URL", _resolve_redis_url())
RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", _resolve_redis_url())

celery_app = Celery(
    "approval_portal",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    include=[
        "app.workers.cpu_tasks",
        "app.workers.gpu_tasks",
        "app.workers.pipeline",
    ],
)

celery_app.conf.update(
    # Serialization
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    event_serializer="json",
    # Timezone
    timezone="UTC",
    enable_utc=True,
    # Routing
    task_default_queue="cpu",
    task_routes={
        "app.workers.cpu_tasks.*": {"queue": "cpu"},
        "app.workers.gpu_tasks.*": {"queue": "gpu"},
        "app.workers.pipeline.*": {"queue": "cpu"},
    },
    # Reliability & Retry Policies
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    result_expires=86400,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
    task_default_retry_delay=10,
    task_annotations={
        "*": {
            "max_retries": 3,
            "default_retry_delay": 10,
        },
        "app.workers.gpu_tasks.*": {
            "max_retries": 2,
            "default_retry_delay": 15,
            "soft_time_limit": 600,
            "time_limit": 660,
        },
    },
    # Time limits (seconds)
    task_soft_time_limit=300,
    task_time_limit=360,
    # Periodic Beat Schedule
    beat_schedule={
        "cleanup-stale-temp-artifacts": {
            "task": "app.workers.cpu_tasks.cleanup_stale_artifacts",
            "schedule": crontab(minute=0, hour="*/6"),
            "options": {"queue": "cpu"},
        },
        "cleanup-stalled-applications": {
            "task": "app.workers.cpu_tasks.cleanup_stalled_applications",
            "schedule": crontab(minute=30, hour=2),
            "options": {"queue": "cpu"},
        },
    },
)

celery_app.autodiscover_tasks(
    ["app.workers.cpu_tasks", "app.workers.gpu_tasks"],
    related_name=None,
)

# Standard Celery alias
app = celery_app


def get_async_database_url() -> str:
    """Resolve an asyncpg SQLAlchemy database URL for worker tasks."""
    raw_url = getattr(settings, "DATABASE_URL", "") or os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://portal:portal@postgres:5432/approval_portal",
    )
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+asyncpg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if "+psycopg2" in raw_url:
        return raw_url.replace("+psycopg2", "+asyncpg")
    return raw_url


def _run_async(coro_factory: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
    """Run an async coroutine safely from sync Celery tasks (even inside an active loop)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(lambda: asyncio.run(coro_factory())).result()


def run_in_db_session(fn: Callable[[AsyncSession], Coroutine[Any, Any, Any]]) -> Any:
    """Execute an async DB callback inside a freshly pooled asyncpg session and commit."""

    async def _runner() -> Any:
        engine = create_async_engine(
            get_async_database_url(),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
            autocommit=False,
        )
        try:
            async with session_factory() as session:
                try:
                    result = await fn(session)
                    await session.commit()
                    return result
                except Exception:
                    await session.rollback()
                    raise
        finally:
            await engine.dispose()

    return _run_async(_runner)


@lru_cache(maxsize=1)
def _get_model_map() -> dict[str, type[Any]]:
    """Lazy-load SQLAlchemy ORM models keyed by table name."""
    from app.models import (
        Application,
        AuditLog,
        Decision,
        Document,
        Embedding,
        Extraction,
        Flag,
        FraudLink,
        Match,
        ModelVersion,
        SimilarityScore,
        TamperResult,
        Threshold,
        User,
        Validation,
    )

    models = [
        Application,
        AuditLog,
        Decision,
        Document,
        Embedding,
        Extraction,
        Flag,
        FraudLink,
        Match,
        ModelVersion,
        SimilarityScore,
        TamperResult,
        Threshold,
        User,
        Validation,
    ]
    return {model.__tablename__: model for model in models}


def _get_model_for_table(table_name: str) -> type[Any]:
    model_cls = _get_model_map().get(table_name)
    if model_cls is None:
        raise KeyError(f"Unknown ORM table name: {table_name}")
    return model_cls


def _serialize_val(val: Any) -> Any:
    if isinstance(val, enum.Enum):
        return val.value
    if isinstance(val, uuid.UUID):
        return str(val)
    if hasattr(val, "tolist") and callable(val.tolist):
        return [float(x) for x in val.tolist()]
    return val


def _model_to_dict(obj: Any) -> dict[str, Any]:
    """Serialize an ORM instance into a plain dictionary, aliasing DB column names."""
    mapper = sa_inspect(type(obj))
    data: dict[str, Any] = {}
    for attr in mapper.column_attrs:
        key = attr.key
        val = _serialize_val(getattr(obj, key))
        data[key] = val
        for col in attr.columns:
            if col.name != key:
                data[col.name] = val
    return data


def _resolve_attr_key(model_cls: type[Any], field_name: str) -> str | None:
    mapper = sa_inspect(model_cls)
    if field_name in mapper.column_attrs:
        return field_name
    for attr in mapper.column_attrs:
        for col in attr.columns:
            if col.name == field_name:
                return attr.key
    return None


def _coerce_value(model_cls: type[Any], attr_key: str, value: Any) -> Any:
    if value is None:
        return None
    mapper = sa_inspect(model_cls)
    col = mapper.column_attrs[attr_key].columns[0]
    col_type = col.type

    enum_cls = getattr(col_type, "enum_class", None)
    if enum_cls is not None:
        if isinstance(value, enum_cls):
            return value
        return enum_cls(str(value).upper() if isinstance(value, str) else value)

    if isinstance(col_type, PGUUID) or getattr(col_type, "as_uuid", False):
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))

    return value


def ensure_uuid(value: str | uuid.UUID) -> uuid.UUID:
    """Convert any identifier string into a valid UUID (deterministic UUIDv5 fallback)."""
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_DNS, str(value))


def fetch_one(table_name: str, **filters: Any) -> dict[str, Any] | None:
    """Fetch a single ORM row serialized as a dictionary."""
    model_cls = _get_model_for_table(table_name)

    async def _op(session: AsyncSession) -> dict[str, Any] | None:
        stmt = sa_select(model_cls)
        for key, val in filters.items():
            attr_key = _resolve_attr_key(model_cls, key)
            if attr_key is not None:
                coerced = _coerce_value(model_cls, attr_key, val)
                stmt = stmt.where(getattr(model_cls, attr_key) == coerced)
        row = (await session.execute(stmt.limit(1))).scalar_one_or_none()
        return _model_to_dict(row) if row is not None else None

    return run_in_db_session(_op)


def fetch_all(table_name: str, **filters: Any) -> list[dict[str, Any]]:
    """Fetch matching ORM rows serialized as dictionaries."""
    model_cls = _get_model_for_table(table_name)

    async def _op(session: AsyncSession) -> list[dict[str, Any]]:
        stmt = sa_select(model_cls)
        for key, val in filters.items():
            attr_key = _resolve_attr_key(model_cls, key)
            if attr_key is not None:
                coerced = _coerce_value(model_cls, attr_key, val)
                stmt = stmt.where(getattr(model_cls, attr_key) == coerced)
        rows = (await session.execute(stmt)).scalars().all()
        return [_model_to_dict(row) for row in rows]

    return run_in_db_session(_op)


def update_row(table_name: str, row_id: str, values: dict[str, Any]) -> None:
    """Update an ORM row by primary key `id`, coercing enums/UUIDs safely."""
    model_cls = _get_model_for_table(table_name)
    pk_id = _coerce_value(model_cls, "id", row_id)

    payload: dict[str, Any] = {}
    for key, val in values.items():
        attr_key = _resolve_attr_key(model_cls, key)
        if attr_key is not None and attr_key != "id":
            payload[attr_key] = _coerce_value(model_cls, attr_key, val)

    if _resolve_attr_key(model_cls, "updated_at") is not None and "updated_at" not in payload:
        payload["updated_at"] = datetime.now(timezone.utc)

    if not payload:
        return

    async def _op(session: AsyncSession) -> None:
        stmt = sa_update(model_cls).where(model_cls.id == pk_id).values(**payload)
        await session.execute(stmt)

    run_in_db_session(_op)


def update_document_metadata(
    document_id: str,
    metadata_updates: dict[str, Any] | None = None,
    **column_updates: Any,
) -> None:
    """Atomically merge keys into `documents.metadata` alongside column updates."""
    from app.models.document import Document

    pk_id = ensure_uuid(document_id)

    async def _op(session: AsyncSession) -> None:
        doc = await session.get(Document, pk_id)
        if doc is None:
            raise ValueError(f"Document {document_id} not found")
        if metadata_updates:
            merged = dict(doc.metadata_ or {})
            merged.update(metadata_updates)
            doc.metadata_ = merged
        for key, val in column_updates.items():
            attr_key = _resolve_attr_key(Document, key)
            if attr_key is not None and attr_key not in {"id", "metadata_"}:
                setattr(doc, attr_key, _coerce_value(Document, attr_key, val))
        doc.updated_at = datetime.now(timezone.utc)

    run_in_db_session(_op)


def insert_rows(table_name: str, rows: list[dict[str, Any]]) -> None:
    """Insert one or more ORM rows into `table_name`, auto-filling UUID/timestamps."""
    if not rows:
        return
    model_cls = _get_model_for_table(table_name)
    now = datetime.now(timezone.utc)

    instances: list[Any] = []
    for row in rows:
        kwargs: dict[str, Any] = {}
        for key, val in row.items():
            attr_key = _resolve_attr_key(model_cls, key)
            if attr_key is not None:
                kwargs[attr_key] = _coerce_value(model_cls, attr_key, val)
        if "id" not in kwargs and _resolve_attr_key(model_cls, "id") is not None:
            kwargs["id"] = uuid.uuid4()
        if "created_at" not in kwargs and _resolve_attr_key(model_cls, "created_at") is not None:
            kwargs["created_at"] = now
        if "updated_at" not in kwargs and _resolve_attr_key(model_cls, "updated_at") is not None:
            kwargs["updated_at"] = now
        instances.append(model_cls(**kwargs))

    async def _op(session: AsyncSession) -> None:
        session.add_all(instances)

    run_in_db_session(_op)


def delete_rows(table_name: str, **filters: Any) -> int:
    """Delete matching rows from `table_name` for idempotent task re-runs."""
    model_cls = _get_model_for_table(table_name)

    async def _op(session: AsyncSession) -> int:
        stmt = sa_delete(model_cls)
        for key, val in filters.items():
            attr_key = _resolve_attr_key(model_cls, key)
            if attr_key is not None:
                coerced = _coerce_value(model_cls, attr_key, val)
                stmt = stmt.where(getattr(model_cls, attr_key) == coerced)
        res = await session.execute(stmt)
        return int(res.rowcount or 0)

    return run_in_db_session(_op)


@lru_cache(maxsize=1)
def get_minio_client() -> Any:
    """Create and cache a MinIO client from worker settings."""
    from minio import Minio

    endpoint = getattr(settings, "MINIO_ENDPOINT", "minio:9000")
    if "://" in endpoint:
        parsed = urlparse(endpoint)
        endpoint = parsed.netloc
        secure = parsed.scheme == "https"
    else:
        secure = bool(getattr(settings, "MINIO_SECURE", False))

    return Minio(
        endpoint,
        access_key=getattr(settings, "MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=getattr(settings, "MINIO_SECRET_KEY", "minioadmin"),
        secure=secure,
    )


def get_minio_bucket() -> str:
    """Return configured MinIO bucket name."""
    return getattr(settings, "MINIO_BUCKET", "documents")


def download_from_minio(object_key: str, bucket: str | None = None) -> bytes:
    """Download raw object bytes from MinIO, or read from local filesystem if local path."""
    if os.path.isabs(object_key) and os.path.exists(object_key):
        with open(object_key, "rb") as fh:
            return fh.read()

    client = get_minio_client()
    bucket_name = bucket or get_minio_bucket()
    response = client.get_object(bucket_name, object_key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def upload_to_minio(
    object_key: str,
    data: bytes,
    content_type: str = "application/octet-stream",
    bucket: str | None = None,
) -> str:
    """Upload bytes to MinIO, creating the bucket if needed, and return the object key."""
    import io

    client = get_minio_client()
    bucket_name = bucket or get_minio_bucket()
    if not client.bucket_exists(bucket_name):
        client.make_bucket(bucket_name)

    client.put_object(
        bucket_name,
        object_key,
        io.BytesIO(data),
        length=len(data),
        content_type=content_type,
    )
    return object_key


@lru_cache(maxsize=1)
def get_redis_client() -> Any:
    """Return a cached Redis client for SSE pub/sub and lightweight worker state."""
    import redis

    return redis.Redis.from_url(_resolve_redis_url(), decode_responses=True)


def publish_sse_event(
    application_id: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> None:
    """Publish a structured Server-Sent Events message matching notification_service envelope."""
    app_id_str = str(application_id)
    message = {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "application_id": app_id_str,
        "data": {"application_id": app_id_str, **(payload or {})},
    }
    encoded = json.dumps(message, default=str)
    try:
        client = get_redis_client()
        client.publish(f"sse:application:{app_id_str}", encoded)
        client.publish("sse:applications", encoded)
    except Exception as exc:
        logger.warning(
            "Failed to publish SSE event %s for application %s: %s",
            event_type,
            app_id_str,
            exc,
        )


def resolve_document_storage_key(doc: dict[str, Any], prefer_preprocessed: bool = True) -> str:
    """Extract the MinIO object key from a Document record (including metadata_ overrides)."""
    meta = doc.get("metadata_") or doc.get("metadata") or {}
    if not isinstance(meta, dict):
        meta = {}

    if prefer_preprocessed:
        for key in ("preprocessed_path", "preprocessed_key", "preview_object_key"):
            if doc.get(key):
                return str(doc[key])
            if meta.get(key):
                return str(meta[key])
        pre_status = str(doc.get("preprocessing_status") or "").upper()
        if pre_status and pre_status != "PENDING" and doc.get("application_id") and doc.get("id"):
            return f"preprocessed/{doc['application_id']}/{doc['id']}.png"

    for key in ("storage_path", "storage_key", "file_path", "object_key", "s3_key", "minio_key"):
        if doc.get(key):
            return str(doc[key])
    raise KeyError(f"Document {doc.get('id')} has no storage path/key")


def decode_document_image(raw_bytes: bytes, mime_type: str | None = None) -> Any:
    """Decode raw PDF or raster image bytes into an OpenCV BGR numpy array."""
    import cv2
    import numpy as np

    is_pdf = (mime_type == "application/pdf") or raw_bytes[:4] == b"%PDF"
    if is_pdf:
        from pdf2image import convert_from_bytes

        pages = convert_from_bytes(raw_bytes, dpi=200, first_page=1, last_page=1)
        if not pages:
            raise ValueError("PDF document contains no renderable pages")
        rgb = np.array(pages[0].convert("RGB"))
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        import io
        from PIL import Image

        pil_img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        image = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    return image


def encode_image_png(image: Any) -> bytes:
    """Encode an OpenCV BGR image array as PNG bytes."""
    import cv2

    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Failed to encode image as PNG")
    return buf.tobytes()

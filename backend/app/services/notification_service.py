"""Notification service for SSE Redis pubsub events and email/SMS placeholders."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import redis.asyncio as aioredis
from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)


async def get_redis() -> AsyncGenerator[Redis, None]:
    """Yield an async Redis client configured from application settings."""
    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


def application_stream_channel(application_id: UUID | str) -> str:
    """Return the Redis pubsub channel name for application-level SSE updates."""
    return f"sse:application:{application_id}"


def officer_queue_channel() -> str:
    """Return the Redis pubsub channel name for officer queue SSE updates."""
    return "sse:applications"


async def publish_sse_event(
    redis_client: Redis,
    channel: str,
    event_type: str,
    data: dict[str, Any],
    *,
    application_id: Optional[UUID | str] = None,
) -> int:
    """Publish a structured Server-Sent Event payload to a Redis pubsub channel.

    Matches the payload envelope emitted by Celery workers in
    ``app.workers.celery_app.publish_sse_event``.
    """
    payload: dict[str, Any] = {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }
    if application_id is not None:
        payload["application_id"] = str(application_id)

    serialized = json.dumps(payload, default=str)
    receivers = await redis_client.publish(channel, serialized)
    logger.debug(
        "Published SSE event '%s' to channel '%s' (%d receivers)",
        event_type,
        channel,
        receivers,
    )
    return int(receivers)


async def publish_application_event(
    redis_client: Redis,
    application_id: UUID | str,
    event_type: str,
    data: dict[str, Any],
) -> int:
    """Publish an application-scoped SSE event."""
    channel = application_stream_channel(application_id)
    enriched_data = {"application_id": str(application_id), **data}
    return await publish_sse_event(
        redis_client,
        channel,
        event_type,
        enriched_data,
        application_id=application_id,
    )


async def publish_queue_event(
    redis_client: Redis,
    event_type: str,
    data: dict[str, Any],
) -> int:
    """Publish an officer review queue SSE event."""
    return await publish_sse_event(
        redis_client,
        officer_queue_channel(),
        event_type,
        data,
        application_id=data.get("application_id"),
    )


async def send_email_notification(
    to_email: str,
    subject: str,
    template_name: str,
    context: Optional[dict[str, Any]] = None,
) -> bool:
    """Placeholder for sending transactional email notifications (SMTP/SES)."""
    logger.info(
        "Email notification queued (placeholder): to=%s subject=%r template=%s context_keys=%s",
        to_email,
        subject,
        template_name,
        sorted((context or {}).keys()),
    )
    return True


async def send_sms_notification(
    phone_number: str,
    message: str,
    language: str = "en",
) -> bool:
    """Placeholder for sending SMS notifications via an external SMS gateway."""
    logger.info(
        "SMS notification queued (placeholder): to=%s language=%s length=%d",
        phone_number,
        language,
        len(message),
    )
    return True

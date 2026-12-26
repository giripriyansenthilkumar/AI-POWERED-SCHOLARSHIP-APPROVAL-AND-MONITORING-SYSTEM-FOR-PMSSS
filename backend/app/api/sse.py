"""Server-Sent Events (SSE) API routes for live application and review queue updates."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.core.database import get_db
from app.core.deps import get_current_active_user, require_role
from app.models.user import User, UserRole
from app.services import application_service, notification_service
from app.services.application_service import (
    normalize_role,
    normalize_value,
    verify_application_access,
)
from app.services.notification_service import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/stream", tags=["sse"])

SSE_POLL_TIMEOUT_SECONDS = 1.0
SSE_HEARTBEAT_INTERVAL_SECONDS = 15.0


def _parse_pubsub_message(raw_data: Any) -> tuple[str, str]:
    """Extract SSE event name and serialized JSON payload from a Redis message."""
    if isinstance(raw_data, bytes):
        raw_text = raw_data.decode("utf-8", errors="replace")
    else:
        raw_text = str(raw_data)

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return "message", raw_text

    if isinstance(parsed, dict):
        event_name = str(parsed.get("event") or "message")
        return event_name, json.dumps(parsed, default=str)
    return "message", raw_text


async def _redis_sse_generator(
    request: Request,
    redis_client: Redis,
    channel: str,
    initial_event: str,
    initial_data: dict[str, Any],
) -> AsyncGenerator[dict[str, str], None]:
    """Subscribe to a Redis pubsub channel and yield SSE frames until disconnect."""
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)
    last_heartbeat = asyncio.get_running_loop().time()

    try:
        yield {
            "event": initial_event,
            "data": json.dumps(initial_data, default=str),
        }

        while True:
            if await request.is_disconnected():
                break

            message = await pubsub.get_message(
                ignore_subscribe_messages=True,
                timeout=SSE_POLL_TIMEOUT_SECONDS,
            )
            if message is not None and message.get("type") == "message":
                event_name, serialized_data = _parse_pubsub_message(message.get("data"))
                yield {
                    "event": event_name,
                    "data": serialized_data,
                }
                last_heartbeat = asyncio.get_running_loop().time()
                continue

            now = asyncio.get_running_loop().time()
            if now - last_heartbeat >= SSE_HEARTBEAT_INTERVAL_SECONDS:
                yield {
                    "event": "heartbeat",
                    "data": json.dumps({"channel": channel}),
                }
                last_heartbeat = now
    except asyncio.CancelledError:
        logger.debug("SSE client cancelled subscription on channel %s", channel)
        raise
    finally:
        try:
            await pubsub.unsubscribe(channel)
        finally:
            await pubsub.aclose()


@router.get(
    "/applications/{application_id}",
    response_model=None,
    responses={
        200: {
            "description": "Server-Sent Events stream for application verification updates",
            "content": {"text/event-stream": {}},
        }
    },
    summary="Stream real-time updates for an application",
)
async def stream_application_updates(
    application_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> EventSourceResponse:
    """Stream real-time processing and decision events for an application via Redis pubsub."""
    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    verify_application_access(application, current_user)

    channel = notification_service.application_stream_channel(application_id)
    initial_data = {
        "application_id": str(application.id),
        "status": normalize_value(application.status),
    }
    return EventSourceResponse(
        _redis_sse_generator(
            request=request,
            redis_client=redis_client,
            channel=channel,
            initial_event="connected",
            initial_data=initial_data,
        ),
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/queue",
    response_model=None,
    responses={
        200: {
            "description": "Server-Sent Events stream for officer review queue updates",
            "content": {"text/event-stream": {}},
        }
    },
    summary="Stream real-time officer review queue updates",
)
async def stream_officer_queue(
    request: Request,
    current_user: User = Depends(require_role(UserRole.OFFICER, UserRole.ADMIN)),
    redis_client: Redis = Depends(get_redis),
) -> EventSourceResponse:
    """Stream real-time officer review queue updates via Redis pubsub (officer/admin)."""
    channel = notification_service.officer_queue_channel()
    initial_data = {
        "user_id": str(current_user.id),
        "role": normalize_role(current_user.role),
    }
    return EventSourceResponse(
        _redis_sse_generator(
            request=request,
            redis_client=redis_client,
            channel=channel,
            initial_event="connected",
            initial_data=initial_data,
        ),
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

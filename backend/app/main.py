from contextlib import asynccontextmanager
from datetime import datetime, timezone
import importlib
import logging
import pkgutil
from typing import Any

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import redis.asyncio as aioredis
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.database import check_db_connection, close_db
from app.schemas.common import HealthResponse

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def _mount_router(application: FastAPI, router: APIRouter) -> None:
    """Mount an APIRouter under API_V1_PREFIX unless already prefixed."""
    prefix = (
        ""
        if router.prefix.startswith(settings.API_V1_PREFIX)
        else settings.API_V1_PREFIX
    )
    application.include_router(router, prefix=prefix)


def _include_api_routers(application: FastAPI) -> None:
    """Discover and include all FastAPI routers exposed by app.api."""
    try:
        api_module = importlib.import_module("app.api")
    except ModuleNotFoundError as exc:
        if exc.name == "app.api":
            logger.info("app.api package not found yet; skipping router registration.")
            return
        raise

    registered = False
    for attr in ("api_router", "router"):
        candidate = getattr(api_module, attr, None)
        if isinstance(candidate, APIRouter):
            _mount_router(application, candidate)
            registered = True

    routers_collection = getattr(api_module, "routers", None)
    if routers_collection is not None:
        for candidate in routers_collection:
            if isinstance(candidate, APIRouter):
                _mount_router(application, candidate)
                registered = True

    if registered or not hasattr(api_module, "__path__"):
        return

    for module_info in pkgutil.iter_modules(api_module.__path__):
        if module_info.name.startswith("_"):
            continue
        submodule = importlib.import_module(f"app.api.{module_info.name}")
        for attr in ("api_router", "router"):
            candidate = getattr(submodule, attr, None)
            if isinstance(candidate, APIRouter):
                _mount_router(application, candidate)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Manage FastAPI application startup and shutdown lifecycle."""
    application.state.started_at = datetime.now(timezone.utc)
    logger.info(
        "Starting %s v%s",
        settings.APP_NAME,
        settings.APP_VERSION,
    )
    try:
        db_ok = await check_db_connection()
        if db_ok:
            logger.info("PostgreSQL connection verified.")
        else:
            logger.warning("PostgreSQL connectivity check returned false.")
    except Exception as exc:
        logger.warning("Database connection check failed during startup: %s", exc)

    yield

    logger.info("Shutting down %s", settings.APP_NAME)
    await close_db()


def _register_exception_handlers(application: FastAPI) -> None:
    """Register global exception handlers for consistent JSON error payloads."""

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.detail,
                "status_code": exc.status_code,
                "path": request.url.path,
            },
            headers=getattr(exc, "headers", None),
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": "Request validation failed",
                "errors": exc.errors(),
                "path": request.url.path,
            },
        )

    @application.exception_handler(SQLAlchemyError)
    async def sqlalchemy_exception_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.exception("Database error on %s %s", request.method, request.url.path)
        detail: str = str(exc) if settings.DEBUG else "A database error occurred"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": detail,
                "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
                "path": request.url.path,
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        detail: str = str(exc) if settings.DEBUG else "Internal server error"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": detail,
                "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
                "path": request.url.path,
            },
        )


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    openapi_tags: list[dict[str, Any]] = [
        {"name": "Health", "description": "Service readiness and health checks"},
        {"name": "Auth", "description": "Authentication and JWT token lifecycle"},
        {"name": "Applications", "description": "Loan application management"},
        {"name": "Documents", "description": "Document upload and verification details"},
        {"name": "Review", "description": "Officer review, flags, and decisions"},
        {"name": "Admin", "description": "Thresholds, users, models, and analytics"},
    ]

    application = FastAPI(
        title=settings.APP_NAME,
        description=settings.APP_DESCRIPTION,
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        openapi_tags=openapi_tags,
        lifespan=lifespan,
    )

    allowed_origins = settings.allowed_origins_list
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials="*" not in allowed_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    _register_exception_handlers(application)
    _include_api_routers(application)

    @application.get(
        f"{settings.API_V1_PREFIX}/health",
        response_model=HealthResponse,
        tags=["Health"],
        summary="Health Check",
        description="Verify API availability along with PostgreSQL and Redis connectivity.",
    )
    async def health_check() -> HealthResponse:
        db_status = "unavailable"
        redis_status = "unavailable"

        try:
            if await check_db_connection():
                db_status = "connected"
        except Exception as exc:
            logger.warning("Health check database probe failed: %s", exc)

        redis_client = aioredis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        try:
            if await redis_client.ping():
                redis_status = "connected"
        except Exception as exc:
            logger.warning("Health check Redis probe failed: %s", exc)
        finally:
            await redis_client.aclose()

        overall_status = (
            "healthy"
            if db_status == "connected" and redis_status == "connected"
            else "degraded"
        )
        started_at = getattr(application.state, "started_at", None)
        return HealthResponse(
            status=overall_status,
            version=settings.APP_VERSION,
            database=db_status,
            redis=redis_status,
            timestamp=datetime.now(timezone.utc),
            details={
                "started_at": started_at.isoformat() if started_at else None,
            },
        )

    return application


app = create_app()

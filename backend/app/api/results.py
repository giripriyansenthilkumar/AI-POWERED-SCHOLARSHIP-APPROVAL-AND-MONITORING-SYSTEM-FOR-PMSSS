"""AI verification outputs, extractions, validations, matches, flags, and risk API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_active_user
from app.models.decision import Decision
from app.models.extraction import Extraction
from app.models.flag import Flag, FlagSeverity, FlagStatus
from app.models.match import Match
from app.models.similarity_score import SimilarityScore
from app.models.user import User
from app.models.validation import Validation
from app.schemas.decision import DecisionResponse
from app.schemas.document import SimilarityScoreResponse, ValidationSummaryResponse
from app.schemas.extraction import ExtractionResponse
from app.schemas.flag import FlagResponse
from app.schemas.match import MatchResponse
from app.services import application_service, document_service
from app.services.application_service import (
    normalize_role,
    normalize_value,
    verify_application_access,
)

router = APIRouter(prefix="/api/v1", tags=["results"])


class ApplicantFlagResponse(BaseModel):
    """Sanitized flag representation returned to applicants without internal notes."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    document_id: Optional[UUID] = None
    flag_type: str
    severity: FlagSeverity
    field_name: Optional[str] = None
    title: str
    description: str
    status: FlagStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None


class RiskAssessmentResponse(BaseModel):
    """Aggregated risk score and verification flag summary for an application."""

    application_id: UUID
    application_status: str
    risk_score: Optional[float] = None
    risk_tier: str
    open_flags_count: int = 0
    overridden_flags_count: int = 0
    flags_by_severity: dict[str, int] = Field(default_factory=dict)
    latest_decision: Optional[DecisionResponse] = None


def _compute_risk_tier(risk_score: Optional[float]) -> str:
    """Map numeric risk score into LOW/MEDIUM/HIGH tiers."""
    if risk_score is None:
        return "PENDING"
    if risk_score < 0.25:
        return "LOW"
    if risk_score < 0.70:
        return "MEDIUM"
    return "HIGH"


@router.get(
    "/documents/{document_id}/extractions",
    response_model=list[ExtractionResponse],
    summary="List extracted fields for a document",
)
async def list_document_extractions(
    document_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[ExtractionResponse]:
    """Return structured fields extracted from the specified document."""
    document = await document_service.get_document(db, document_id)
    verify_application_access(document.application, current_user)

    result = await db.execute(
        select(Extraction)
        .where(Extraction.document_id == document_id)
        .order_by(Extraction.created_at.asc(), Extraction.field_name.asc())
    )
    return [ExtractionResponse.model_validate(item) for item in result.scalars().all()]


@router.get(
    "/documents/{document_id}/validations",
    response_model=list[ValidationSummaryResponse],
    summary="List validation results for a document",
)
async def list_document_validations(
    document_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[ValidationSummaryResponse]:
    """Return rule-based and syntactic validation outcomes for the document."""
    document = await document_service.get_document(db, document_id)
    verify_application_access(document.application, current_user)

    result = await db.execute(
        select(Validation)
        .where(Validation.document_id == document_id)
        .order_by(Validation.created_at.asc(), Validation.rule_name.asc())
    )
    return [
        ValidationSummaryResponse.model_validate(item) for item in result.scalars().all()
    ]


@router.get(
    "/applications/{application_id}/matches",
    response_model=list[MatchResponse],
    summary="List cross-source field matches for an application",
)
async def list_application_matches(
    application_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[MatchResponse]:
    """Return form-vs-document and document-vs-document field comparison results."""
    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    verify_application_access(application, current_user)

    result = await db.execute(
        select(Match)
        .where(Match.application_id == application_id)
        .order_by(Match.field_name.asc(), Match.created_at.asc())
    )
    return [MatchResponse.model_validate(item) for item in result.scalars().all()]


@router.get(
    "/applications/{application_id}/flags",
    response_model=Union[list[ApplicantFlagResponse], list[FlagResponse]],
    summary="List verification flags for an application",
)
async def list_application_flags(
    application_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Union[list[ApplicantFlagResponse], list[FlagResponse]]:
    """Return discrepancy or fraud flags for an application.

    Applicants receive a restricted summary without internal forensic evidence or
    reviewer override notes.
    """
    application = await application_service.get_application(
        db, application_id, include_relations=False
    )
    verify_application_access(application, current_user)

    result = await db.execute(
        select(Flag)
        .where(Flag.application_id == application_id)
        .order_by(Flag.created_at.desc())
    )
    flags = list(result.scalars().all())

    if normalize_role(current_user.role) == "applicant":
        return [ApplicantFlagResponse.model_validate(flag) for flag in flags]
    return [FlagResponse.model_validate(flag) for flag in flags]


@router.get(
    "/applications/{application_id}/risk",
    response_model=RiskAssessmentResponse,
    summary="Get risk assessment summary for an application",
)
async def get_application_risk(
    application_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> RiskAssessmentResponse:
    """Return risk score, risk tier, open flag breakdown, and latest decision summary."""
    application = await application_service.get_application(
        db, application_id, include_relations=True
    )
    verify_application_access(application, current_user)

    open_count = 0
    overridden_count = 0
    flags_by_severity: dict[str, int] = {}

    for flag in application.flags:
        severity_key = normalize_value(flag.severity)
        flags_by_severity[severity_key] = flags_by_severity.get(severity_key, 0) + 1
        flag_status = normalize_value(flag.status).upper()
        if flag_status in {FlagStatus.OPEN.value, FlagStatus.ACKNOWLEDGED.value}:
            open_count += 1
        elif flag_status == FlagStatus.OVERRIDDEN.value:
            overridden_count += 1

    decision_result = await db.execute(
        select(Decision)
        .where(Decision.application_id == application_id)
        .order_by(Decision.created_at.desc())
        .limit(1)
    )
    latest_decision_row = decision_result.scalar_one_or_none()
    latest_decision: Optional[DecisionResponse] = None
    if latest_decision_row is not None:
        latest_decision = DecisionResponse.model_validate(latest_decision_row)
        if normalize_role(current_user.role) == "applicant":
            latest_decision = latest_decision.model_copy(update={"decided_by": None})

    return RiskAssessmentResponse(
        application_id=application.id,
        application_status=normalize_value(application.status),
        risk_score=application.risk_score,
        risk_tier=_compute_risk_tier(application.risk_score),
        open_flags_count=open_count,
        overridden_flags_count=overridden_count,
        flags_by_severity=flags_by_severity,
        latest_decision=latest_decision,
    )


@router.get(
    "/documents/{document_id}/similarity",
    response_model=list[SimilarityScoreResponse],
    summary="List similarity scores for a document",
)
async def list_document_similarity_scores(
    document_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[SimilarityScoreResponse]:
    """Return pairwise visual and semantic similarity comparisons for the document."""
    document = await document_service.get_document(db, document_id)
    verify_application_access(document.application, current_user)

    result = await db.execute(
        select(SimilarityScore)
        .where(SimilarityScore.document_id == document_id)
        .order_by(SimilarityScore.score.desc())
    )
    return [
        SimilarityScoreResponse.model_validate(item) for item in result.scalars().all()
    ]

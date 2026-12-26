"""Celery pipeline orchestrator coordinating multi-stage document verification."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from celery import chain, chord, group

from app.workers.celery_app import (
    celery_app,
    fetch_all,
    fetch_one,
    insert_rows,
    publish_sse_event,
    update_document_metadata,
    update_row,
)
from app.workers.cpu_tasks import (
    check_duplicates,
    compute_risk_score,
    cross_document_consistency,
    ingest_document,
    match_fields,
    preprocess_image,
    validate_rules,
)
from app.workers.gpu_tasks import (
    anomaly_detection,
    classify_document,
    compute_embeddings,
    detect_tampering,
    extract_fields,
    run_ocr,
    template_similarity,
)

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.pipeline.on_document_error")
def on_document_error(
    request_or_task_id: Any = None,
    exc: Any = None,
    traceback: Any = None,
    document_id: str = "",
    application_id: str | None = None,
) -> dict[str, Any]:
    """Error callback marking a failing document as FAILED/ERROR and notifying SSE subscribers."""
    _ = traceback
    task_id = str(getattr(request_or_task_id, "id", None) or request_or_task_id or "")
    err_msg = str(exc) if exc else f"Document processing failed (task={task_id or 'unknown'})"
    logger.error("Document %s failed in task %s: %s", document_id, task_id, err_msg)

    update_document_metadata(
        document_id,
        {
            "pipeline_stage": "ERROR",
            "error_status": "ERROR",
            "error_message": err_msg,
            "failed_at": datetime.now(timezone.utc).isoformat(),
        },
        status="FAILED",
    )

    if not application_id:
        doc = fetch_one("documents", id=document_id)
        if doc:
            application_id = str(doc.get("application_id", ""))

    if application_id:
        insert_rows(
            "flags",
            [
                {
                    "application_id": application_id,
                    "document_id": document_id,
                    "flag_type": "DOCUMENT_PROCESSING_ERROR",
                    "severity": "HIGH",
                    "title": "Document Processing Error",
                    "description": err_msg,
                    "evidence": {"task_id": task_id},
                    "status": "OPEN",
                }
            ],
        )
        publish_sse_event(
            application_id,
            "document_error",
            {"document_id": document_id, "status": "FAILED", "error": err_msg},
        )
    return {"document_id": document_id, "status": "ERROR", "db_status": "FAILED", "error": err_msg}


@celery_app.task(name="app.workers.pipeline.on_pipeline_error")
def on_pipeline_error(
    request_or_task_id: Any = None,
    exc: Any = None,
    traceback: Any = None,
    application_id: str = "",
) -> dict[str, Any]:
    """Error callback routing a failed application to NEEDS_REVIEW and publishing SSE error."""
    _ = traceback
    task_id = str(getattr(request_or_task_id, "id", None) or request_or_task_id or "")
    err_msg = str(exc) if exc else f"Pipeline execution failed (task={task_id or 'unknown'})"
    logger.error("Application %s pipeline failed in task %s: %s", application_id, task_id, err_msg)

    app_row = fetch_one("applications", id=application_id)
    form_data = dict((app_row or {}).get("form_data") or {})
    form_data["_pipeline_error"] = {
        "status": "ERROR",
        "message": err_msg,
        "task_id": task_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    update_row(
        "applications",
        application_id,
        {
            "status": "NEEDS_REVIEW",
            "form_data": form_data,
        },
    )
    insert_rows(
        "flags",
        [
            {
                "application_id": application_id,
                "flag_type": "PIPELINE_ERROR",
                "severity": "CRITICAL",
                "title": "AI Pipeline Error",
                "description": err_msg,
                "evidence": {"task_id": task_id},
                "status": "OPEN",
            }
        ],
    )
    publish_sse_event(
        application_id,
        "pipeline_error",
        {"application_id": application_id, "status": "NEEDS_REVIEW", "error": err_msg},
    )
    return {"application_id": application_id, "status": "ERROR", "db_status": "NEEDS_REVIEW", "error": err_msg}


@celery_app.task(name="app.workers.pipeline.publish_pipeline_completed")
def publish_pipeline_completed(
    decision_payload: dict[str, Any] | None = None,
    application_id: str | None = None,
) -> dict[str, Any]:
    """Publish the final pipeline completion SSE event after scoring completes."""
    app_id = application_id or (decision_payload or {}).get("application_id", "")
    payload = {
        "application_id": app_id,
        "status": (decision_payload or {}).get("decision") or "COMPLETED",
        "decision": (decision_payload or {}).get("decision"),
        "risk_score": (decision_payload or {}).get("risk_score"),
    }
    if app_id:
        publish_sse_event(app_id, "pipeline_completed", payload)
    return payload


def _doc_err(doc_id: str, application_id: str) -> Any:
    return on_document_error.s(document_id=doc_id, application_id=application_id)


@celery_app.task(name="app.workers.pipeline.stage_preprocess")
def stage_preprocess(
    _prev_results: Any,
    application_id: str,
    document_ids: list[str],
) -> str:
    """Stage 2: preprocess all documents in parallel, then dispatch classification."""
    header = group(
        preprocess_image.si(doc_id).set(link_error=[_doc_err(doc_id, application_id)])
        for doc_id in document_ids
    )
    callback = stage_classify.s(application_id=application_id, document_ids=document_ids).set(
        link_error=[on_pipeline_error.s(application_id=application_id)]
    )
    async_res = chord(header, callback).apply_async()
    return str(async_res.id)


@celery_app.task(name="app.workers.pipeline.stage_classify")
def stage_classify(
    _prev_results: Any,
    application_id: str,
    document_ids: list[str],
) -> str:
    """Stage 3: classify all documents in parallel, then dispatch OCR & embeddings."""
    header = group(
        classify_document.si(doc_id).set(link_error=[_doc_err(doc_id, application_id)])
        for doc_id in document_ids
    )
    callback = stage_ocr_and_embeddings.s(
        application_id=application_id, document_ids=document_ids
    ).set(link_error=[on_pipeline_error.s(application_id=application_id)])
    async_res = chord(header, callback).apply_async()
    return str(async_res.id)


@celery_app.task(name="app.workers.pipeline.stage_ocr_and_embeddings")
def stage_ocr_and_embeddings(
    _prev_results: Any,
    application_id: str,
    document_ids: list[str],
) -> str:
    """Stage 4a: run OCR and DINOv2 embeddings in parallel for every document."""
    tasks = []
    for doc_id in document_ids:
        err_cb = _doc_err(doc_id, application_id)
        tasks.append(run_ocr.si(doc_id).set(link_error=[err_cb]))
        tasks.append(compute_embeddings.si(doc_id).set(link_error=[err_cb]))

    callback = stage_document_analysis.s(
        application_id=application_id, document_ids=document_ids
    ).set(link_error=[on_pipeline_error.s(application_id=application_id)])
    async_res = chord(group(tasks), callback).apply_async()
    return str(async_res.id)


@celery_app.task(name="app.workers.pipeline.stage_document_analysis")
def stage_document_analysis(
    _prev_results: Any,
    application_id: str,
    document_ids: list[str],
) -> str:
    """Stage 4b: run extraction -> rules -> tamper -> anomaly -> template per document."""
    per_doc_chains = []
    for doc_id in document_ids:
        err_cb = _doc_err(doc_id, application_id)
        per_doc_chains.append(
            chain(
                extract_fields.si(doc_id).set(link_error=[err_cb]),
                validate_rules.si(doc_id).set(link_error=[err_cb]),
                detect_tampering.si(doc_id).set(link_error=[err_cb]),
                anomaly_detection.si(doc_id).set(link_error=[err_cb]),
                template_similarity.si(doc_id).set(link_error=[err_cb]),
            )
        )

    callback = stage_application_scoring.s(
        application_id=application_id, document_ids=document_ids
    ).set(link_error=[on_pipeline_error.s(application_id=application_id)])
    async_res = chord(group(per_doc_chains), callback).apply_async()
    return str(async_res.id)


@celery_app.task(name="app.workers.pipeline.stage_check_duplicates")
def stage_check_duplicates(
    _prev_results: Any,
    application_id: str,
    document_ids: list[str],
) -> str:
    """Stage 5b & 6: check duplicates across all docs, compute risk score, publish final SSE."""
    app_err_cb = on_pipeline_error.s(application_id=application_id)
    dup_header = group(
        check_duplicates.si(doc_id).set(link_error=[_doc_err(doc_id, application_id)])
        for doc_id in document_ids
    )
    scoring_tail = chain(
        compute_risk_score.si(application_id).set(link_error=[app_err_cb]),
        publish_pipeline_completed.s(application_id=application_id).set(link_error=[app_err_cb]),
    )
    async_res = chord(dup_header, scoring_tail).apply_async()
    return str(async_res.id)


@celery_app.task(name="app.workers.pipeline.stage_application_scoring")
def stage_application_scoring(
    _prev_results: Any,
    application_id: str,
    document_ids: list[str],
) -> str:
    """Stage 5a: form matching and cross-doc consistency, then duplicate check & scoring."""
    app_err_cb = on_pipeline_error.s(application_id=application_id)
    workflow = chain(
        match_fields.si(application_id).set(link_error=[app_err_cb]),
        cross_document_consistency.si(application_id).set(link_error=[app_err_cb]),
        stage_check_duplicates.s(
            application_id=application_id, document_ids=document_ids
        ).set(link_error=[app_err_cb]),
    )
    async_res = workflow.apply_async()
    return str(async_res.id)


def build_application_pipeline(application_id: str, document_ids: list[str]) -> Any:
    """Build Stage 1 chord that triggers sequential fan-out/fan-in verification stages."""
    ingest_header = group(
        ingest_document.si(doc_id).set(link_error=[_doc_err(doc_id, application_id)])
        for doc_id in document_ids
    )
    next_stage = stage_preprocess.s(
        application_id=application_id, document_ids=document_ids
    ).set(link_error=[on_pipeline_error.s(application_id=application_id)])
    return chord(ingest_header, next_stage)


@celery_app.task(bind=True, name="app.workers.pipeline.process_application", max_retries=1)
def process_application(self: Any, application_id: str) -> dict[str, Any]:
    """Orchestrate the end-to-end document verification pipeline for an application."""
    app_row = fetch_one("applications", id=application_id)
    if not app_row:
        raise ValueError(f"Application {application_id} not found")

    docs = fetch_all("documents", application_id=application_id)
    document_ids = [str(doc["id"]) for doc in docs]
    if not document_ids:
        form_data = dict(app_row.get("form_data") or {})
        form_data["_pipeline_error"] = {
            "status": "ERROR",
            "message": "No documents attached to application",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        update_row(
            "applications",
            application_id,
            {"status": "NEEDS_REVIEW", "form_data": form_data},
        )
        publish_sse_event(
            application_id,
            "pipeline_error",
            {"application_id": application_id, "status": "NEEDS_REVIEW", "error": "No documents attached to application"},
        )
        return {"application_id": application_id, "status": "ERROR", "document_count": 0}

    update_row("applications", application_id, {"status": "PROCESSING"})
    publish_sse_event(
        application_id,
        "pipeline_started",
        {"application_id": application_id, "document_ids": document_ids},
    )

    workflow = build_application_pipeline(application_id, document_ids)
    async_result = workflow.apply_async(
        link_error=on_pipeline_error.s(application_id=application_id)
    )
    return {
        "application_id": application_id,
        "workflow_id": str(async_result.id),
        "document_count": len(document_ids),
        "status": "DISPATCHED",
    }

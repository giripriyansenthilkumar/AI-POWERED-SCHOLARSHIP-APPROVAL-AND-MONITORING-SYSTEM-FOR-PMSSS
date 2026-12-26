"""GPU/ML-bound Celery tasks for classification, OCR, extraction, embeddings, and tampering."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from typing import Any

from app.workers.celery_app import (
    celery_app,
    decode_document_image,
    delete_rows,
    download_from_minio,
    encode_image_png,
    ensure_uuid,
    fetch_all,
    fetch_one,
    get_minio_bucket,
    get_redis_client,
    insert_rows,
    publish_sse_event,
    resolve_document_storage_key,
    settings,
    update_document_metadata,
    upload_to_minio,
)

logger = logging.getLogger(__name__)

_EXPECTED_FIELDS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "aadhaar_front": ("aadhaar_number", "name", "dob", "gender"),
    "aadhaar_back": ("address", "pin_code"),
    "marksheet": ("student_name", "board", "roll_number", "year", "subjects", "total_marks", "percentage"),
    "income_certificate": ("applicant_name", "annual_income", "certificate_number", "validity_date", "issuing_authority"),
}


def _cache_ocr_result(document_id: str, ocr_dict: dict[str, Any]) -> None:
    """Persist OCR word/line JSON to Redis cache and `documents.metadata`."""
    try:
        client = get_redis_client()
        client.setex(f"ocr:doc:{document_id}", 86400, json.dumps(ocr_dict))
    except Exception as exc:
        logger.debug("Redis OCR cache write skipped for %s: %s", document_id, exc)

    update_document_metadata(
        document_id,
        {
            "ocr_results": ocr_dict,
            "ocr_text": ocr_dict.get("full_text", ""),
            "pipeline_stage": "OCR_COMPLETED",
        },
        ocr_confidence=round(float(ocr_dict.get("mean_confidence", 0.0)), 4),
    )


def _load_cached_ocr_result(document_id: str, doc: dict[str, Any]) -> dict[str, Any] | None:
    """Retrieve stored OCR result from Redis cache or `documents.metadata`."""
    try:
        client = get_redis_client()
        cached = client.get(f"ocr:doc:{document_id}")
        if cached:
            return json.loads(cached)
    except Exception:
        pass

    meta = doc.get("metadata_") or doc.get("metadata") or {}
    row_ocr = meta.get("ocr_results") if isinstance(meta, dict) else None
    if isinstance(row_ocr, dict) and row_ocr.get("words") is not None:
        return row_ocr
    return None


def _vision_llm_fallback(
    image: Any,
    document_type: str,
    missing_fields: list[str],
) -> dict[str, tuple[Any, float, list[int] | None]]:
    """Invoke Vision-LLM fallback (Gemini) for missing fields when GEMINI_API_KEY is set."""
    api_key = getattr(settings, "GEMINI_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")
    if not api_key or not missing_fields:
        return {}

    try:
        import base64
        import urllib.request

        model_id = os.getenv("GEMINI_VISION_MODEL", "gemini-2.5-flash")
        png_b64 = base64.b64encode(encode_image_png(image)).decode("ascii")
        prompt = (
            f"Extract the following fields from this Indian {document_type} document as strict JSON "
            f"with keys {missing_fields}. Use null if unreadable."
        )
        payload = json.dumps(
            {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": "image/png", "data": png_b64}},
                        ]
                    }
                ]
            }
        ).encode("utf-8")
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_id}:generateContent?key={api_key}"
        )
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = (
            body.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        cleaned = text.strip().strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return {
                k: (v, 0.72, None)
                for k, v in parsed.items()
                if k in missing_fields and v not in (None, "", "null")
            }
    except Exception as exc:
        logger.warning("Vision-LLM fallback failed: %s", exc)
    return {}


@celery_app.task(bind=True, name="app.workers.gpu_tasks.classify_document", max_retries=2)
def classify_document(self: Any, document_id: str) -> dict[str, Any]:
    """Classify document image using EfficientNet-B0 and update document type/confidence."""
    from app.ml.classification.classifier import DocumentClassifier

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=True)
    try:
        raw_bytes = download_from_minio(storage_key, bucket=bucket_name)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5)

    image = decode_document_image(raw_bytes, mime_type=doc.get("mime_type"))
    classifier = DocumentClassifier.get_instance()
    doc_type, confidence = classifier.predict(image)

    update_document_metadata(
        document_id,
        {"pipeline_stage": "CLASSIFIED", "predicted_type": doc_type},
        document_type=doc_type,
        classification_confidence=round(float(confidence), 4),
        status="PROCESSING",
    )

    result = {
        "document_id": document_id,
        "document_type": doc_type,
        "classification_confidence": round(float(confidence), 4),
    }
    if app_id:
        publish_sse_event(app_id, "document_classified", result)
    return result


@celery_app.task(bind=True, name="app.workers.gpu_tasks.run_ocr", max_retries=2)
def run_ocr(self: Any, document_id: str) -> dict[str, Any]:
    """Run PaddleOCR with EasyOCR fallback on low-confidence regions."""
    from app.ml.ocr.engine import EasyOCREngine, PaddleOCREngine, run_ocr_with_fallback

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=True)
    try:
        raw_bytes = download_from_minio(storage_key, bucket=bucket_name)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5)

    image = decode_document_image(raw_bytes, mime_type=doc.get("mime_type"))
    primary = PaddleOCREngine.get_instance()
    fallback = EasyOCREngine.get_instance()
    ocr_result = run_ocr_with_fallback(image, primary_engine=primary, fallback_engine=fallback)
    ocr_dict = ocr_result.to_dict()

    _cache_ocr_result(document_id, ocr_dict)

    summary = {
        "document_id": document_id,
        "word_count": len(ocr_result.words),
        "mean_confidence": round(ocr_result.mean_confidence, 4),
    }
    if app_id:
        publish_sse_event(app_id, "document_ocr_completed", summary)
    return summary


@celery_app.task(bind=True, name="app.workers.gpu_tasks.extract_fields", max_retries=2)
def extract_fields(self: Any, document_id: str) -> dict[str, Any]:
    """Extract structured fields via Rules -> LayoutLMv3 -> Vision-LLM fallback."""
    from app.ml.extraction.layout_extractor import LayoutExtractor
    from app.ml.extraction.normalizer import (
        normalize_address,
        normalize_amount,
        normalize_date,
        normalize_name,
    )
    from app.ml.extraction.rules import extract_by_rules
    from app.ml.ocr.engine import OCRResult

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    doc_type = doc.get("document_type") or "other"
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=True)
    raw_bytes = download_from_minio(storage_key, bucket=bucket_name)
    image = decode_document_image(raw_bytes, mime_type=doc.get("mime_type"))

    cached_ocr = _load_cached_ocr_result(document_id, doc)
    if cached_ocr is None:
        from app.ml.ocr.engine import EasyOCREngine, PaddleOCREngine, run_ocr_with_fallback

        ocr_res = run_ocr_with_fallback(
            image,
            primary_engine=PaddleOCREngine.get_instance(),
            fallback_engine=EasyOCREngine.get_instance(),
        )
        _cache_ocr_result(document_id, ocr_res.to_dict())
    else:
        ocr_res = OCRResult.from_dict(cached_ocr)

    # Stage 1: Rule-based extraction
    extracted: dict[str, tuple[Any, float, list[int] | None, str]] = {}
    for field, (val, conf, bbox) in extract_by_rules(ocr_res, doc_type, image=image).items():
        extracted[field] = (val, conf, bbox, "rule_based")

    # Stage 2: LayoutLMv3 for missing or low-confidence expected fields
    expected = _EXPECTED_FIELDS_BY_TYPE.get(doc_type, ())
    missing = [f for f in expected if f not in extracted or extracted[f][1] < 0.55]
    if missing or not extracted:
        layout_res = LayoutExtractor.get_instance().extract(image, ocr_res)
        for field, (val, conf, bbox) in layout_res.items():
            if field not in extracted or conf > extracted[field][1]:
                extracted[field] = (val, conf, bbox, "layoutlmv3")

    # Stage 3: Vision-LLM fallback for remaining missing critical fields
    still_missing = [f for f in expected if f not in extracted]
    if still_missing:
        llm_res = _vision_llm_fallback(image, doc_type, still_missing)
        for field, (val, conf, bbox) in llm_res.items():
            extracted[field] = (val, conf, bbox, "vision_llm")

    # Normalize values and build ORM Extraction rows
    rows: list[dict[str, Any]] = []
    for field_name, (val, conf, bbox, method) in extracted.items():
        norm_val: Any = val
        if isinstance(val, str):
            lname = field_name.lower()
            if "name" in lname or "authority" in lname:
                norm_val = normalize_name(val)
            elif "dob" in lname or "date" in lname:
                norm_val = normalize_date(val) or val
            elif "income" in lname or "marks" in lname:
                amt = normalize_amount(val)
                norm_val = str(amt) if amt is not None else val
            elif "address" in lname:
                norm_val = normalize_address(val)

        raw_str = json.dumps(val) if isinstance(val, (list, dict)) else str(val)
        norm_str = json.dumps(norm_val) if isinstance(norm_val, (list, dict)) else str(norm_val)
        rows.append(
            {
                "document_id": document_id,
                "field_name": field_name,
                "raw_value": raw_str,
                "normalized_value": norm_str,
                "confidence": round(float(conf), 4),
                "extraction_method": method,
                "bbox": bbox,
                "raw_extraction": {"document_type": doc_type, "method": method},
            }
        )

    delete_rows("extractions", document_id=document_id)
    if rows:
        insert_rows("extractions", rows)
    update_document_metadata(document_id, {"pipeline_stage": "EXTRACTED"})

    summary = {"document_id": document_id, "extracted_fields": list(extracted.keys())}
    if app_id:
        publish_sse_event(app_id, "fields_extracted", summary)
    return summary


@celery_app.task(bind=True, name="app.workers.gpu_tasks.compute_embeddings", max_retries=2)
def compute_embeddings(self: Any, document_id: str) -> dict[str, Any]:
    """Compute DINOv2 image embeddings and store them in the `embeddings` table."""
    from app.ml.similarity.image_similarity import compute_embedding

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=True)
    raw_bytes = download_from_minio(storage_key, bucket=bucket_name)
    image = decode_document_image(raw_bytes, mime_type=doc.get("mime_type"))

    vector = compute_embedding(image, model_name="dinov2")
    vector_list = [float(x) for x in vector.tolist()]

    delete_rows("embeddings", document_id=document_id, embedding_type="dinov2")
    insert_rows(
        "embeddings",
        [
            {
                "document_id": document_id,
                "embedding_type": "dinov2",
                "embedding": vector_list,
            }
        ],
    )
    return {"document_id": document_id, "embedding_type": "dinov2", "dimension": len(vector_list)}


@celery_app.task(bind=True, name="app.workers.gpu_tasks.template_similarity", max_retries=2)
def template_similarity(self: Any, document_id: str) -> dict[str, Any]:
    """Compare document embedding against verified reference documents / templates."""
    import numpy as np

    from app.ml.similarity.image_similarity import compare_templates, compute_embedding

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    emb_rows = fetch_all("embeddings", document_id=document_id, embedding_type="dinov2")
    if emb_rows and emb_rows[0].get("embedding") is not None:
        raw_vec = emb_rows[0]["embedding"]
        if isinstance(raw_vec, str):
            raw_vec = json.loads(raw_vec)
        doc_vec = np.asarray(raw_vec, dtype=np.float32)
    else:
        bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
        storage_key = resolve_document_storage_key(doc, prefer_preprocessed=True)
        image = decode_document_image(
            download_from_minio(storage_key, bucket=bucket_name),
            mime_type=doc.get("mime_type"),
        )
        doc_vec = compute_embedding(image, model_name="dinov2")

    # Gather reference embeddings from verified documents of the same document_type (or template dir)
    template_embeddings: dict[str, Any] = {}
    doc_type = doc.get("document_type")
    if doc_type:
        peer_docs = fetch_all("documents", document_type=doc_type, status="VERIFIED")
        for peer in peer_docs:
            peer_id = str(peer.get("id"))
            if peer_id == str(document_id):
                continue
            peer_embs = fetch_all("embeddings", document_id=peer_id, embedding_type="dinov2")
            if peer_embs and peer_embs[0].get("embedding") is not None:
                vec = peer_embs[0]["embedding"]
                if isinstance(vec, str):
                    vec = json.loads(vec)
                template_embeddings[peer_id] = np.asarray(vec, dtype=np.float32)

    matches = compare_templates(doc_vec, template_embeddings)
    score_rows = [
        {
            "document_id": document_id,
            "comparison_type": "template_similarity",
            "compared_with": ensure_uuid(tpl_id),
            "score": round(float(score), 4),
            "method": "dinov2_cosine",
            "details": {"template_key": tpl_id, "document_type": doc_type},
        }
        for tpl_id, score in matches[:5]
    ]
    delete_rows("similarity_scores", document_id=document_id, comparison_type="template_similarity")
    if score_rows:
        insert_rows("similarity_scores", score_rows)

    best_score = round(float(matches[0][1]), 4) if matches else 0.0
    return {"document_id": document_id, "matches": len(score_rows), "best_similarity": best_score}


@celery_app.task(bind=True, name="app.workers.gpu_tasks.detect_tampering", max_retries=2)
def detect_tampering(self: Any, document_id: str) -> dict[str, Any]:
    """Run ELA, EXIF metadata check, copy-move, font consistency, and moire checks."""
    from app.ml.anomaly.tamper_detection import (
        check_exif,
        detect_copy_move,
        detect_font_inconsistency,
        detect_screen_photo,
        run_ela,
    )

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    raw_key = resolve_document_storage_key(doc, prefer_preprocessed=False)
    raw_bytes = download_from_minio(raw_key, bucket=bucket_name)
    raw_image = decode_document_image(raw_bytes, mime_type=doc.get("mime_type"))

    # ELA
    ela_res = run_ela(raw_image)
    ela_heatmap_key: str | None = None
    if ela_res.get("heatmap") is not None:
        ela_heatmap_key = f"tmp/heatmaps/{app_id or 'unassigned'}/{document_id}_ela.png"
        upload_to_minio(
            ela_heatmap_key,
            encode_image_png(ela_res["heatmap"]),
            content_type="image/png",
            bucket=bucket_name,
        )

    # EXIF (requires local temp file for ExifTool)
    ext = os.path.splitext(raw_key)[1] or ".bin"
    with tempfile.NamedTemporaryFile(suffix=ext, delete=True) as tmp_fh:
        tmp_fh.write(raw_bytes)
        tmp_fh.flush()
        exif_res = check_exif(tmp_fh.name)

    copy_move_res = detect_copy_move(raw_image)
    screen_res = detect_screen_photo(raw_image)

    cached_ocr = _load_cached_ocr_result(document_id, doc) or {}
    bboxes = [w["bbox"] for w in cached_ocr.get("words", []) if w.get("bbox")]
    font_res = detect_font_inconsistency(raw_image, bboxes)

    records = [
        {
            "document_id": document_id,
            "check_type": "ela",
            "is_flagged": bool(ela_res["flagged"]),
            "score": round(float(ela_res["score"]), 4),
            "details": {
                "max_diff": ela_res.get("max_diff"),
                "mean_diff": ela_res.get("mean_diff"),
                "heatmap_path": ela_heatmap_key,
            },
        },
        {
            "document_id": document_id,
            "check_type": "exif_metadata",
            "is_flagged": bool(exif_res["flagged"]),
            "score": round(float(exif_res["score"]), 4),
            "details": {
                "editing_software": exif_res.get("editing_software"),
                "date_inconsistencies": exif_res.get("date_inconsistencies"),
            },
        },
        {
            "document_id": document_id,
            "check_type": "copy_move",
            "is_flagged": bool(copy_move_res["flagged"]),
            "score": round(float(copy_move_res["score"]), 4),
            "details": {"suspicious_pairs": copy_move_res.get("suspicious_pairs_count")},
        },
        {
            "document_id": document_id,
            "check_type": "font_inconsistency",
            "is_flagged": bool(font_res["flagged"]),
            "score": round(float(font_res["score"]), 4),
            "details": {"stroke_cv": font_res.get("stroke_cv")},
        },
        {
            "document_id": document_id,
            "check_type": "screen_photo_moire",
            "is_flagged": bool(screen_res["flagged"]),
            "score": round(float(screen_res["score"]), 4),
            "details": {"peak_ratio": screen_res.get("peak_ratio")},
        },
    ]

    for rec in records:
        delete_rows("tamper_results", document_id=document_id, check_type=rec["check_type"])
    insert_rows("tamper_results", records)

    max_score = max(r["score"] for r in records)
    if app_id:
        publish_sse_event(
            app_id,
            "tampering_checked",
            {"document_id": document_id, "max_tamper_score": max_score},
        )
    return {"document_id": document_id, "max_tamper_score": max_score, "checks": len(records)}


@celery_app.task(bind=True, name="app.workers.gpu_tasks.anomaly_detection", max_retries=2)
def anomaly_detection(self: Any, document_id: str) -> dict[str, Any]:
    """Run autoencoder anomaly detector and persist reconstruction error result."""
    import cv2
    import numpy as np

    from app.ml.anomaly.anomaly_model import DocumentAnomalyDetector

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=True)
    image = decode_document_image(
        download_from_minio(storage_key, bucket=bucket_name),
        mime_type=doc.get("mime_type"),
    )

    detector = DocumentAnomalyDetector.get_instance()
    anomaly_score, error_map = detector.predict(image)
    flagged = anomaly_score >= 0.65

    heatmap_key: str | None = None
    if error_map is not None:
        norm_map = np.clip(error_map * 255.0, 0, 255).astype(np.uint8)
        colored = cv2.applyColorMap(norm_map, cv2.COLORMAP_JET)
        heatmap_key = f"tmp/heatmaps/{app_id or 'unassigned'}/{document_id}_anomaly.png"
        upload_to_minio(
            heatmap_key,
            encode_image_png(colored),
            content_type="image/png",
            bucket=bucket_name,
        )

    delete_rows("tamper_results", document_id=document_id, check_type="autoencoder_anomaly")
    insert_rows(
        "tamper_results",
        [
            {
                "document_id": document_id,
                "check_type": "autoencoder_anomaly",
                "is_flagged": flagged,
                "score": round(float(anomaly_score), 4),
                "details": {"threshold": 0.65, "heatmap_path": heatmap_key},
            }
        ],
    )
    return {
        "document_id": document_id,
        "anomaly_score": round(float(anomaly_score), 4),
        "flagged": flagged,
    }

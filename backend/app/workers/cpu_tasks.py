"""CPU-bound Celery tasks for document ingestion, preprocessing, rules, matching, and scoring."""

from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from typing import Any

from app.ml.extraction.rules import verify_aadhaar_verhoeff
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
    get_minio_client,
    insert_rows,
    publish_sse_event,
    resolve_document_storage_key,
    run_in_db_session,
    settings,
    update_document_metadata,
    update_row,
    upload_to_minio,
)

logger = logging.getLogger(__name__)

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/tiff",
}

MANDATORY_FIELDS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "aadhaar_front": ("aadhaar_number", "name", "dob"),
    "aadhaar_back": ("address", "pin_code"),
    "marksheet": ("student_name", "board", "total_marks", "percentage"),
    "income_certificate": ("annual_income", "certificate_number", "issuing_authority"),
}


def _detect_mime_type(raw_bytes: bytes, filename: str | None = None) -> str:
    """Detect MIME type using libmagic with magic-byte and extension fallbacks."""
    try:
        import magic

        detected = magic.from_buffer(raw_bytes[:4096], mime=True)
        if detected:
            return detected
    except Exception:
        pass

    if raw_bytes.startswith(b"%PDF"):
        return "application/pdf"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    if raw_bytes[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"

    import mimetypes

    guessed, _ = mimetypes.guess_type(filename or "")
    return guessed or "application/octet-stream"


def _remove_borders(image: Any) -> Any:
    """Trim uniform white/black scanner margins around the main document contour."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 30, 120)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image

    h, w = image.shape[:2]
    largest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(largest) < 0.20 * (h * w):
        return image

    x, y, cw, ch = cv2.boundingRect(largest)
    pad = max(8, int(0.01 * min(h, w)))
    x1 = max(0, x - pad)
    y1 = max(0, y - pad)
    x2 = min(w, x + cw + pad)
    y2 = min(h, y + ch + pad)
    return np.ascontiguousarray(image[y1:y2, x1:x2])


def _deskew_image(image: Any) -> tuple[Any, float]:
    """Estimate dominant text/document skew angle and rotate image upright."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    inv = cv2.bitwise_not(gray)
    thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 50:
        return image, 0.0

    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle

    if abs(angle) < 0.5 or abs(angle) > 25.0:
        return image, 0.0

    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        image,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, float(angle)


def _remove_shadows(image: Any) -> Any:
    """Normalize uneven illumination and cast shadows per color channel."""
    import cv2
    import numpy as np

    planes = cv2.split(image)
    normalized_planes = []
    kernel = np.ones((7, 7), np.uint8)
    for plane in planes:
        dilated = cv2.dilate(plane, kernel)
        bg = cv2.medianBlur(dilated, 21)
        diff = 255 - cv2.absdiff(plane, bg)
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX)
        normalized_planes.append(norm.astype(np.uint8))
    return cv2.merge(normalized_planes)


def _apply_clahe_and_denoise(image: Any) -> Any:
    """Apply NLM denoising and LAB-space CLAHE contrast enhancement."""
    import cv2

    denoised = cv2.fastNlMeansDenoisingColored(image, None, 5, 5, 7, 21)
    lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced_l = clahe.apply(l_chan)
    merged = cv2.merge((enhanced_l, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def _compute_quality_scores(image: Any) -> dict[str, float]:
    """Compute blur, glare, and crop-completeness quality scores in [0.0, 1.0]."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    blur_score = float(min(1.0, lap_var / 300.0))

    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    glare_mask = (hsv[:, :, 2] > 245) & (hsv[:, :, 1] < 30)
    glare_ratio = float(np.mean(glare_mask))
    glare_score = float(max(0.0, 1.0 - min(1.0, glare_ratio * 5.0)))

    h, w = gray.shape
    edges = cv2.Canny(gray, 50, 150)
    border_band = max(4, int(0.03 * min(h, w)))
    border_pixels = np.concatenate(
        [
            edges[:border_band, :].ravel(),
            edges[-border_band:, :].ravel(),
            edges[:, :border_band].ravel(),
            edges[:, -border_band:].ravel(),
        ]
    )
    border_edge_density = float(np.mean(border_pixels > 0))
    crop_score = float(max(0.0, 1.0 - min(1.0, border_edge_density * 4.0)))

    overall = round(0.45 * blur_score + 0.30 * glare_score + 0.25 * crop_score, 4)
    return {
        "blur_score": round(blur_score, 4),
        "laplacian_variance": round(lap_var, 2),
        "glare_score": round(glare_score, 4),
        "glare_ratio": round(glare_ratio, 4),
        "crop_score": round(crop_score, 4),
        "overall_quality": overall,
    }


def _extract_doc_fields_map(extractions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Collapse extraction rows for a document into a field_name -> highest-confidence row map."""
    field_map: dict[str, dict[str, Any]] = {}
    for row in extractions:
        name = row.get("field_name") or row.get("name")
        if not name:
            continue
        conf = float(row.get("confidence") or 0.0)
        existing = field_map.get(name)
        if existing is None or conf >= float(existing.get("confidence") or 0.0):
            field_map[name] = row
    return field_map


def _get_extracted_value(row: dict[str, Any] | None) -> Any:
    if not row:
        return None
    for key in ("normalized_value", "raw_value", "field_value", "value"):
        if row.get(key) not in (None, ""):
            return row[key]
    return None


@celery_app.task(bind=True, name="app.workers.cpu_tasks.ingest_document", max_retries=3)
def ingest_document(self: Any, document_id: str) -> dict[str, Any]:
    """Validate MIME type/size, compute SHA-256 and pHash, check duplicates, store metadata."""
    from app.ml.similarity.image_similarity import compute_phash, phash_hamming_distance

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=False)
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    try:
        raw_bytes = download_from_minio(storage_key, bucket=bucket_name)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5)

    max_bytes = int(getattr(settings, "MAX_UPLOAD_SIZE_MB", 15)) * 1024 * 1024
    if len(raw_bytes) == 0 or len(raw_bytes) > max_bytes:
        raise ValueError(f"Document {document_id} size {len(raw_bytes)} exceeds limits")

    filename = doc.get("original_filename") or storage_key
    mime_type = _detect_mime_type(raw_bytes, filename)
    if mime_type not in ALLOWED_MIME_TYPES:
        update_document_metadata(
            document_id,
            {"pipeline_stage": "FAILED", "error_message": f"Unsupported MIME type: {mime_type}"},
            status="FAILED",
            mime_type=mime_type,
        )
        raise ValueError(f"Unsupported MIME type: {mime_type}")

    sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
    image = decode_document_image(raw_bytes, mime_type=mime_type)
    phash = compute_phash(image)

    # Check exact SHA-256 and near-pHash duplicates across existing documents
    duplicates: list[dict[str, Any]] = []
    other_docs = fetch_all("documents")
    for other in other_docs:
        other_id = str(other.get("id"))
        if other_id == str(document_id):
            continue
        other_sha = other.get("sha256_hash")
        other_phash = other.get("phash")
        same_app = str(other.get("application_id")) == app_id
        if other_sha and other_sha == sha256_hash:
            duplicates.append(
                {
                    "document_id": document_id,
                    "comparison_type": "exact_sha256_duplicate",
                    "compared_with": ensure_uuid(other_id),
                    "score": 1.0,
                    "method": "sha256",
                    "details": {
                        "matched_document_id": other_id,
                        "other_application_id": str(other.get("application_id")),
                        "cross_application": not same_app,
                    },
                }
            )
        elif other_phash and phash:
            dist = phash_hamming_distance(phash, other_phash)
            if dist <= 8:
                duplicates.append(
                    {
                        "document_id": document_id,
                        "comparison_type": "phash_duplicate",
                        "compared_with": ensure_uuid(other_id),
                        "score": round(max(0.0, 1.0 - dist / 64.0), 4),
                        "method": "phash_hamming",
                        "details": {
                            "matched_document_id": other_id,
                            "hamming_distance": dist,
                            "other_application_id": str(other.get("application_id")),
                            "cross_application": not same_app,
                        },
                    }
                )

    delete_rows("similarity_scores", document_id=document_id, method="sha256")
    delete_rows("similarity_scores", document_id=document_id, method="phash_hamming")
    if duplicates:
        insert_rows("similarity_scores", duplicates)

    update_document_metadata(
        document_id,
        {
            "pipeline_stage": "INGESTED",
            "ingested_at": datetime.now(timezone.utc).isoformat(),
        },
        mime_type=mime_type,
        sha256_hash=sha256_hash,
        phash=phash,
        file_size_bytes=len(raw_bytes),
        status="PROCESSING",
    )

    result = {
        "document_id": document_id,
        "mime_type": mime_type,
        "sha256_hash": sha256_hash,
        "phash": phash,
        "duplicate_count": len(duplicates),
    }
    if app_id:
        publish_sse_event(app_id, "document_ingested", result)
    return result


@celery_app.task(bind=True, name="app.workers.cpu_tasks.preprocess_image", max_retries=3)
def preprocess_image(self: Any, document_id: str) -> dict[str, Any]:
    """Load raw document, enhance image quality, score blur/glare/crop, upload to MinIO."""
    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    bucket_name = (doc.get("metadata_") or {}).get("bucket") or get_minio_bucket()
    storage_key = resolve_document_storage_key(doc, prefer_preprocessed=False)
    try:
        raw_bytes = download_from_minio(storage_key, bucket=bucket_name)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5)

    image = decode_document_image(raw_bytes, mime_type=doc.get("mime_type"))
    cropped = _remove_borders(image)
    deskewed, skew_angle = _deskew_image(cropped)
    shadow_free = _remove_shadows(deskewed)
    enhanced = _apply_clahe_and_denoise(shadow_free)
    quality = _compute_quality_scores(deskewed)
    quality["skew_angle"] = round(skew_angle, 2)
    quality["status"] = "completed"

    preprocessed_key = f"preprocessed/{app_id or 'unassigned'}/{document_id}.png"
    png_bytes = encode_image_png(enhanced)
    upload_to_minio(preprocessed_key, png_bytes, content_type="image/png", bucket=bucket_name)

    update_document_metadata(
        document_id,
        {
            "preprocessed_path": preprocessed_key,
            "pipeline_stage": "PREPROCESSED",
        },
        quality_scores=quality,
        preprocessing_status="COMPLETED",
        status="PROCESSING",
    )

    result = {
        "document_id": document_id,
        "preprocessed_key": preprocessed_key,
        "quality_scores": quality,
    }
    if app_id:
        publish_sse_event(app_id, "document_preprocessed", result)
    return result


@celery_app.task(bind=True, name="app.workers.cpu_tasks.validate_rules", max_retries=2)
def validate_rules(self: Any, document_id: str) -> dict[str, Any]:
    """Execute deterministic domain rules (Verhoeff, DOB, marks sum, mandatory fields)."""
    import json

    from app.ml.extraction.normalizer import normalize_amount, normalize_date

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    doc_type = doc.get("document_type") or "other"
    app_id = str(doc.get("application_id", ""))
    extractions = fetch_all("extractions", document_id=document_id)
    fields = _extract_doc_fields_map(extractions)
    validations: list[dict[str, Any]] = []

    def add_validation(
        rule_name: str,
        passed: bool,
        reason: str,
        field_name: str | None = None,
        severity: str = "error",
        details: dict[str, Any] | None = None,
    ) -> None:
        status_val = "PASS" if passed else ("WARN" if severity == "warning" else "FAIL")
        merged_details = {"severity": severity, **(details or {})}
        validations.append(
            {
                "document_id": document_id,
                "rule_name": rule_name,
                "field_name": field_name,
                "status": status_val,
                "reason": reason,
                "details": merged_details,
            }
        )

    # 1. Mandatory fields check
    required = MANDATORY_FIELDS_BY_TYPE.get(doc_type, ())
    missing = [f for f in required if _get_extracted_value(fields.get(f)) is None]
    add_validation(
        "mandatory_fields",
        len(missing) == 0,
        "All mandatory fields extracted" if not missing else f"Missing mandatory fields: {missing}",
        field_name=missing[0] if len(missing) == 1 else None,
        severity="error",
        details={"missing_fields": missing, "document_type": doc_type},
    )

    # 2. Aadhaar Verhoeff checksum
    aadhaar_val = _get_extracted_value(fields.get("aadhaar_number"))
    if aadhaar_val is not None:
        valid_verhoeff = verify_aadhaar_verhoeff(str(aadhaar_val))
        add_validation(
            "aadhaar_verhoeff_checksum",
            valid_verhoeff,
            "Valid 12-digit Aadhaar Verhoeff checksum"
            if valid_verhoeff
            else "Invalid Aadhaar checksum or format",
            field_name="aadhaar_number",
            severity="error",
        )

    # 3. Date of Birth plausibility
    dob_raw = _get_extracted_value(fields.get("dob"))
    if dob_raw is not None:
        dob_iso = normalize_date(str(dob_raw))
        plausible = False
        age_years: float | None = None
        if dob_iso:
            try:
                parsed_dob = date.fromisoformat(dob_iso)
                today = date.today()
                age_years = (today - parsed_dob).days / 365.25
                plausible = 14.0 <= age_years <= 80.0 and parsed_dob <= today
            except ValueError:
                plausible = False
        add_validation(
            "dob_plausibility",
            plausible,
            f"DOB {dob_iso or dob_raw} plausible (age={age_years:.1f})"
            if plausible and age_years is not None
            else f"Implausible or unparseable DOB: {dob_raw}",
            field_name="dob",
            severity="error",
            details={"dob_iso": dob_iso, "age_years": round(age_years, 2) if age_years else None},
        )

    # 4. Marksheet sum and percentage consistency
    if doc_type == "marksheet":
        subjects_raw = _get_extracted_value(fields.get("subjects"))
        if isinstance(subjects_raw, str):
            try:
                subjects_raw = json.loads(subjects_raw)
            except ValueError:
                subjects_raw = None
        total_raw = _get_extracted_value(fields.get("total_marks"))
        max_raw = _get_extracted_value(fields.get("max_marks"))
        pct_raw = _get_extracted_value(fields.get("percentage"))

        if isinstance(subjects_raw, list) and total_raw is not None:
            subject_sum = sum(
                float(item.get("marks", 0))
                for item in subjects_raw
                if isinstance(item, dict) and item.get("marks") is not None
            )
            total_val = float(normalize_amount(str(total_raw)) or 0)
            sum_ok = abs(subject_sum - total_val) <= 1.0
            add_validation(
                "marks_sum_consistency",
                sum_ok,
                f"Subject marks sum ({subject_sum}) matches total ({total_val})"
                if sum_ok
                else f"Subject marks sum ({subject_sum}) != total ({total_val})",
                field_name="total_marks",
                severity="error",
                details={"subject_sum": subject_sum, "reported_total": total_val},
            )

        if total_raw is not None and max_raw is not None and pct_raw is not None:
            total_val = float(normalize_amount(str(total_raw)) or 0)
            max_val = float(normalize_amount(str(max_raw)) or 0)
            try:
                pct_val = float(re.sub(r"[^\d.]", "", str(pct_raw)))
            except ValueError:
                pct_val = -1.0
            if max_val > 0 and pct_val >= 0:
                expected_pct = (total_val / max_val) * 100.0
                pct_ok = abs(expected_pct - pct_val) <= 1.0
                add_validation(
                    "percentage_consistency",
                    pct_ok,
                    f"Reported percentage {pct_val}% matches computed {expected_pct:.2f}%"
                    if pct_ok
                    else f"Percentage mismatch: reported {pct_val}% vs computed {expected_pct:.2f}%",
                    field_name="percentage",
                    severity="warning",
                )

    # 5. Income certificate checks
    if doc_type == "income_certificate":
        income_raw = _get_extracted_value(fields.get("annual_income"))
        income_val = normalize_amount(str(income_raw)) if income_raw is not None else None
        income_ok = income_val is not None and 0 < income_val <= 100_000_000
        add_validation(
            "income_plausibility",
            income_ok,
            f"Valid annual income: INR {income_val}" if income_ok else f"Invalid income: {income_raw}",
            field_name="annual_income",
            severity="error",
            details={"annual_income": income_val},
        )
        valid_until_raw = _get_extracted_value(fields.get("validity_date"))
        if valid_until_raw:
            valid_iso = normalize_date(str(valid_until_raw))
            not_expired = False
            if valid_iso:
                try:
                    not_expired = date.fromisoformat(valid_iso) >= date.today()
                except ValueError:
                    not_expired = False
            add_validation(
                "certificate_validity",
                not_expired,
                f"Certificate valid until {valid_iso}"
                if not_expired
                else f"Income certificate expired or invalid date: {valid_until_raw}",
                field_name="validity_date",
                severity="warning",
            )

    delete_rows("validations", document_id=document_id)
    if validations:
        insert_rows("validations", validations)
    update_document_metadata(
        document_id,
        {"pipeline_stage": "VALIDATED"},
        status="PROCESSED",
    )

    passed_count = sum(1 for v in validations if v["status"] == "PASS")
    summary = {
        "document_id": document_id,
        "total_rules": len(validations),
        "passed_rules": passed_count,
        "failed_rules": len(validations) - passed_count,
    }
    if app_id:
        publish_sse_event(app_id, "document_validated", summary)
    return summary


def _extract_application_form_data(app_row: dict[str, Any]) -> dict[str, Any]:
    """Normalize flat or nested (personal/education/financial) form_data into comparison keys."""
    form_data: dict[str, Any] = {}
    nested = app_row.get("form_data")
    if isinstance(nested, dict):
        # Flatten React frontend structured groups if present while preserving top-level keys
        personal = nested.get("personal_details")
        if isinstance(personal, dict):
            form_data.update(personal)
        education = nested.get("education_details")
        if isinstance(education, dict):
            form_data.update(education)
            if "marks_value" in education:
                marks_type = str(education.get("marks_type") or "percentage").lower()
                if marks_type == "percentage" and "percentage" not in form_data:
                    form_data["percentage"] = education["marks_value"]
        financial = nested.get("financial_details")
        if isinstance(financial, dict):
            form_data.update(financial)

        for k, v in nested.items():
            if not isinstance(v, dict) and not str(k).startswith("_"):
                form_data[k] = v

    if "name" not in form_data:
        form_data["name"] = form_data.get("applicant_name") or form_data.get("full_name")
    if "student_name" not in form_data and form_data.get("name"):
        form_data["student_name"] = form_data["name"]
    if "dob" not in form_data:
        form_data["dob"] = form_data.get("date_of_birth")
    if "pin_code" not in form_data and form_data.get("pincode"):
        form_data["pin_code"] = form_data["pincode"]
    if "annual_income" not in form_data:
        form_data["annual_income"] = form_data.get("family_income")
    if "year" not in form_data and form_data.get("passing_year"):
        form_data["year"] = form_data["passing_year"]

    return {k: v for k, v in form_data.items() if v not in (None, "")}


def _score_field_pair(field_name: str, val_a: Any, val_b: Any) -> tuple[float, str, float]:
    """Select the appropriate field matcher and return (score, method, pass_threshold)."""
    from app.ml.similarity.text_similarity import (
        compute_address_similarity,
        compute_exact_match,
        compute_name_similarity,
        compute_numeric_match,
    )

    lname = field_name.lower()
    if lname in {
        "aadhaar_number",
        "dob",
        "date_of_birth",
        "certificate_number",
        "roll_number",
        "gender",
        "pin_code",
        "pincode",
    }:
        return compute_exact_match(str(val_a), str(val_b)), "exact", 1.0
    if "address" in lname:
        return compute_address_similarity(str(val_a), str(val_b)), "address_fuzzy_pin", 0.78
    if any(tok in lname for tok in ("name", "father", "mother", "guardian", "authority", "board")):
        return compute_name_similarity(str(val_a), str(val_b)), "name_fuzzy_phonetic_labse", 0.80
    if any(tok in lname for tok in ("income", "marks", "percentage", "total", "year")):
        tol = (
            1.0
            if "percentage" in lname or "marks" in lname
            else 500.0
            if "income" in lname
            else 0.0
        )
        return compute_numeric_match(val_a, val_b, tolerance=tol), "numeric", 0.85
    return compute_name_similarity(str(val_a), str(val_b)), "fuzzy", 0.80


def _classify_match_status(score: float, threshold: float, method: str) -> str:
    if score >= threshold:
        return "MATCH"
    if method != "exact" and score >= max(0.55, threshold - 0.18):
        return "REVIEW"
    return "MISMATCH"


@celery_app.task(bind=True, name="app.workers.cpu_tasks.match_fields", max_retries=2)
def match_fields(self: Any, application_id: str) -> dict[str, Any]:
    """Compare application form values against extracted document fields."""
    app_row = fetch_one("applications", id=application_id)
    if not app_row:
        raise ValueError(f"Application {application_id} not found")

    form_data = _extract_application_form_data(app_row)
    docs = fetch_all("documents", application_id=application_id)

    matches: list[dict[str, Any]] = []
    for doc in docs:
        doc_id = str(doc["id"])
        doc_label = doc.get("document_type") or "document"
        extractions = fetch_all("extractions", document_id=doc_id)
        field_map = _extract_doc_fields_map(extractions)
        for field_name, form_val in form_data.items():
            ext_val = _get_extracted_value(field_map.get(field_name))
            if ext_val is None:
                continue
            score, method, threshold = _score_field_pair(field_name, form_val, ext_val)
            match_status = _classify_match_status(score, threshold, method)
            matches.append(
                {
                    "application_id": application_id,
                    "field_name": field_name,
                    "source_a": "form_data",
                    "source_b": f"document:{doc_label}:{doc_id[:8]}",
                    "value_a": str(form_val),
                    "value_b": str(ext_val),
                    "match_score": round(score, 4),
                    "match_methods": {
                        "method": method,
                        "comparison_type": "form_vs_document",
                        "document_id": doc_id,
                        "document_type": doc_label,
                        "threshold": threshold,
                    },
                    "status": match_status,
                    "reason": (
                        f"Form {field_name} matches {doc_label} ({score:.2f})"
                        if match_status == "MATCH"
                        else f"Form {field_name} differs from {doc_label} ({score:.2f})"
                    ),
                }
            )

    delete_rows("matches", application_id=application_id, source_a="form_data")
    if matches:
        insert_rows("matches", matches)

    avg_score = round(sum(m["match_score"] for m in matches) / len(matches), 4) if matches else 0.0
    summary = {
        "application_id": application_id,
        "comparisons": len(matches),
        "matched_count": sum(1 for m in matches if m["status"] == "MATCH"),
        "mean_similarity": avg_score,
    }
    publish_sse_event(application_id, "fields_matched", summary)
    return summary


@celery_app.task(bind=True, name="app.workers.cpu_tasks.cross_document_consistency", max_retries=2)
def cross_document_consistency(self: Any, application_id: str) -> dict[str, Any]:
    """Compare shared fields across every pair of documents in an application."""
    docs = fetch_all("documents", application_id=application_id)
    doc_fields: dict[str, dict[str, Any]] = {}
    for doc in docs:
        doc_id = str(doc["id"])
        extractions = fetch_all("extractions", document_id=doc_id)
        mapped = _extract_doc_fields_map(extractions)
        if "name" not in mapped:
            mapped["name"] = mapped.get("student_name") or mapped.get("applicant_name") or {}
            if not mapped["name"]:
                mapped.pop("name", None)
        doc_fields[doc_id] = mapped

    shared_keys = ("name", "father_name", "dob", "gender", "address", "pin_code")
    pair_matches: list[dict[str, Any]] = []
    for doc_a, doc_b in combinations(docs, 2):
        id_a, id_b = str(doc_a["id"]), str(doc_b["id"])
        label_a = doc_a.get("document_type") or "doc_a"
        label_b = doc_b.get("document_type") or "doc_b"
        fields_a, fields_b = doc_fields[id_a], doc_fields[id_b]
        for field_name in shared_keys:
            val_a = _get_extracted_value(fields_a.get(field_name))
            val_b = _get_extracted_value(fields_b.get(field_name))
            if val_a is None or val_b is None:
                continue
            score, method, threshold = _score_field_pair(field_name, val_a, val_b)
            match_status = _classify_match_status(score, threshold, method)
            pair_matches.append(
                {
                    "application_id": application_id,
                    "field_name": field_name,
                    "source_a": f"document:{label_a}:{id_a[:8]}",
                    "source_b": f"document:{label_b}:{id_b[:8]}",
                    "value_a": str(val_a),
                    "value_b": str(val_b),
                    "match_score": round(score, 4),
                    "match_methods": {
                        "method": method,
                        "comparison_type": "cross_document",
                        "source_document_id": id_a,
                        "target_document_id": id_b,
                        "threshold": threshold,
                    },
                    "status": match_status,
                    "reason": (
                        f"{label_a} and {label_b} agree on {field_name} ({score:.2f})"
                        if match_status == "MATCH"
                        else f"Cross-document mismatch on {field_name} between {label_a} and {label_b} ({score:.2f})"
                    ),
                }
            )

    # Clear prior cross-document match rows before inserting updated comparisons
    async def _delete_cross_doc(session: Any) -> None:
        from sqlalchemy import delete as sa_delete
        from app.models.match import Match

        stmt = sa_delete(Match).where(
            Match.application_id == ensure_uuid(application_id),
            Match.source_a != "form_data",
        )
        await session.execute(stmt)

    run_in_db_session(_delete_cross_doc)
    if pair_matches:
        insert_rows("matches", pair_matches)

    summary = {
        "application_id": application_id,
        "cross_doc_comparisons": len(pair_matches),
        "inconsistent_count": sum(1 for m in pair_matches if m["status"] != "MATCH"),
    }
    publish_sse_event(application_id, "cross_document_checked", summary)
    return summary


@celery_app.task(bind=True, name="app.workers.cpu_tasks.check_duplicates", max_retries=2)
def check_duplicates(self: Any, document_id: str) -> dict[str, Any]:
    """Search for duplicate documents by pHash Hamming distance and unique identifier fields."""
    from app.ml.similarity.image_similarity import phash_hamming_distance

    doc = fetch_one("documents", id=document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found")

    app_id = str(doc.get("application_id", ""))
    target_phash = doc.get("phash")
    my_fields = _extract_doc_fields_map(fetch_all("extractions", document_id=document_id))
    id_fields = {
        k: str(_get_extracted_value(my_fields.get(k)))
        for k in ("aadhaar_number", "certificate_number", "roll_number")
        if _get_extracted_value(my_fields.get(k)) is not None
    }

    findings: list[dict[str, Any]] = []
    fraud_links: list[dict[str, Any]] = []
    other_docs = fetch_all("documents")
    for other in other_docs:
        other_id = str(other.get("id"))
        if other_id == str(document_id):
            continue
        other_app = str(other.get("application_id", ""))
        cross_app = other_app != app_id
        other_phash = other.get("phash")
        if target_phash and other_phash:
            dist = phash_hamming_distance(target_phash, other_phash)
            if dist <= 10:
                sim_score = round(max(0.0, 1.0 - dist / 64.0), 4)
                findings.append(
                    {
                        "document_id": document_id,
                        "comparison_type": "duplicate_phash",
                        "compared_with": ensure_uuid(other_id),
                        "score": sim_score,
                        "method": "phash_hamming",
                        "details": {
                            "matched_document_id": other_id,
                            "hamming_distance": dist,
                            "other_application_id": other_app,
                            "cross_application": cross_app,
                        },
                    }
                )
                if cross_app and dist <= 6:
                    fraud_links.append(
                        {
                            "application_a": app_id,
                            "application_b": other_app,
                            "link_type": "DUPLICATE_IMAGE_PHASH",
                            "confidence": sim_score,
                            "details": {
                                "document_a": document_id,
                                "document_b": other_id,
                                "hamming_distance": dist,
                            },
                        }
                    )

        if id_fields and cross_app:
            other_fields = _extract_doc_fields_map(fetch_all("extractions", document_id=other_id))
            for key, my_val in id_fields.items():
                other_val = _get_extracted_value(other_fields.get(key))
                if other_val is not None and str(other_val).strip() == my_val.strip():
                    findings.append(
                        {
                            "document_id": document_id,
                            "comparison_type": f"duplicate_field_{key}",
                            "compared_with": ensure_uuid(other_id),
                            "score": 1.0,
                            "method": "field_exact",
                            "details": {
                                "matched_document_id": other_id,
                                "field_name": key,
                                "other_application_id": other_app,
                                "cross_application": True,
                            },
                        }
                    )
                    fraud_links.append(
                        {
                            "application_a": app_id,
                            "application_b": other_app,
                            "link_type": f"DUPLICATE_{key.upper()}",
                            "confidence": 1.0,
                            "details": {
                                "field_name": key,
                                "document_a": document_id,
                                "document_b": other_id,
                            },
                        }
                    )

    delete_rows("similarity_scores", document_id=document_id, method="phash_hamming")
    delete_rows("similarity_scores", document_id=document_id, method="field_exact")
    if findings:
        insert_rows("similarity_scores", findings)

    if app_id:
        async def _sync_fraud_links(session: Any) -> None:
            from sqlalchemy import delete as sa_delete
            from app.models.fraud_link import FraudLink

            app_uuid = ensure_uuid(app_id)
            doc_str = str(document_id)
            # Remove prior automated links originating from this document for idempotency
            await session.execute(
                sa_delete(FraudLink).where(
                    FraudLink.application_a == app_uuid,
                    FraudLink.details["document_a"].astext == doc_str,
                )
            )
            for link in fraud_links:
                session.add(
                    FraudLink(
                        application_a=app_uuid,
                        application_b=ensure_uuid(link["application_b"]),
                        link_type=link["link_type"],
                        confidence=float(link["confidence"]),
                        details=link.get("details"),
                    )
                )

        run_in_db_session(_sync_fraud_links)

    return {"document_id": document_id, "duplicate_findings": len(findings)}


def _load_decision_thresholds() -> tuple[float, float]:
    """Load auto_verify and reject thresholds from `thresholds` table or settings fallback."""
    auto_thr = float(getattr(settings, "AUTO_VERIFY_THRESHOLD", 0.25))
    reject_thr = float(getattr(settings, "REJECT_THRESHOLD", 0.70))
    try:
        rows = fetch_all("thresholds")
        for row in rows:
            name = str(row.get("name", "")).strip().lower()
            val = row.get("value")
            if val is None:
                continue
            if name in {"auto_verify_threshold", "auto_verify_risk_max"}:
                auto_thr = float(val)
            elif name in {"reject_threshold", "auto_reject_risk_min"}:
                reject_thr = float(val)
    except Exception as exc:
        logger.debug("Falling back to default risk thresholds: %s", exc)
    return auto_thr, reject_thr


@celery_app.task(bind=True, name="app.workers.cpu_tasks.compute_risk_score", max_retries=2)
def compute_risk_score(self: Any, application_id: str) -> dict[str, Any]:
    """Aggregate matches, validations, tampering, and duplicates into final decision & flags."""
    app_row = fetch_one("applications", id=application_id)
    if not app_row:
        raise ValueError(f"Application {application_id} not found")

    docs = fetch_all("documents", application_id=application_id)
    matches = fetch_all("matches", application_id=application_id)

    validations: list[dict[str, Any]] = []
    tamper_results: list[dict[str, Any]] = []
    sim_scores: list[dict[str, Any]] = []
    quality_values: list[float] = []

    for doc in docs:
        doc_id = str(doc["id"])
        doc_vals = fetch_all("validations", document_id=doc_id)
        doc_tampers = fetch_all("tamper_results", document_id=doc_id)
        doc_sims = fetch_all("similarity_scores", document_id=doc_id)
        validations.extend(doc_vals)
        tamper_results.extend(doc_tampers)
        sim_scores.extend(doc_sims)

        q = doc.get("quality_scores")
        if isinstance(q, dict) and q.get("overall_quality") is not None:
            quality_values.append(float(q["overall_quality"]))

    if matches:
        mismatch_ratios = [1.0 - float(m.get("match_score") or 0.0) for m in matches]
        field_risk = sum(mismatch_ratios) / len(mismatch_ratios)
    else:
        field_risk = 0.50

    fail_vals = [v for v in validations if v.get("status") == "FAIL"]
    warn_vals = [v for v in validations if v.get("status") == "WARN"]
    rule_risk = min(1.0, len(fail_vals) * 0.35 + len(warn_vals) * 0.10)

    tamper_scores = [float(t.get("score") or 0.0) for t in tamper_results]
    flagged_tampers = [t for t in tamper_results if bool(t.get("is_flagged"))]
    tamper_risk = max(tamper_scores) if tamper_scores else 0.0

    dup_findings = [
        s
        for s in sim_scores
        if "duplicate" in str(s.get("comparison_type", ""))
        and bool((s.get("details") or {}).get("cross_application", True))
    ]
    duplicate_risk = max((float(d.get("score") or 0.0) for d in dup_findings), default=0.0)

    quality_risk = 1.0 - (sum(quality_values) / len(quality_values)) if quality_values else 0.25

    risk_score = round(
        min(
            1.0,
            0.30 * field_risk
            + 0.25 * rule_risk
            + 0.25 * tamper_risk
            + 0.10 * duplicate_risk
            + 0.10 * quality_risk,
        ),
        4,
    )

    auto_verify_thr, reject_thr = _load_decision_thresholds()
    reason_codes: list[str] = []
    reason_details: list[str] = []
    flags_to_insert: list[dict[str, Any]] = []

    if fail_vals:
        reason_codes.append("RULE_VALIDATION_FAILED")
        for v in fail_vals:
            msg = v.get("reason") or v.get("rule_name", "rule_failed")
            reason_details.append(msg)
            flags_to_insert.append(
                {
                    "application_id": application_id,
                    "document_id": v.get("document_id"),
                    "flag_type": "RULE_FAILURE",
                    "severity": "HIGH",
                    "field_name": v.get("field_name"),
                    "title": f"Validation Failed: {v.get('rule_name')}",
                    "description": msg,
                    "evidence": v.get("details") or {},
                    "status": "OPEN",
                }
            )

    if flagged_tampers:
        reason_codes.append("TAMPER_SIGNAL_DETECTED")
        reason_details.append(f"{len(flagged_tampers)} tampering/anomaly signal(s) triggered")
        for t in flagged_tampers:
            check_name = t.get("check_type", "tamper")
            flags_to_insert.append(
                {
                    "application_id": application_id,
                    "document_id": t.get("document_id"),
                    "flag_type": "TAMPER_DETECTED",
                    "severity": "CRITICAL" if float(t.get("score") or 0.0) >= 0.8 else "HIGH",
                    "field_name": None,
                    "title": f"Forensic Anomaly: {check_name}",
                    "description": f"{check_name} check scored {float(t.get('score') or 0.0):.2f}",
                    "evidence": t.get("details") or {},
                    "status": "OPEN",
                }
            )

    if dup_findings:
        reason_codes.append("CROSS_APP_DUPLICATE_FOUND")
        reason_details.append(f"{len(dup_findings)} cross-application duplicate indicator(s) found")
        for d in dup_findings:
            flags_to_insert.append(
                {
                    "application_id": application_id,
                    "document_id": d.get("document_id"),
                    "flag_type": "DUPLICATE_DOCUMENT",
                    "severity": "CRITICAL",
                    "field_name": (d.get("details") or {}).get("field_name"),
                    "title": f"Duplicate Detected ({d.get('comparison_type')})",
                    "description": f"Matched document {d.get('compared_with')} across another application (score={float(d.get('score') or 0.0):.2f})",
                    "evidence": d.get("details") or {},
                    "status": "OPEN",
                }
            )

    non_matching = [m for m in matches if m.get("status") != "MATCH"]
    if non_matching:
        reason_codes.append("FIELD_MISMATCH")
        mismatched_fields = sorted({str(m.get("field_name", "")) for m in non_matching})
        reason_details.append(f"Field mismatches: {', '.join(mismatched_fields)}")
        for m in non_matching:
            flags_to_insert.append(
                {
                    "application_id": application_id,
                    "document_id": (m.get("match_methods") or {}).get("document_id")
                    or (m.get("match_methods") or {}).get("source_document_id"),
                    "flag_type": "FIELD_MISMATCH",
                    "severity": "HIGH" if m.get("status") == "MISMATCH" else "MEDIUM",
                    "field_name": m.get("field_name"),
                    "title": f"Field Mismatch: {m.get('field_name')}",
                    "description": m.get("reason") or "Extracted value does not match declared form value",
                    "evidence": {
                        "source_a": m.get("source_a"),
                        "source_b": m.get("source_b"),
                        "value_a": m.get("value_a"),
                        "value_b": m.get("value_b"),
                        "match_score": m.get("match_score"),
                    },
                    "status": "OPEN",
                }
            )

    has_failed_docs = (not docs) or any(d.get("status") == "FAILED" for d in docs)
    if has_failed_docs:
        outcome = "NEEDS_REVIEW"
        reason_codes.append("DOCUMENT_PROCESSING_FAILED")
        reason_details.append("One or more documents encountered processing errors")
    elif risk_score >= reject_thr or (tamper_risk >= 0.85 and len(flagged_tampers) >= 2):
        outcome = "REJECTED"
    elif risk_score < auto_verify_thr and not fail_vals and not flagged_tampers and not dup_findings and not non_matching:
        outcome = "AUTO_VERIFIED"
        reason_codes.append("ALL_CHECKS_PASSED")
    else:
        outcome = "NEEDS_REVIEW"

    explanation_text = (
        f"Automated risk assessment scored {risk_score:.2f} "
        f"(field={field_risk:.2f}, rules={rule_risk:.2f}, tamper={tamper_risk:.2f}, "
        f"duplicate={duplicate_risk:.2f}, quality={quality_risk:.2f}) -> {outcome}. "
        + ("; ".join(reason_details) if reason_details else "All automated verification checks passed.")
    )

    # Clear prior automated open flags for idempotency on re-scoring
    async def _replace_automated_flags(session: Any) -> None:
        from sqlalchemy import delete as sa_delete
        from app.models.flag import Flag, FlagStatus

        await session.execute(
            sa_delete(Flag).where(
                Flag.application_id == ensure_uuid(application_id),
                Flag.status == FlagStatus.OPEN,
            )
        )

    run_in_db_session(_replace_automated_flags)
    if flags_to_insert:
        insert_rows("flags", flags_to_insert)

    # Update document terminal verification status (FLAGGED if doc has FAIL rules, tampering, or duplicate)
    flagged_doc_ids = {
        str(f.get("document_id")) for f in flags_to_insert if f.get("document_id") is not None
    }
    for doc in docs:
        doc_id = str(doc["id"])
        if doc.get("status") == "FAILED":
            continue
        new_doc_status = "FLAGGED" if doc_id in flagged_doc_ids else "VERIFIED"
        update_row("documents", doc_id, {"status": new_doc_status})

    now = datetime.now(timezone.utc)
    insert_rows(
        "decisions",
        [
            {
                "application_id": application_id,
                "decision_type": "AUTOMATED",
                "decision": outcome,
                "risk_score": risk_score,
                "reason_codes": reason_codes or ["ALL_CHECKS_PASSED"],
                "explanation": explanation_text,
                "decided_by": None,
            }
        ],
    )
    update_row(
        "applications",
        application_id,
        {
            "status": outcome,
            "risk_score": risk_score,
            "completed_at": now,
        },
    )

    payload = {
        "application_id": application_id,
        "decision": outcome,
        "risk_score": risk_score,
        "reason_codes": reason_codes,
        "explanation": explanation_text,
        "components": {
            "field_risk": round(field_risk, 4),
            "rule_risk": round(rule_risk, 4),
            "tamper_risk": round(tamper_risk, 4),
            "duplicate_risk": round(duplicate_risk, 4),
            "quality_risk": round(quality_risk, 4),
        },
        "flag_count": len(flags_to_insert),
    }
    publish_sse_event(application_id, "decision_ready", payload)
    return payload


@celery_app.task(name="app.workers.cpu_tasks.cleanup_stale_artifacts")
def cleanup_stale_artifacts() -> dict[str, Any]:
    """Periodic Celery Beat task to delete expired temporary files and heatmaps."""
    retention_hours = int(getattr(settings, "TEMP_RETENTION_HOURS", 24))
    cutoff = datetime.now(timezone.utc) - timedelta(hours=retention_hours)
    deleted_objects = 0

    try:
        client = get_minio_client()
        bucket = get_minio_bucket()
        if client.bucket_exists(bucket):
            for obj in client.list_objects(bucket, prefix="tmp/", recursive=True):
                if obj.last_modified and obj.last_modified.replace(tzinfo=timezone.utc) < cutoff:
                    client.remove_object(bucket, obj.object_name)
                    deleted_objects += 1
    except Exception as exc:
        logger.warning("MinIO temp cleanup skipped or failed: %s", exc)

    tmp_dir = "/tmp/approval_portal"
    if os.path.isdir(tmp_dir):
        cutoff_ts = cutoff.timestamp()
        for root, _, files in os.walk(tmp_dir):
            for fname in files:
                fpath = os.path.join(root, fname)
                if os.path.getmtime(fpath) < cutoff_ts:
                    os.remove(fpath)
                    deleted_objects += 1

    return {"deleted_objects": deleted_objects, "cutoff_utc": cutoff.isoformat()}


@celery_app.task(name="app.workers.cpu_tasks.cleanup_stalled_applications")
def cleanup_stalled_applications() -> dict[str, Any]:
    """Periodic Celery Beat task transitioning applications stuck in PROCESSING for > 2 hours."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=2)

    async def _sweep(session: Any) -> int:
        from sqlalchemy import select as sa_select
        from app.models.application import Application, ApplicationStatus
        from app.models.flag import Flag, FlagSeverity, FlagStatus

        stmt = sa_select(Application).where(
            Application.status == ApplicationStatus.PROCESSING,
            Application.updated_at < cutoff,
        )
        rows = list((await session.execute(stmt)).scalars().all())
        now = datetime.now(timezone.utc)
        for app_obj in rows:
            form_data = dict(app_obj.form_data or {})
            form_data["_pipeline_error"] = {
                "message": "Processing timed out after 2 hours",
                "timestamp": now.isoformat(),
            }
            app_obj.form_data = form_data
            app_obj.status = ApplicationStatus.NEEDS_REVIEW
            app_obj.updated_at = now
            session.add(
                Flag(
                    application_id=app_obj.id,
                    flag_type="PIPELINE_TIMEOUT",
                    severity=FlagSeverity.CRITICAL,
                    title="Verification Pipeline Timeout",
                    description="Application exceeded 2 hours in PROCESSING state and requires manual review.",
                    status=FlagStatus.OPEN,
                )
            )
        return len(rows)

    updated = 0
    try:
        updated = int(run_in_db_session(_sweep))
    except Exception as exc:
        logger.warning("Stalled application sweep skipped or failed: %s", exc)

    return {"stalled_transitioned": updated}

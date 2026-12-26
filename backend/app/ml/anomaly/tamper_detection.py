"""Forensic tampering detection signals: ELA, EXIF, copy-move, font consistency, moire."""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path
from typing import Any, Sequence

import numpy as np

logger = logging.getLogger(__name__)

_EDITING_SOFTWARE_KEYWORDS = (
    "photoshop",
    "gimp",
    "canva",
    "lightroom",
    "illustrator",
    "coreldraw",
    "snapseed",
    "picsart",
    "pixelmator",
    "affinity",
    "paint.net",
    "inkscape",
    "foxit",
    "ilovepdf",
)


def run_ela(image: Any, quality: int = 90, scale: float = 15.0) -> dict[str, Any]:
    """Perform Error Level Analysis (ELA) and return score, flag, and heatmap image."""
    import cv2

    arr = np.asarray(image)
    if arr.ndim == 2:
        bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    else:
        bgr = arr

    ok, encoded = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return {"score": 0.0, "flagged": False, "heatmap": None, "max_diff": 0.0, "mean_diff": 0.0}

    recompressed = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    diff = cv2.absdiff(bgr, recompressed).astype(np.float32)
    gray_diff = np.mean(diff, axis=2)

    mean_diff = float(np.mean(gray_diff))
    std_diff = float(np.std(gray_diff))
    p99_diff = float(np.percentile(gray_diff, 99))
    max_diff = float(np.max(gray_diff))

    # Localized spliced patches exhibit high 99th-percentile spike relative to baseline
    spike_ratio = (p99_diff - mean_diff) / max(std_diff + 1.0, 1.0)
    score = float(min(1.0, max(0.0, (spike_ratio - 2.5) / 8.0)))

    amplified = np.clip(diff * scale, 0, 255).astype(np.uint8)
    heatmap = cv2.applyColorMap(cv2.cvtColor(amplified, cv2.COLOR_BGR2GRAY), cv2.COLORMAP_INFERNO)

    return {
        "score": round(score, 4),
        "flagged": score >= 0.60,
        "heatmap": heatmap,
        "mean_diff": round(mean_diff, 3),
        "max_diff": round(max_diff, 3),
    }


def check_exif(filepath: str | Path) -> dict[str, Any]:
    """Inspect document metadata via ExifTool (or PIL fallback) for tampering indicators."""
    path = str(filepath)
    metadata: dict[str, Any] = {}

    try:
        proc = subprocess.run(
            ["exiftool", "-j", "-n", path],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list) and parsed:
                metadata = parsed[0]
    except Exception as exc:
        logger.debug("ExifTool unavailable, falling back to PIL EXIF: %s", exc)

    if not metadata:
        try:
            from PIL import ExifTags, Image

            with Image.open(path) as img:
                raw_exif = img.getexif()
                metadata = {ExifTags.TAGS.get(k, str(k)): str(v) for k, v in raw_exif.items()}
                metadata.update({k: str(v) for k, v in img.info.items() if isinstance(v, (str, int, float))})
        except Exception:
            metadata = {}

    sw_fields = " ".join(
        str(metadata.get(k, ""))
        for k in ("Software", "CreatorTool", "Producer", "Creator", "HistorySoftwareAgent", "ProcessingSoftware")
    ).lower()
    matched_tools = [kw for kw in _EDITING_SOFTWARE_KEYWORDS if kw in sw_fields]

    date_inconsistencies: list[str] = []
    create_dt = str(metadata.get("CreateDate") or metadata.get("DateTimeOriginal") or "")
    modify_dt = str(metadata.get("ModifyDate") or metadata.get("DateTime") or "")
    if create_dt and modify_dt and modify_dt < create_dt:
        date_inconsistencies.append(f"ModifyDate ({modify_dt}) precedes CreateDate ({create_dt})")

    score = 0.0
    if matched_tools:
        score += 0.70
    if date_inconsistencies:
        score += 0.30
    score = min(1.0, score)

    return {
        "flagged": score >= 0.50,
        "score": round(score, 4),
        "editing_software": matched_tools,
        "date_inconsistencies": date_inconsistencies,
        "metadata": {k: metadata[k] for k in list(metadata.keys())[:30]},
    }


def detect_copy_move(image: Any, min_spatial_dist: float = 35.0) -> dict[str, Any]:
    """Detect duplicated/cloned regions within the same image via ORB/SIFT keypoint matching."""
    import cv2

    arr = np.asarray(image)
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY) if arr.ndim == 3 else arr

    detector = None
    norm_type = cv2.NORM_L2
    try:
        detector = cv2.SIFT_create(nfeatures=1500)
        norm_type = cv2.NORM_L2
    except Exception:
        detector = cv2.ORB_create(nfeatures=1500)
        norm_type = cv2.NORM_HAMMING

    keypoints, descriptors = detector.detectAndCompute(gray, None)
    if descriptors is None or len(keypoints) < 10:
        return {"flagged": False, "score": 0.0, "suspicious_pairs_count": 0, "regions": []}

    matcher = cv2.BFMatcher(norm_type)
    knn = matcher.knnMatch(descriptors, descriptors, k=4)

    suspicious_pairs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for neighbors in knn:
        if len(neighbors) < 2:
            continue
        query_idx = neighbors[0].queryIdx
        pt1 = keypoints[query_idx].pt
        # Compare non-self matches with low descriptor distance & large spatial separation
        candidates = [m for m in neighbors if m.trainIdx != query_idx]
        if len(candidates) < 2:
            continue
        best, second = candidates[0], candidates[1]
        if best.distance < 0.75 * second.distance:
            pt2 = keypoints[best.trainIdx].pt
            spatial_dist = float(np.hypot(pt1[0] - pt2[0], pt1[1] - pt2[1]))
            if spatial_dist >= min_spatial_dist:
                suspicious_pairs.append((pt1, pt2))

    count = len(suspicious_pairs)
    score = round(min(1.0, count / 25.0), 4)
    return {
        "flagged": count >= 12,
        "score": score,
        "suspicious_pairs_count": count,
        "regions": [
            {"src": [round(p1[0], 1), round(p1[1], 1)], "dst": [round(p2[0], 1), round(p2[1], 1)]}
            for p1, p2 in suspicious_pairs[:20]
        ],
    }


def detect_font_inconsistency(image: Any, bboxes: Sequence[Sequence[int]]) -> dict[str, Any]:
    """Analyze stroke-width coefficient of variation across OCR word bounding boxes."""
    import cv2

    if not bboxes or len(bboxes) < 4:
        return {"flagged": False, "score": 0.0, "stroke_cv": 0.0}

    arr = np.asarray(image)
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY) if arr.ndim == 3 else arr
    h, w = gray.shape

    stroke_widths: list[float] = []
    for box in bboxes[:120]:
        if len(box) < 4:
            continue
        x1, y1, x2, y2 = int(max(0, box[0])), int(max(0, box[1])), int(min(w, box[2])), int(min(h, box[3]))
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        crop = gray[y1:y2, x1:x2]
        _, bw = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        dist = cv2.distanceTransform(bw, cv2.DIST_L2, 3)
        fg = dist[bw > 0]
        if fg.size >= 10:
            stroke_widths.append(float(np.median(fg) * 2.0))

    if len(stroke_widths) < 4:
        return {"flagged": False, "score": 0.0, "stroke_cv": 0.0}

    mean_sw = float(np.mean(stroke_widths))
    std_sw = float(np.std(stroke_widths))
    cv_val = std_sw / max(mean_sw, 1e-4)

    # Normal printed documents exhibit moderate variation across headings/body; extreme CV flags splicing
    score = float(min(1.0, max(0.0, (cv_val - 0.55) / 0.75)))
    return {
        "flagged": score >= 0.65,
        "score": round(score, 4),
        "stroke_cv": round(cv_val, 4),
    }


def detect_screen_photo(image: Any) -> dict[str, Any]:
    """Detect moire grid periodicity via 2D FFT power spectrum analysis."""
    import cv2

    arr = np.asarray(image)
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY) if arr.ndim == 3 else arr
    resized = cv2.resize(gray, (512, 512), interpolation=cv2.INTER_AREA).astype(np.float32)

    f = np.fft.fft2(resized)
    fshift = np.fft.fftshift(f)
    magnitude = np.log1p(np.abs(fshift))

    cy, cx = 256, 256
    yy, xx = np.ogrid[:512, :512]
    radius = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)

    # Examine mid-to-high frequency annular band (avoiding DC & horizontal/vertical axis lines)
    band_mask = (radius >= 30) & (radius <= 200) & (np.abs(yy - cy) > 4) & (np.abs(xx - cx) > 4)
    band_vals = magnitude[band_mask]
    if band_vals.size == 0:
        return {"flagged": False, "score": 0.0, "peak_ratio": 1.0}

    median_energy = float(np.median(band_vals))
    p999_energy = float(np.percentile(band_vals, 99.9))
    peak_ratio = p999_energy / max(median_energy, 1e-4)

    score = float(min(1.0, max(0.0, (peak_ratio - 1.65) / 0.90)))
    return {
        "flagged": score >= 0.60,
        "score": round(score, 4),
        "peak_ratio": round(peak_ratio, 4),
    }

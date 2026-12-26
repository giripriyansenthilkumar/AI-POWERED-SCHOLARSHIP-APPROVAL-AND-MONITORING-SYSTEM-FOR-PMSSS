"""Text similarity engine combining fuzzy, phonetic, transliteration, and LaBSE signals."""

from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any

from app.ml.extraction.normalizer import (
    normalize_address,
    normalize_amount,
    normalize_date,
    normalize_name,
    transliterate_indic,
)

logger = logging.getLogger(__name__)

_PIN_CODE_RE = re.compile(r"\b([1-9]\d{5})\b")
_NON_ASCII_RE = re.compile(r"[^\x00-\x7F]")


def _token_sort_ratio(a: str, b: str) -> float:
    """Compute RapidFuzz token_sort_ratio normalized to [0.0, 1.0]."""
    try:
        from rapidfuzz import fuzz

        return float(fuzz.token_sort_ratio(a, b)) / 100.0
    except Exception:
        sa = " ".join(sorted(a.lower().split()))
        sb = " ".join(sorted(b.lower().split()))
        return float(SequenceMatcher(None, sa, sb).ratio())


def _metaphone_code(token: str) -> str:
    """Return Metaphone code via jellyfish with lightweight consonant-skeleton fallback."""
    try:
        import jellyfish

        return jellyfish.metaphone(token)
    except Exception:
        cleaned = re.sub(r"[^a-z]", "", token.lower())
        if not cleaned:
            return ""
        # Collapse vowels after first character and repeated letters
        head = cleaned[0]
        tail = re.sub(r"[aeiouhwy]", "", cleaned[1:])
        code = head + tail
        return re.sub(r"(.)\1+", r"\1", code)


def _phonetic_similarity(a: str, b: str) -> float:
    """Compare token-level Metaphone phonetic signatures."""
    toks_a = sorted(_metaphone_code(t) for t in a.split() if t)
    toks_b = sorted(_metaphone_code(t) for t in b.split() if t)
    if not toks_a or not toks_b:
        return 0.0
    sig_a = " ".join(toks_a)
    sig_b = " ".join(toks_b)
    return float(SequenceMatcher(None, sig_a, sig_b).ratio())


@lru_cache(maxsize=1)
def _get_labse_model() -> Any:
    """Lazily load LaBSE sentence-transformer model if available locally or cached."""
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer("sentence-transformers/LaBSE")
    except Exception as exc:
        logger.debug("LaBSE model unavailable; continuing without LaBSE signal: %s", exc)
        return None


def _labse_cosine_similarity(a: str, b: str) -> float | None:
    """Compute cosine similarity between LaBSE embeddings in [0.0, 1.0]."""
    model = _get_labse_model()
    if model is None:
        return None
    try:
        import numpy as np

        vecs = model.encode([a, b], normalize_embeddings=True)
        sim = float(np.dot(vecs[0], vecs[1]))
        return float(max(0.0, min(1.0, sim)))
    except Exception as exc:
        logger.debug("LaBSE encoding failed: %s", exc)
        return None


def compute_name_similarity(a: str, b: str) -> float:
    """Compute weighted name similarity across fuzzy, Metaphone, transliteration, and LaBSE."""
    if not a or not b:
        return 0.0

    norm_a = normalize_name(a).lower()
    norm_b = normalize_name(b).lower()
    if norm_a == norm_b:
        return 1.0

    fuzzy_score = _token_sort_ratio(norm_a, norm_b)
    phonetic_score = _phonetic_similarity(norm_a, norm_b)

    # Transliteration re-comparison when either string contains non-ASCII Indic text
    if _NON_ASCII_RE.search(a) or _NON_ASCII_RE.search(b):
        tr_a = normalize_name(transliterate_indic(a)).lower()
        tr_b = normalize_name(transliterate_indic(b)).lower()
        fuzzy_score = max(fuzzy_score, _token_sort_ratio(tr_a, tr_b))
        phonetic_score = max(phonetic_score, _phonetic_similarity(tr_a, tr_b))

    labse_score = _labse_cosine_similarity(a.strip(), b.strip())
    if labse_score is not None:
        combined = 0.40 * fuzzy_score + 0.25 * phonetic_score + 0.35 * labse_score
    else:
        combined = 0.62 * fuzzy_score + 0.38 * phonetic_score
    return round(float(max(0.0, min(1.0, combined))), 4)


def compute_address_similarity(a: str, b: str) -> float:
    """Compute address similarity with Indian abbreviation expansion and 6-digit PIN gate."""
    if not a or not b:
        return 0.0

    pin_a = _PIN_CODE_RE.search(a)
    pin_b = _PIN_CODE_RE.search(b)
    pin_mismatch = bool(pin_a and pin_b and pin_a.group(1) != pin_b.group(1))

    norm_a = normalize_address(a).lower()
    norm_b = normalize_address(b).lower()
    if norm_a == norm_b and not pin_mismatch:
        return 1.0

    fuzzy_score = _token_sort_ratio(norm_a, norm_b)
    phonetic_score = _phonetic_similarity(norm_a, norm_b)

    if _NON_ASCII_RE.search(a) or _NON_ASCII_RE.search(b):
        tr_a = normalize_address(transliterate_indic(a)).lower()
        tr_b = normalize_address(transliterate_indic(b)).lower()
        fuzzy_score = max(fuzzy_score, _token_sort_ratio(tr_a, tr_b))

    labse_score = _labse_cosine_similarity(norm_a, norm_b)
    if labse_score is not None:
        score = 0.45 * fuzzy_score + 0.15 * phonetic_score + 0.40 * labse_score
    else:
        score = 0.75 * fuzzy_score + 0.25 * phonetic_score

    # Strict PIN code gate: mismatched PIN codes cap maximum achievable score
    if pin_mismatch:
        score = min(score, 0.35)
    elif pin_a and pin_b and pin_a.group(1) == pin_b.group(1):
        score = min(1.0, score + 0.05)

    return round(float(max(0.0, min(1.0, score))), 4)


def compute_exact_match(a: str, b: str) -> float:
    """Exact normalized match for IDs, dates of birth, genders, and PIN codes."""
    if a is None or b is None:
        return 0.0

    sa = str(a).strip()
    sb = str(b).strip()
    if not sa or not sb:
        return 0.0

    # Try ISO date normalization first if both parse as dates
    da = normalize_date(sa)
    db = normalize_date(sb)
    if da and db:
        return 1.0 if da == db else 0.0

    clean_a = re.sub(r"[\s\-_./]+", "", sa).upper()
    clean_b = re.sub(r"[\s\-_./]+", "", sb).upper()
    return 1.0 if clean_a == clean_b else 0.0


def compute_numeric_match(a: Any, b: Any, tolerance: float = 0.0) -> float:
    """Compare numeric fields (marks, percentages, income) allowing optional tolerance."""
    if a is None or b is None:
        return 0.0

    def _to_float(val: Any) -> float | None:
        if isinstance(val, (int, float)):
            return float(val)
        s = str(val).strip()
        try:
            return float(s.replace(",", ""))
        except ValueError:
            amt = normalize_amount(s)
            return float(amt) if amt is not None else None

    num_a = _to_float(a)
    num_b = _to_float(b)
    if num_a is None or num_b is None:
        return 0.0

    diff = abs(num_a - num_b)
    if diff <= tolerance:
        return 1.0

    denom = max(abs(num_a), abs(num_b), 1.0)
    excess = max(0.0, diff - tolerance)
    score = max(0.0, 1.0 - (excess / denom))
    return round(float(score), 4)

"""Field normalization utilities for Indian names, dates, currency, addresses, and Indic scripts."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

_INITIAL_TOKEN_RE = re.compile(r"^(?:[A-Za-z]\.){1,3}[A-Za-z]?$")

_DATE_FORMATS = (
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
)

_ABBREVIATION_MAP: dict[str, str] = {
    "s/o": "Son of",
    "d/o": "Daughter of",
    "w/o": "Wife of",
    "c/o": "Care of",
    "rd": "Road",
    "st": "Street",
    "ave": "Avenue",
    "apt": "Apartment",
    "bldg": "Building",
    "flr": "Floor",
    "opp": "Opposite",
    "nr": "Near",
    "bh": "Behind",
    "dist": "District",
    "dt": "District",
    "po": "Post Office",
    "ps": "Police Station",
    "tk": "Taluk",
    "tq": "Taluk",
    "sec": "Sector",
    "ngr": "Nagar",
    "clny": "Colony",
    "extn": "Extension",
    "tn": "Tamil Nadu",
    "mh": "Maharashtra",
    "ka": "Karnataka",
    "ap": "Andhra Pradesh",
    "ts": "Telangana",
    "kl": "Kerala",
    "dl": "Delhi",
    "up": "Uttar Pradesh",
    "wb": "West Bengal",
    "gj": "Gujarat",
    "rj": "Rajasthan",
    "pin": "PIN",
}

# Lightweight Unicode transliteration maps for offline fallback (Tamil & Devanagari)
_TAMIL_FALLBACK = {
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo",
    "எ": "e", "ஏ": "ae", "ஐ": "ai", "ஒ": "o", "ஓ": "oo", "ஔ": "au",
    "க": "ka", "ங": "nga", "ச": "cha", "ஞ": "nja", "ட": "ta", "ண": "na",
    "த": "tha", "ந": "na", "ப": "pa", "ம": "ma", "ய": "ya", "ர": "ra",
    "ல": "la", "வ": "va", "ழ": "zha", "ள": "la", "ற": "ra", "ன": "na",
    "ஜ": "ja", "ஷ": "sha", "ஸ": "sa", "ஹ": "ha",
    "ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo",
    "ெ": "e", "ே": "ae", "ை": "ai", "ொ": "o", "ோ": "oo", "ௌ": "au", "்": "",
}

_DEVANAGARI_FALLBACK = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऋ": "ri",
    "क": "ka", "ख": "kha", "ग": "ga", "घ": "gha", "च": "cha", "छ": "chha",
    "ज": "ja", "झ": "jha", "ट": "ta", "ठ": "tha", "ड": "da", "ढ": "dha",
    "ण": "na", "त": "ta", "थ": "tha", "द": "da", "ध": "dha", "न": "na",
    "प": "pa", "फ": "pha", "ब": "ba", "भ": "bha", "म": "ma",
    "य": "ya", "र": "ra", "ल": "la", "व": "va", "श": "sha", "ष": "sha",
    "स": "sa", "ह": "ha", "ा": "aa", "ि": "i", "ी": "ee", "ु": "u",
    "ू": "oo", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "्": "", "ं": "n", "ः": "h",
}


def normalize_name(text: str) -> str:
    """Normalize personal/entity names: collapse whitespace, title-case, format initials."""
    if not text:
        return ""
    cleaned = re.sub(r"[^\w\s.]", " ", text.strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""

    parts: list[str] = []
    for token in cleaned.split(" "):
        stripped = token.strip(".")
        if not stripped:
            continue
        if len(stripped) == 1 and stripped.isalpha():
            parts.append(stripped.upper() + ".")
        elif _INITIAL_TOKEN_RE.match(token) and "." in token:
            for ch in stripped:
                if ch.isalpha():
                    parts.append(ch.upper() + ".")
        else:
            parts.append(stripped.capitalize())
    return " ".join(parts)


def normalize_date(text: str) -> str | None:
    """Parse common Indian date formats and return ISO 8601 (YYYY-MM-DD), or None."""
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text.strip())
    cleaned = re.sub(r"(?i)^(?:dob|date of birth|yob|valid(?:ity)?|issued?)[:\s-]*", "", cleaned).strip()
    # Handle ordinal suffixes like 15th Aug 2002
    cleaned = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", cleaned, flags=re.IGNORECASE)

    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # Search embedded date substring
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b", cleaned)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if year < 100:
            year += 1900 if year > 30 else 2000
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return None

    return None


def normalize_amount(text: Any) -> int | None:
    """Parse Indian currency/numeric strings (e.g. 'Rs. 1,25,000/-', '2.5 Lakh') into int."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(round(text))

    raw = str(text).strip()
    if not raw:
        return None

    lower = raw.lower()
    multiplier = 1
    if "crore" in lower or "cr" in lower:
        multiplier = 10_000_000
    elif "lakh" in lower or "lac" in lower:
        multiplier = 100_000
    elif "thousand" in lower:
        multiplier = 1_000

    cleaned = re.sub(r"(?i)(?:rs\.?|inr|₹|/-|only)", "", raw)
    cleaned = cleaned.replace(",", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if not m:
        return None
    try:
        return int(round(float(m.group(0)) * multiplier))
    except ValueError:
        return None


def normalize_address(text: str) -> str:
    """Expand common Indian postal abbreviations and normalize spacing/casing."""
    if not text:
        return ""
    cleaned = re.sub(r"[\r\n]+", ", ", text.strip())
    cleaned = re.sub(r"\s+", " ", cleaned)

    tokens = cleaned.split(" ")
    expanded: list[str] = []
    for tok in tokens:
        trailing = ""
        core = tok
        while core and core[-1] in ",.;:":
            trailing = core[-1] + trailing
            core = core[:-1]

        key = core.lower().rstrip(".")
        if key in _ABBREVIATION_MAP:
            clean_trailing = trailing.lstrip(".")
            expanded.append(_ABBREVIATION_MAP[key] + clean_trailing)
        else:
            expanded.append(tok)

    result = " ".join(expanded)
    return re.sub(r"\s*,\s*", ", ", result).strip(" ,")


def _detect_indic_script(text: str) -> str:
    for ch in text:
        code = ord(ch)
        if 0x0B80 <= code <= 0x0BFF:
            return "tamil"
        if 0x0900 <= code <= 0x097F:
            return "hindi"
    return "latin"


_TAMIL_VOWEL_SIGNS = {"ா", "ி", "ீ", "ு", "ூ", "ெ", "ே", "ை", "ொ", "ோ", "ௌ", "்"}
_DEVANAGARI_VOWEL_SIGNS = {"ा", "ि", "ी", "ु", "ू", "े", "ै", "ो", "ौ", "्"}


def _fallback_abugida_transliterate(
    text: str, mapping: dict[str, str], vowel_signs: set[str]
) -> str:
    out: list[str] = []
    for ch in text:
        if ch in vowel_signs and out and out[-1].endswith("a"):
            out[-1] = out[-1][:-1]
        out.append(mapping.get(ch, ch))
    return "".join(out)


def transliterate_indic(text: str, source_lang: str = "auto") -> str:
    """Transliterate Tamil or Hindi (Devanagari) text to Latin script."""
    if not text:
        return ""

    lang = _detect_indic_script(text) if source_lang == "auto" else source_lang.lower()
    if lang == "latin":
        return text

    try:
        from indic_transliteration import sanscript
        from indic_transliteration.sanscript import transliterate

        scheme = sanscript.TAMIL if lang in ("ta", "tamil") else sanscript.DEVANAGARI
        return transliterate(text, scheme, sanscript.ITRANS)
    except Exception:
        if lang in ("ta", "tamil"):
            return _fallback_abugida_transliterate(text, _TAMIL_FALLBACK, _TAMIL_VOWEL_SIGNS)
        return _fallback_abugida_transliterate(text, _DEVANAGARI_FALLBACK, _DEVANAGARI_VOWEL_SIGNS)

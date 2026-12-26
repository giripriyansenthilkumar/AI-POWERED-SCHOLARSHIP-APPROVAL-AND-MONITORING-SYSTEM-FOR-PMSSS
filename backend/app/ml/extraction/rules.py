"""Rule-based and spatial regex field extractors for Indian KYC/academic/income documents."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.ml.ocr.engine import OCRLine, OCRResult

logger = logging.getLogger(__name__)

# Verhoeff tables shared with rule validation
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verify_aadhaar_verhoeff(number: str) -> bool:
    """Validate a 12-digit Aadhaar number via Verhoeff checksum."""
    digits = re.sub(r"\D", "", number or "")
    if len(digits) != 12 or digits[0] in ("0", "1"):
        return False
    checksum = 0
    for idx, ch in enumerate(reversed(digits)):
        checksum = _VERHOEFF_D[checksum][_VERHOEFF_P[idx % 8][int(ch)]]
    return checksum == 0


def _coerce_ocr_result(ocr_results: OCRResult | dict[str, Any]) -> OCRResult:
    if isinstance(ocr_results, OCRResult):
        return ocr_results
    return OCRResult.from_dict(ocr_results)


def _find_line_match(lines: list[OCRLine], pattern: re.Pattern[str]) -> tuple[re.Match[str], OCRLine] | None:
    for line in lines:
        m = pattern.search(line.text)
        if m:
            return m, line
    return None


class AadhaarExtractor:
    """Rule-based and spatial extractor for Aadhaar front/back cards and QR payloads."""

    AADHAAR_RE = re.compile(r"\b([2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4})\b")
    DOB_RE = re.compile(r"(?:DOB|D\.O\.B|Year of Birth|YOB)\s*[:/\-]?\s*(\d{2}[/-]\d{2}[/-]\d{4}|\d{4})", re.IGNORECASE)
    GENDER_RE = re.compile(r"\b(MALE|FEMALE|TRANSGENDER|पुरुष|महिला|ஆண்|பெண்)\b", re.IGNORECASE)
    PIN_RE = re.compile(r"\b([1-9]\d{5})\b")
    RELATION_RE = re.compile(r"\b(?:S/O|D/O|W/O|C/O)\s*[:\-]?\s*([A-Za-z.\s]+)", re.IGNORECASE)
    HEADER_NOISE = ("government of india", "unique identification", "aadhaar", "uidai", "enrolment", "download")

    @staticmethod
    def _decode_qr(image: Any) -> dict[str, str]:
        """Decode Aadhaar QR code using pyzbar or OpenCV QRCodeDetector."""
        if image is None:
            return {}
        payloads: list[str] = []
        try:
            from pyzbar.pyzbar import decode as zbar_decode

            for obj in zbar_decode(image):
                payloads.append(obj.data.decode("utf-8", errors="ignore"))
        except Exception:
            pass

        if not payloads:
            try:
                import cv2

                detector = cv2.QRCodeDetector()
                data, _, _ = detector.detectAndDecode(image)
                if data:
                    payloads.append(data)
            except Exception:
                pass

        for raw in payloads:
            if "<PrintLetterBarcodeData" in raw:
                import xml.etree.ElementTree as ET

                try:
                    elem = ET.fromstring(raw)
                    attrs = elem.attrib
                    return {
                        k: v
                        for k, v in {
                            "aadhaar_number": attrs.get("uid", ""),
                            "name": attrs.get("name", ""),
                            "gender": attrs.get("gender", ""),
                            "dob": attrs.get("dob", "") or attrs.get("yob", ""),
                            "pin_code": attrs.get("pc", ""),
                            "address": ", ".join(
                                part
                                for part in (
                                    attrs.get("house", ""),
                                    attrs.get("street", ""),
                                    attrs.get("loc", ""),
                                    attrs.get("vtc", ""),
                                    attrs.get("dist", ""),
                                    attrs.get("state", ""),
                                    attrs.get("pc", ""),
                                )
                                if part
                            ),
                        }.items()
                        if v
                    }
                except ET.ParseError:
                    pass
        return {}

    def extract(
        self,
        ocr_results: OCRResult | dict[str, Any],
        document_type: str = "aadhaar_front",
        image: Any = None,
    ) -> dict[str, tuple[Any, float, list[int] | None]]:
        ocr = _coerce_ocr_result(ocr_results)
        extracted: dict[str, tuple[Any, float, list[int] | None]] = {}

        # 1. QR payload takes high precedence when readable
        for key, val in self._decode_qr(image).items():
            extracted[key] = (val, 0.98, None)

        # 2. Aadhaar 12-digit number (Verhoeff verified boosts confidence)
        for line in ocr.lines:
            for m in self.AADHAAR_RE.finditer(line.text):
                digits = re.sub(r"\D", "", m.group(1))
                conf = min(0.99, line.confidence) if verify_aadhaar_verhoeff(digits) else min(0.60, line.confidence)
                extracted["aadhaar_number"] = (digits, round(conf, 4), line.bbox)
                break
            if "aadhaar_number" in extracted:
                break

        # 3. DOB / YOB and spatially adjacent Name above DOB
        dob_idx: int | None = None
        for idx, line in enumerate(ocr.lines):
            m = self.DOB_RE.search(line.text)
            if m:
                dob_idx = idx
                extracted.setdefault("dob", (m.group(1), round(line.confidence, 4), line.bbox))
                break

        if "name" not in extracted:
            candidate_lines = ocr.lines[:dob_idx] if dob_idx and dob_idx > 0 else ocr.lines[:5]
            for line in reversed(candidate_lines):
                low = line.text.lower().strip()
                if len(low) < 3 or any(noise in low for noise in self.HEADER_NOISE):
                    continue
                if re.search(r"\d{4}", low):
                    continue
                if re.match(r"^[A-Za-z.\s]{3,}$", line.text.strip()):
                    extracted["name"] = (line.text.strip(), round(line.confidence * 0.9, 4), line.bbox)
                    break

        # 4. Gender
        g_match = _find_line_match(ocr.lines, self.GENDER_RE)
        if g_match:
            m, line = g_match
            raw_g = m.group(1).upper()
            gender_norm = {"पुरुष": "MALE", "ஆண்": "MALE", "महिला": "FEMALE", "பெண்": "FEMALE"}.get(
                m.group(1), raw_g
            )
            extracted.setdefault("gender", (gender_norm, round(line.confidence, 4), line.bbox))

        # 5. Care-of / Father name & Address + PIN
        rel_match = _find_line_match(ocr.lines, self.RELATION_RE)
        if rel_match:
            m, line = rel_match
            extracted.setdefault("father_name", (m.group(1).strip(), round(line.confidence * 0.85, 4), line.bbox))

        pin_match = _find_line_match(ocr.lines, self.PIN_RE)
        if pin_match:
            m, line = pin_match
            extracted.setdefault("pin_code", (m.group(1), round(line.confidence, 4), line.bbox))

        if document_type == "aadhaar_back" or "address" in ocr.full_text.lower():
            addr_lines: list[OCRLine] = []
            capturing = False
            for line in ocr.lines:
                if re.search(r"\b(?:address|s/o|d/o|w/o|c/o)\b", line.text, re.IGNORECASE):
                    capturing = True
                if capturing:
                    cleaned_line = re.sub(r"(?i)^address\s*[:\-]?\s*", "", line.text).strip()
                    if cleaned_line:
                        addr_lines.append(line)
                    if self.PIN_RE.search(line.text):
                        break
            if addr_lines:
                addr_text = ", ".join(
                    re.sub(r"(?i)^address\s*[:\-]?\s*", "", ln.text).strip() for ln in addr_lines
                )
                union_box = [
                    min(ln.bbox[0] for ln in addr_lines),
                    min(ln.bbox[1] for ln in addr_lines),
                    max(ln.bbox[2] for ln in addr_lines),
                    max(ln.bbox[3] for ln in addr_lines),
                ]
                mean_c = sum(ln.confidence for ln in addr_lines) / len(addr_lines)
                extracted.setdefault("address", (addr_text, round(mean_c, 4), union_box))

        return extracted


class MarksheetExtractor:
    """Rule-based and table-row extractor for Indian academic marksheets."""

    BOARD_RE = re.compile(
        r"\b(CBSE|CENTRAL BOARD OF SECONDARY EDUCATION|ICSE|ISC|NIOS|STATE BOARD|"
        r"TAMIL\s*NADU|MAHARASHTRA|KARNATAKA|KERALA|UTTAR PRADESH|GUJARAT|WEST BENGAL)\b",
        re.IGNORECASE,
    )
    YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
    ROLL_RE = re.compile(r"(?:Roll\s*(?:No|Number)|Reg(?:istration)?\s*No)[.:#\s]*([A-Z0-9/-]{4,})", re.IGNORECASE)
    NAME_RE = re.compile(r"(?:Candidate(?:'s)?\s*Name|Student\s*Name|Name)\s*[:\-]?\s*([A-Za-z.\s]{3,})", re.IGNORECASE)
    TOTAL_RE = re.compile(r"(?:Grand\s*Total|Total\s*Marks(?:\s*Obtained)?|Aggregate)\s*[:\-]?\s*(\d{2,4})(?:\s*/\s*(\d{2,4}))?", re.IGNORECASE)
    PCT_RE = re.compile(r"(?:Percentage|%\s*of\s*Marks)\s*[:\-]?\s*(\d{1,3}(?:\.\d{1,2})?)\s*%?", re.IGNORECASE)
    SUBJECT_ROW_RE = re.compile(r"^([A-Za-z][A-Za-z\s&/.-]{2,35}?)\s+(\d{2,3})(?:\s+(\d{2,3}))?(?:\s+[A-F][12+]?)?$")

    def extract(
        self,
        ocr_results: OCRResult | dict[str, Any],
        document_type: str = "marksheet",
        image: Any = None,
    ) -> dict[str, tuple[Any, float, list[int] | None]]:
        ocr = _coerce_ocr_result(ocr_results)
        extracted: dict[str, tuple[Any, float, list[int] | None]] = {}

        if m := _find_line_match(ocr.lines, self.BOARD_RE):
            extracted["board"] = (m[0].group(1).upper(), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.YEAR_RE):
            extracted["year"] = (m[0].group(1), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.ROLL_RE):
            extracted["roll_number"] = (m[0].group(1).strip(), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.NAME_RE):
            extracted["student_name"] = (m[0].group(1).strip(), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.TOTAL_RE):
            extracted["total_marks"] = (int(m[0].group(1)), round(m[1].confidence, 4), m[1].bbox)
            if m[0].group(2):
                extracted["max_marks"] = (int(m[0].group(2)), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.PCT_RE):
            extracted["percentage"] = (float(m[0].group(1)), round(m[1].confidence, 4), m[1].bbox)

        # Group words into horizontal rows by Y-midpoint to reconstruct subject table
        candidate_lines = list(ocr.lines)
        if ocr.words:
            sorted_words = sorted(ocr.words, key=lambda w: ((w.bbox[1] + w.bbox[3]) / 2.0, w.bbox[0]))
            word_rows: list[list[Any]] = []
            for word in sorted_words:
                ymid = (word.bbox[1] + word.bbox[3]) / 2.0
                word_h = max(8, word.bbox[3] - word.bbox[1])
                if word_rows:
                    prev_ymid = sum((pw.bbox[1] + pw.bbox[3]) / 2.0 for pw in word_rows[-1]) / len(word_rows[-1])
                    if abs(ymid - prev_ymid) <= max(10.0, word_h * 0.6):
                        word_rows[-1].append(word)
                        continue
                word_rows.append([word])

            for wrow in word_rows:
                wrow.sort(key=lambda w: w.bbox[0])
                row_text = " ".join(w.text for w in wrow)
                row_conf = sum(w.confidence for w in wrow) / len(wrow)
                row_box = [
                    min(w.bbox[0] for w in wrow),
                    min(w.bbox[1] for w in wrow),
                    max(w.bbox[2] for w in wrow),
                    max(w.bbox[3] for w in wrow),
                ]
                candidate_lines.append(OCRLine(text=row_text, confidence=row_conf, bbox=row_box))

        subjects: list[dict[str, Any]] = []
        seen_subjects: set[str] = set()
        subject_confs: list[float] = []
        for line in candidate_lines:
            if any(kw in line.text.lower() for kw in ("total", "roll", "date", "year", "percentage")):
                continue
            rm = self.SUBJECT_ROW_RE.match(line.text.strip())
            if rm:
                subj = rm.group(1).strip()
                marks = int(rm.group(2))
                max_m = int(rm.group(3)) if rm.group(3) else 100
                subj_key = subj.lower()
                if subj_key not in seen_subjects and 0 <= marks <= max_m <= 200:
                    seen_subjects.add(subj_key)
                    subjects.append({"subject": subj, "marks": marks, "max_marks": max_m})
                    subject_confs.append(line.confidence)

        if subjects:
            mean_c = sum(subject_confs) / len(subject_confs)
            extracted["subjects"] = (subjects, round(mean_c, 4), None)
            if "total_marks" not in extracted:
                extracted["total_marks"] = (sum(s["marks"] for s in subjects), round(mean_c * 0.9, 4), None)
            if "max_marks" not in extracted:
                extracted["max_marks"] = (sum(s["max_marks"] for s in subjects), round(mean_c * 0.9, 4), None)

        if "percentage" not in extracted and "total_marks" in extracted and "max_marks" in extracted:
            tot = extracted["total_marks"][0]
            mx = extracted["max_marks"][0]
            if mx > 0:
                extracted["percentage"] = (round((tot / mx) * 100.0, 2), 0.85, None)

        return extracted


class IncomeCertificateExtractor:
    """Rule-based extractor for Indian government income certificates."""

    INCOME_RE = re.compile(
        r"(?:Annual\s*Income|Total\s*Income|Family\s*Income)?\s*(?:of|:)?\s*"
        r"(?:Rs\.?|INR|₹)\s*([0-9,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    CERT_NO_RE = re.compile(
        r"(?:Cert(?:ificate)?\s*(?:No|Number)|Sl\.?\s*No)[.:#\s]*([A-Z0-9/\-]{5,})",
        re.IGNORECASE,
    )
    VALIDITY_RE = re.compile(
        r"(?:Valid\s*(?:upto|till|until)|Validity|Expiry\s*Date)\s*[:\-]?\s*(\d{2}[/-]\d{2}[/-]\d{4})",
        re.IGNORECASE,
    )
    AUTHORITY_RE = re.compile(
        r"\b(Tahsildar|Tehsildar|Revenue\s*Divisional\s*Officer|Sub[\s-]*Divisional\s*Magistrate|"
        r"District\s*Collector|Mamlatdar|Circle\s*Officer|Deputy\s*Tahsildar)\b",
        re.IGNORECASE,
    )
    APPLICANT_RE = re.compile(
        r"(?:certify\s+that\s+(?:Shri|Smt|Kumari|Mr|Ms)?\.?\s*|Applicant\s*Name\s*[:\-]\s*)([A-Za-z.\s]{3,45})",
        re.IGNORECASE,
    )

    def extract(
        self,
        ocr_results: OCRResult | dict[str, Any],
        document_type: str = "income_certificate",
        image: Any = None,
    ) -> dict[str, tuple[Any, float, list[int] | None]]:
        ocr = _coerce_ocr_result(ocr_results)
        extracted: dict[str, tuple[Any, float, list[int] | None]] = {}

        if m := _find_line_match(ocr.lines, self.INCOME_RE):
            extracted["annual_income"] = (m[0].group(1), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.CERT_NO_RE):
            extracted["certificate_number"] = (m[0].group(1).strip(), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.VALIDITY_RE):
            extracted["validity_date"] = (m[0].group(1), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.AUTHORITY_RE):
            extracted["issuing_authority"] = (m[0].group(1).strip(), round(m[1].confidence, 4), m[1].bbox)

        if m := _find_line_match(ocr.lines, self.APPLICANT_RE):
            name_clean = re.split(r"\b(?:S/O|D/O|W/O|residing)\b", m[0].group(1), flags=re.IGNORECASE)[0].strip()
            if name_clean:
                extracted["applicant_name"] = (name_clean, round(m[1].confidence * 0.9, 4), m[1].bbox)

        return extracted


_EXTRACTOR_REGISTRY = {
    "aadhaar_front": AadhaarExtractor,
    "aadhaar_back": AadhaarExtractor,
    "marksheet": MarksheetExtractor,
    "income_certificate": IncomeCertificateExtractor,
}


def extract_by_rules(
    ocr_results: OCRResult | dict[str, Any],
    document_type: str,
    image: Any = None,
) -> dict[str, tuple[Any, float, list[int] | None]]:
    """Dispatch OCR results to the appropriate rule-based document extractor."""
    extractor_cls = _EXTRACTOR_REGISTRY.get(document_type)
    if extractor_cls is None:
        return {}
    return extractor_cls().extract(ocr_results, document_type=document_type, image=image)

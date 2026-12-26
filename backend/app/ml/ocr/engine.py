"""OCR engine abstraction with PaddleOCR primary and EasyOCR fallback."""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class OCRWord:
    """Single recognized OCR word or token span with bounding box."""

    text: str
    confidence: float
    bbox: list[int]  # [x1, y1, x2, y2]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OCRLine:
    """Recognized line of OCR text composed of ordered OCRWord entries."""

    text: str
    confidence: float
    bbox: list[int]
    words: list[OCRWord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "confidence": self.confidence,
            "bbox": self.bbox,
            "words": [w.to_dict() for w in self.words],
        }


@dataclass
class OCRResult:
    """Structured OCR output across words and grouped lines."""

    words: list[OCRWord] = field(default_factory=list)
    lines: list[OCRLine] = field(default_factory=list)
    full_text: str = ""
    mean_confidence: float = 0.0
    engine: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "words": [w.to_dict() for w in self.words],
            "lines": [line.to_dict() for line in self.lines],
            "full_text": self.full_text,
            "mean_confidence": self.mean_confidence,
            "engine": self.engine,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OCRResult:
        words = [
            OCRWord(
                text=str(w["text"]),
                confidence=float(w["confidence"]),
                bbox=[int(v) for v in w["bbox"]],
            )
            for w in data.get("words", [])
        ]
        lines = [
            OCRLine(
                text=str(line["text"]),
                confidence=float(line["confidence"]),
                bbox=[int(v) for v in line["bbox"]],
                words=[
                    OCRWord(
                        text=str(w["text"]),
                        confidence=float(w["confidence"]),
                        bbox=[int(v) for v in w["bbox"]],
                    )
                    for w in line.get("words", [])
                ],
            )
            for line in data.get("lines", [])
        ]
        return cls(
            words=words,
            lines=lines,
            full_text=str(data.get("full_text", "")),
            mean_confidence=float(data.get("mean_confidence", 0.0)),
            engine=str(data.get("engine", "unknown")),
        )


def _poly_to_bbox(poly: Any) -> list[int]:
    """Convert polygon points [[x,y], ...] or flat box into [x1, y1, x2, y2]."""
    import numpy as np

    pts = np.asarray(poly, dtype=np.float32)
    if pts.ndim == 2 and pts.shape[1] >= 2:
        x1, y1 = np.min(pts[:, 0]), np.min(pts[:, 1])
        x2, y2 = np.max(pts[:, 0]), np.max(pts[:, 1])
        return [int(x1), int(y1), int(x2), int(y2)]
    flat = pts.ravel().tolist()
    if len(flat) >= 4:
        return [int(flat[0]), int(flat[1]), int(flat[2]), int(flat[3])]
    return [0, 0, 0, 0]


def _split_line_into_words(text: str, conf: float, bbox: list[int]) -> list[OCRWord]:
    """Approximate per-word bounding boxes proportionally across a recognized text line."""
    tokens = [tok for tok in text.split() if tok]
    if not tokens:
        return []
    if len(tokens) == 1:
        return [OCRWord(text=tokens[0], confidence=conf, bbox=bbox)]

    x1, y1, x2, y2 = bbox
    total_chars = max(1, sum(len(t) for t in tokens))
    width = max(1, x2 - x1)
    cursor = float(x1)
    words: list[OCRWord] = []
    for tok in tokens:
        tok_width = width * (len(tok) / total_chars)
        wx1 = int(round(cursor))
        wx2 = int(round(min(float(x2), cursor + tok_width)))
        words.append(OCRWord(text=tok, confidence=conf, bbox=[wx1, y1, max(wx1 + 1, wx2), y2]))
        cursor += tok_width
    return words


def _build_ocr_result(lines: list[OCRLine], engine_name: str) -> OCRResult:
    """Assemble OCRResult with flattened words, full text, and mean confidence."""
    lines_sorted = sorted(lines, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
    all_words = [w for ln in lines_sorted for w in ln.words]
    full_text = "\n".join(ln.text for ln in lines_sorted if ln.text.strip())
    mean_conf = (
        float(sum(w.confidence for w in all_words) / len(all_words)) if all_words else 0.0
    )
    return OCRResult(
        words=all_words,
        lines=lines_sorted,
        full_text=full_text,
        mean_confidence=round(mean_conf, 4),
        engine=engine_name,
    )


def _normalize_image_input(image: Any) -> "np.ndarray":
    """Accept ndarray, PIL Image, or file path and return a BGR/RGB numpy array."""
    import cv2
    import numpy as np

    if isinstance(image, np.ndarray):
        return image
    if isinstance(image, str):
        loaded = cv2.imread(image)
        if loaded is None:
            raise ValueError(f"Unable to read image at {image}")
        return loaded
    return np.asarray(image)


class OCREngine(ABC):
    """Abstract base class for OCR engines."""

    @abstractmethod
    def run(self, image: Any) -> OCRResult:
        """Run OCR on an image and return structured OCRResult."""


class PaddleOCREngine(OCREngine):
    """Primary OCR engine backed by PaddleOCR."""

    _instance: PaddleOCREngine | None = None

    def __init__(self, lang: str = "en", use_angle_cls: bool = True, use_gpu: bool | None = None):
        self.lang = lang
        self.use_angle_cls = use_angle_cls
        if use_gpu is None:
            use_gpu = os.getenv("CUDA_VISIBLE_DEVICES", "") not in ("", "-1")
        self.use_gpu = use_gpu
        self._ocr: Any = None
        self._init_attempted = False

    @classmethod
    def get_instance(cls) -> PaddleOCREngine:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _ensure_loaded(self) -> Any:
        if self._init_attempted:
            return self._ocr
        self._init_attempted = True
        try:
            from paddleocr import PaddleOCR

            self._ocr = PaddleOCR(
                use_angle_cls=self.use_angle_cls,
                lang=self.lang,
                use_gpu=self.use_gpu,
                show_log=False,
            )
        except Exception as exc:
            logger.warning("PaddleOCR initialization unavailable, using empty stub fallback: %s", exc)
            self._ocr = None
        return self._ocr

    def run(self, image: Any) -> OCRResult:
        img = _normalize_image_input(image)
        ocr = self._ensure_loaded()
        if ocr is None:
            return OCRResult(engine="paddleocr_unavailable")

        raw = ocr.ocr(img, cls=self.use_angle_cls)
        lines: list[OCRLine] = []
        blocks = raw[0] if raw and isinstance(raw[0], list) else (raw or [])
        for entry in blocks:
            if not entry or len(entry) < 2:
                continue
            poly, text_conf = entry[0], entry[1]
            text = str(text_conf[0]).strip()
            conf = float(text_conf[1])
            if not text:
                continue
            bbox = _poly_to_bbox(poly)
            words = _split_line_into_words(text, conf, bbox)
            lines.append(OCRLine(text=text, confidence=conf, bbox=bbox, words=words))

        return _build_ocr_result(lines, "paddleocr")


class EasyOCREngine(OCREngine):
    """Fallback multilingual OCR engine backed by EasyOCR."""

    _instance: EasyOCREngine | None = None

    def __init__(self, languages: list[str] | None = None, gpu: bool | None = None):
        self.languages = languages or ["en", "ta", "hi"]
        if gpu is None:
            gpu = os.getenv("CUDA_VISIBLE_DEVICES", "") not in ("", "-1")
        self.gpu = gpu
        self._reader: Any = None
        self._init_attempted = False

    @classmethod
    def get_instance(cls) -> EasyOCREngine:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _ensure_loaded(self) -> Any:
        if self._init_attempted:
            return self._reader
        self._init_attempted = True
        try:
            import easyocr

            self._reader = easyocr.Reader(self.languages, gpu=self.gpu, verbose=False)
        except Exception as exc:
            logger.warning("EasyOCR initialization unavailable: %s", exc)
            self._reader = None
        return self._reader

    def run(self, image: Any) -> OCRResult:
        img = _normalize_image_input(image)
        reader = self._ensure_loaded()
        if reader is None:
            return OCRResult(engine="easyocr_unavailable")

        results = reader.readtext(img)
        lines: list[OCRLine] = []
        for poly, text, conf in results:
            cleaned = str(text).strip()
            if not cleaned:
                continue
            bbox = _poly_to_bbox(poly)
            conf_f = float(conf)
            words = _split_line_into_words(cleaned, conf_f, bbox)
            lines.append(OCRLine(text=cleaned, confidence=conf_f, bbox=bbox, words=words))

        return _build_ocr_result(lines, "easyocr")


def run_ocr_with_fallback(
    image: Any,
    primary_engine: OCREngine | None = None,
    fallback_engine: OCREngine | None = None,
    confidence_threshold: float = 0.65,
) -> OCRResult:
    """Run primary OCR and re-OCR low-confidence regions with the fallback engine."""
    img = _normalize_image_input(image)
    primary = primary_engine or PaddleOCREngine.get_instance()
    fallback = fallback_engine or EasyOCREngine.get_instance()

    primary_result = primary.run(img)
    if not primary_result.lines:
        fb_full = fallback.run(img)
        return fb_full if fb_full.lines else primary_result

    h, w = img.shape[:2]
    updated_lines: list[OCRLine] = []
    used_fallback = False

    for line in primary_result.lines:
        if line.confidence >= confidence_threshold:
            updated_lines.append(line)
            continue

        x1, y1, x2, y2 = line.bbox
        pad = 10
        cx1, cy1 = max(0, x1 - pad), max(0, y1 - pad)
        cx2, cy2 = min(w, x2 + pad), min(h, y2 + pad)
        if cx2 <= cx1 or cy2 <= cy1:
            updated_lines.append(line)
            continue

        crop = img[cy1:cy2, cx1:cx2]
        fb_crop = fallback.run(crop)
        if fb_crop.lines and fb_crop.mean_confidence > line.confidence:
            used_fallback = True
            for fb_line in fb_crop.lines:
                shifted_bbox = [
                    fb_line.bbox[0] + cx1,
                    fb_line.bbox[1] + cy1,
                    fb_line.bbox[2] + cx1,
                    fb_line.bbox[3] + cy1,
                ]
                shifted_words = [
                    OCRWord(
                        text=wd.text,
                        confidence=wd.confidence,
                        bbox=[
                            wd.bbox[0] + cx1,
                            wd.bbox[1] + cy1,
                            wd.bbox[2] + cx1,
                            wd.bbox[3] + cy1,
                        ],
                    )
                    for wd in fb_line.words
                ]
                updated_lines.append(
                    OCRLine(
                        text=fb_line.text,
                        confidence=fb_line.confidence,
                        bbox=shifted_bbox,
                        words=shifted_words,
                    )
                )
        else:
            updated_lines.append(line)

    engine_tag = "paddleocr+easyocr" if used_fallback else primary_result.engine
    return _build_ocr_result(updated_lines, engine_tag)

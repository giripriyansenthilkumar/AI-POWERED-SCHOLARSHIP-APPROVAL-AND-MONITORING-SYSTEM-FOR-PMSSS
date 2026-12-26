"""LayoutLMv3-based document token classification and BIO field extraction."""

from __future__ import annotations

import logging
import os
from typing import Any

from app.ml.ocr.engine import OCRResult

logger = logging.getLogger(__name__)


def _coerce_ocr_result(ocr_results: OCRResult | dict[str, Any]) -> OCRResult:
    if isinstance(ocr_results, OCRResult):
        return ocr_results
    return OCRResult.from_dict(ocr_results)


def _normalize_box_to_1000(bbox: list[int], width: int, height: int) -> list[int]:
    """Scale pixel [x1, y1, x2, y2] coordinates to LayoutLMv3's [0, 1000] grid."""
    w = max(1, width)
    h = max(1, height)
    return [
        int(max(0, min(1000, round(1000 * bbox[0] / w)))),
        int(max(0, min(1000, round(1000 * bbox[1] / h)))),
        int(max(0, min(1000, round(1000 * bbox[2] / w)))),
        int(max(0, min(1000, round(1000 * bbox[3] / h)))),
    ]


def decode_bio_tags(
    words: list[str],
    boxes: list[list[int]],
    labels: list[str],
    confidences: list[float],
) -> dict[str, tuple[str, float, list[int] | None]]:
    """Aggregate BIO-tagged word predictions into consolidated entity fields."""
    entities: dict[str, list[tuple[str, float, list[int]]]] = {}
    current_label: str | None = None
    current_tokens: list[tuple[str, float, list[int]]] = []

    def _flush() -> None:
        nonlocal current_label, current_tokens
        if current_label and current_tokens:
            entities.setdefault(current_label, []).extend(current_tokens)
        current_label = None
        current_tokens = []

    for word, box, tag, conf in zip(words, boxes, labels, confidences):
        if tag == "O" or not tag:
            _flush()
            continue

        if "-" in tag:
            prefix, ent_type = tag.split("-", 1)
        else:
            prefix, ent_type = "B", tag
        ent_key = ent_type.lower()

        if prefix == "B" or (current_label is not None and current_label != ent_key):
            _flush()
            current_label = ent_key
            current_tokens = [(word, conf, box)]
        elif prefix == "I" and current_label == ent_key:
            current_tokens.append((word, conf, box))
        else:
            _flush()
            current_label = ent_key
            current_tokens = [(word, conf, box)]

    _flush()

    results: dict[str, tuple[str, float, list[int] | None]] = {}
    for field_name, spans in entities.items():
        text = " ".join(tok for tok, _, _ in spans).strip()
        mean_conf = sum(c for _, c, _ in spans) / len(spans)
        union_box = [
            min(b[0] for _, _, b in spans),
            min(b[1] for _, _, b in spans),
            max(b[2] for _, _, b in spans),
            max(b[3] for _, _, b in spans),
        ]
        results[field_name] = (text, round(float(mean_conf), 4), union_box)
    return results


class LayoutExtractor:
    """LayoutLMv3 token-classification field extractor with BIO post-processing."""

    _instance: LayoutExtractor | None = None

    def __init__(self, model_name_or_path: str | None = None, device: str | None = None):
        self.model_name_or_path = model_name_or_path or os.getenv(
            "LAYOUTLMV3_MODEL_PATH", "microsoft/layoutlmv3-base"
        )
        self.device = device
        self._processor: Any = None
        self._model: Any = None
        self._torch: Any = None
        self._load_attempted = False

    @classmethod
    def get_instance(cls) -> LayoutExtractor:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _ensure_loaded(self) -> None:
        if self._load_attempted:
            return
        self._load_attempted = True
        try:
            import torch
            from transformers import AutoModelForTokenClassification, AutoProcessor

            self._torch = torch
            if self.device is None:
                self.device = "cuda" if torch.cuda.is_available() else "cpu"

            self._processor = AutoProcessor.from_pretrained(
                self.model_name_or_path, apply_ocr=False
            )
            self._model = AutoModelForTokenClassification.from_pretrained(self.model_name_or_path)
            self._model.to(self.device)
            self._model.eval()
        except Exception as exc:
            logger.warning("LayoutLMv3 model unavailable (%s): %s", self.model_name_or_path, exc)
            self._processor = None
            self._model = None

    def extract(
        self,
        image: Any,
        ocr_results: OCRResult | dict[str, Any],
    ) -> dict[str, tuple[str, float, list[int] | None]]:
        """Run LayoutLMv3 over image + OCR words and decode BIO entity tags."""
        ocr = _coerce_ocr_result(ocr_results)
        if not ocr.words:
            return {}

        self._ensure_loaded()
        if self._model is None or self._processor is None or self._torch is None:
            return {}

        import cv2
        import numpy as np
        from PIL import Image

        arr = np.asarray(image)
        if arr.ndim == 2:
            rgb = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)
        h, w = arr.shape[:2]

        words = [wd.text for wd in ocr.words]
        pixel_boxes = [wd.bbox for wd in ocr.words]
        norm_boxes = [_normalize_box_to_1000(b, w, h) for b in pixel_boxes]

        encoding = self._processor(
            pil_img,
            words,
            boxes=norm_boxes,
            return_tensors="pt",
            truncation=True,
            max_length=512,
        )
        word_ids = encoding.word_ids(batch_index=0)
        encoding = {k: v.to(self.device) for k, v in encoding.items()}

        torch = self._torch
        with torch.no_grad():
            outputs = self._model(**encoding)
            probs = torch.softmax(outputs.logits, dim=-1).squeeze(0).cpu().numpy()
            pred_ids = np.argmax(probs, axis=-1)

        id2label = getattr(self._model.config, "id2label", {}) or {}
        word_labels: dict[int, tuple[str, float]] = {}
        for tok_idx, word_idx in enumerate(word_ids):
            if word_idx is None or word_idx in word_labels:
                continue
            label_id = int(pred_ids[tok_idx])
            label = str(id2label.get(label_id, "O"))
            conf = float(probs[tok_idx, label_id])
            word_labels[word_idx] = (label, conf)

        aligned_labels = [word_labels.get(i, ("O", 0.0))[0] for i in range(len(words))]
        aligned_confs = [word_labels.get(i, ("O", 0.0))[1] for i in range(len(words))]
        return decode_bio_tags(words, pixel_boxes, aligned_labels, aligned_confs)

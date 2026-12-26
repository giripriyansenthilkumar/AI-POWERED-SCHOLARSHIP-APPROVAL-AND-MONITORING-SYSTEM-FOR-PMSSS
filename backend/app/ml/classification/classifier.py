"""EfficientNet-B0 document type classifier."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

DOCUMENT_TYPES: list[str] = [
    "aadhaar_front",
    "aadhaar_back",
    "marksheet",
    "income_certificate",
    "other",
]

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class DocumentClassifier:
    """Document image classifier backed by EfficientNet-B0."""

    _instance: DocumentClassifier | None = None

    def __init__(
        self,
        model_path: str | None = None,
        mlflow_model_uri: str | None = None,
        device: str | None = None,
    ):
        self.model_path = model_path or os.getenv(
            "CLASSIFIER_MODEL_PATH", "/app/ml/models/document_classifier_efficientnet_b0.pt"
        )
        self.mlflow_model_uri = mlflow_model_uri or os.getenv("CLASSIFIER_MLFLOW_URI", "")
        self.device = device
        self._model: Any = None
        self._torch: Any = None
        self._loaded = False

    @classmethod
    def get_instance(cls) -> DocumentClassifier:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _load_model(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            import torch
            import torchvision.models as tv_models

            self._torch = torch
            if self.device is None:
                self.device = "cuda" if torch.cuda.is_available() else "cpu"

            # Attempt MLflow load first when URI is configured
            if self.mlflow_model_uri:
                try:
                    import mlflow.pytorch

                    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
                    model = mlflow.pytorch.load_model(self.mlflow_model_uri, map_location=self.device)
                    model.eval()
                    self._model = model
                    return
                except Exception as exc:
                    logger.warning("MLflow classifier load failed (%s): %s", self.mlflow_model_uri, exc)

            # Build EfficientNet-B0 architecture with 5-class head
            model = tv_models.efficientnet_b0(weights=None)
            in_features = model.classifier[1].in_features
            model.classifier[1] = torch.nn.Linear(in_features, len(DOCUMENT_TYPES))

            if self.model_path and Path(self.model_path).is_file():
                state = torch.load(self.model_path, map_location=self.device)
                if isinstance(state, dict) and "state_dict" in state:
                    state = state["state_dict"]
                model.load_state_dict(state, strict=False)
                logger.info("Loaded DocumentClassifier weights from %s", self.model_path)
            else:
                logger.warning(
                    "Classifier checkpoint not found at %s; running un-finetuned EfficientNet-B0 stub",
                    self.model_path,
                )

            model.to(self.device)
            model.eval()
            self._model = model
        except Exception as exc:
            logger.warning("PyTorch/torchvision unavailable for DocumentClassifier: %s", exc)
            self._model = None

    @staticmethod
    def preprocess(image: Any) -> np.ndarray:
        """Resize to 224x224 RGB and normalize with ImageNet mean/std -> (1, 3, 224, 224)."""
        import cv2

        arr = np.asarray(image)
        if arr.ndim == 2:
            rgb = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
        elif arr.shape[2] == 4:
            rgb = cv2.cvtColor(arr, cv2.COLOR_BGRA2RGB)
        else:
            rgb = cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)

        resized = cv2.resize(rgb, (224, 224), interpolation=cv2.INTER_AREA)
        norm = (resized.astype(np.float32) / 255.0 - IMAGENET_MEAN) / IMAGENET_STD
        chw = np.transpose(norm, (2, 0, 1))
        return np.expand_dims(chw, axis=0).astype(np.float32)

    def predict(self, image: Any) -> tuple[str, float]:
        """Classify a document image and return (document_type, confidence)."""
        self._load_model()
        tensor_np = self.preprocess(image)

        if self._model is None or self._torch is None:
            # Heuristic deterministic fallback when torch is absent
            return "other", 0.50

        torch = self._torch
        with torch.no_grad():
            x = torch.from_numpy(tensor_np).to(self.device)
            logits = self._model(x)
            probs = torch.softmax(logits, dim=-1).squeeze(0).cpu().numpy()

        idx = int(np.argmax(probs))
        return DOCUMENT_TYPES[idx], float(probs[idx])

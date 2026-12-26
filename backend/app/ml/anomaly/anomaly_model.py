"""Autoencoder-based document anomaly detection model."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


def _build_autoencoder(torch_mod: Any) -> Any:
    """Construct a compact convolutional autoencoder operating on 256x256 RGB tensors."""
    nn = torch_mod.nn

    class _ConvAutoencoder(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.encoder = nn.Sequential(
                nn.Conv2d(3, 32, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
                nn.Conv2d(32, 64, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
                nn.Conv2d(64, 128, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
                nn.Conv2d(128, 256, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
            )
            self.decoder = nn.Sequential(
                nn.ConvTranspose2d(256, 128, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
                nn.ConvTranspose2d(128, 64, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
                nn.ConvTranspose2d(64, 32, kernel_size=4, stride=2, padding=1),
                nn.ReLU(inplace=True),
                nn.ConvTranspose2d(32, 3, kernel_size=4, stride=2, padding=1),
                nn.Sigmoid(),
            )

        def forward(self, x: Any) -> Any:
            return self.decoder(self.encoder(x))

    return _ConvAutoencoder()


class DocumentAnomalyDetector:
    """Convolutional autoencoder computing pixel-wise reconstruction anomaly scores."""

    _instance: DocumentAnomalyDetector | None = None

    def __init__(
        self,
        model_path: str | None = None,
        mlflow_model_uri: str | None = None,
        device: str | None = None,
        input_size: int = 256,
    ):
        self.model_path = model_path or os.getenv(
            "ANOMALY_MODEL_PATH", "/app/ml/models/doc_anomaly_autoencoder.pt"
        )
        self.mlflow_model_uri = mlflow_model_uri or os.getenv("ANOMALY_MLFLOW_URI", "")
        self.device = device
        self.input_size = input_size
        self._model: Any = None
        self._torch: Any = None
        self._has_trained_weights = False
        self._load_attempted = False

    @classmethod
    def get_instance(cls) -> DocumentAnomalyDetector:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _load_model(self) -> None:
        if self._load_attempted:
            return
        self._load_attempted = True
        try:
            import torch

            self._torch = torch
            if self.device is None:
                self.device = "cuda" if torch.cuda.is_available() else "cpu"

            if self.mlflow_model_uri:
                try:
                    import mlflow.pytorch

                    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
                    model = mlflow.pytorch.load_model(self.mlflow_model_uri, map_location=self.device)
                    model.eval()
                    self._model = model
                    self._has_trained_weights = True
                    return
                except Exception as exc:
                    logger.warning("MLflow anomaly model load failed: %s", exc)

            if self.model_path and Path(self.model_path).is_file():
                model = _build_autoencoder(torch)
                state = torch.load(self.model_path, map_location=self.device)
                if isinstance(state, dict) and "state_dict" in state:
                    state = state["state_dict"]
                model.load_state_dict(state, strict=False)
                model.to(self.device)
                model.eval()
                self._model = model
                self._has_trained_weights = True
            else:
                logger.warning(
                    "Anomaly autoencoder checkpoint not found at %s; using statistical residual fallback",
                    self.model_path,
                )
        except Exception as exc:
            logger.warning("PyTorch unavailable for DocumentAnomalyDetector: %s", exc)

    def _preprocess(self, image: Any) -> np.ndarray:
        import cv2

        arr = np.asarray(image)
        if arr.ndim == 2:
            rgb = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (self.input_size, self.input_size), interpolation=cv2.INTER_AREA)
        return (resized.astype(np.float32) / 255.0)

    def predict(self, image: Any) -> tuple[float, np.ndarray]:
        """Compute reconstruction error map and normalized anomaly score in [0.0, 1.0]."""
        import cv2

        self._load_model()
        img_norm = self._preprocess(image)

        if self._model is not None and self._torch is not None and self._has_trained_weights:
            torch = self._torch
            chw = np.transpose(img_norm, (2, 0, 1))
            tensor = torch.from_numpy(np.expand_dims(chw, axis=0)).to(self.device)
            with torch.no_grad():
                recon = self._model(tensor).squeeze(0).cpu().numpy()
            recon_hwc = np.transpose(recon, (1, 2, 0))
            err_map = np.mean((img_norm - recon_hwc) ** 2, axis=2)
            # Scale MSE relative to typical clean-document threshold (~0.025)
            anomaly_score = float(min(1.0, np.percentile(err_map, 95) / 0.04))
            norm_map = err_map / max(float(np.max(err_map)), 1e-6)
            return round(anomaly_score, 4), norm_map.astype(np.float32)

        # Fallback residual detector when autoencoder weights have not been trained yet:
        # local median-filtered noise residual highlighting spliced/anomalous patches.
        blurred = cv2.GaussianBlur(img_norm, (9, 9), 0)
        residual_map = np.mean(np.abs(img_norm - blurred), axis=2)
        p99 = float(np.percentile(residual_map, 99))
        baseline = float(np.median(residual_map))
        anomaly_score = float(min(1.0, max(0.0, (p99 - baseline - 0.12) / 0.35)))
        norm_map = residual_map / max(float(np.max(residual_map)), 1e-6)
        return round(anomaly_score, 4), norm_map.astype(np.float32)

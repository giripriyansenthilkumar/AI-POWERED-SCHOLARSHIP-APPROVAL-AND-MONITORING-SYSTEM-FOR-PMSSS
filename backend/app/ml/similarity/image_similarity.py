"""Image similarity utilities: DINOv2 embeddings, perceptual hashing, templates, SSIM."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Mapping, Sequence

import numpy as np

logger = logging.getLogger(__name__)

DINOV2_DIM = 768


@lru_cache(maxsize=2)
def _load_dinov2_backbone(model_name: str = "dinov2") -> tuple[Any, Any, Any, str] | None:
    """Lazily load DINOv2 processor and model from HuggingFace or torch.hub."""
    try:
        import torch
        from transformers import AutoImageProcessor, AutoModel

        hf_id = "facebook/dinov2-base" if model_name == "dinov2" else model_name
        device = "cuda" if torch.cuda.is_available() else "cpu"
        processor = AutoImageProcessor.from_pretrained(hf_id)
        model = AutoModel.from_pretrained(hf_id)
        model.to(device)
        model.eval()
        return processor, model, torch, device
    except Exception as exc:
        logger.warning("DINOv2 weights unavailable (%s); using deterministic CV descriptor fallback: %s", model_name, exc)
        return None


def _fallback_visual_embedding(image: np.ndarray, dim: int = DINOV2_DIM) -> np.ndarray:
    """Deterministic spatial+gradient+color histogram descriptor fallback (L2-normalized)."""
    import cv2

    resized = cv2.resize(image, (128, 128), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY) if resized.ndim == 3 else resized
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)

    # Multi-grid pooled intensity & gradient features padded/projected deterministically to dim
    cell_feats: list[float] = []
    for gy_idx in range(8):
        for gx_idx in range(8):
            y0, y1 = gy_idx * 16, (gy_idx + 1) * 16
            x0, x1 = gx_idx * 16, (gx_idx + 1) * 16
            patch_g = gray[y0:y1, x0:x1]
            patch_dx = np.abs(gx[y0:y1, x0:x1])
            patch_dy = np.abs(gy[y0:y1, x0:x1])
            cell_feats.extend(
                [
                    float(np.mean(patch_g)) / 255.0,
                    float(np.std(patch_g)) / 255.0,
                    float(np.mean(patch_dx)) / 255.0,
                    float(np.mean(patch_dy)) / 255.0,
                ]
            )

    vec = np.zeros(dim, dtype=np.float32)
    n_copy = min(dim, len(cell_feats))
    vec[:n_copy] = np.asarray(cell_feats[:n_copy], dtype=np.float32)
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-8 else vec


def compute_embedding(image: Any, model_name: str = "dinov2") -> np.ndarray:
    """Compute an L2-normalized image embedding vector (768-dim for DINOv2-base)."""
    import cv2
    from PIL import Image

    arr = np.asarray(image)
    if arr.ndim == 2:
        arr_bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    else:
        arr_bgr = arr

    loaded = _load_dinov2_backbone(model_name)
    if loaded is None:
        return _fallback_visual_embedding(arr_bgr, dim=DINOV2_DIM)

    processor, model, torch, device = loaded
    rgb = cv2.cvtColor(arr_bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)
    inputs = processor(images=pil_img, return_tensors="pt")
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        outputs = model(**inputs)
        cls_emb = outputs.last_hidden_state[:, 0, :].squeeze(0).cpu().numpy().astype(np.float32)

    norm = float(np.linalg.norm(cls_emb))
    return cls_emb / norm if norm > 1e-8 else cls_emb


def compute_phash(image: Any, hash_size: int = 8) -> str:
    """Compute a 64-bit perceptual hash hex string via imagehash or DCT fallback."""
    import cv2
    from PIL import Image

    arr = np.asarray(image)
    if arr.ndim == 2:
        rgb = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
    else:
        rgb = cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)

    try:
        import imagehash

        return str(imagehash.phash(Image.fromarray(rgb), hash_size=hash_size))
    except Exception:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        img_size = hash_size * 4
        resized = cv2.resize(gray, (img_size, img_size), interpolation=cv2.INTER_AREA).astype(np.float32)
        dct = cv2.dct(resized)
        low_freq = dct[:hash_size, :hash_size]
        median_val = float(np.median(low_freq.ravel()[1:]))
        bits = (low_freq.ravel() > median_val).astype(np.uint8)
        val = 0
        for bit in bits:
            val = (val << 1) | int(bit)
        hex_len = (hash_size * hash_size) // 4
        return f"{val:0{hex_len}x}"


def phash_hamming_distance(hash_a: str, hash_b: str) -> int:
    """Compute Hamming distance between two hex perceptual hash strings."""
    if not hash_a or not hash_b:
        return 64
    try:
        return bin(int(hash_a, 16) ^ int(hash_b, 16)).count("1")
    except ValueError:
        return 64


def compare_templates(
    embedding: np.ndarray | Sequence[float],
    template_embeddings: Mapping[str, np.ndarray | Sequence[float]] | Sequence[tuple[str, Any]],
) -> list[tuple[str, float]]:
    """Compute cosine similarity of an embedding against template embeddings, sorted descending."""
    if not template_embeddings:
        return []

    query = np.asarray(embedding, dtype=np.float32).ravel()
    q_norm = float(np.linalg.norm(query))
    if q_norm <= 1e-8:
        return []
    query = query / q_norm

    items = (
        template_embeddings.items()
        if isinstance(template_embeddings, Mapping)
        else template_embeddings
    )
    scores: list[tuple[str, float]] = []
    for tpl_id, tpl_vec in items:
        vec = np.asarray(tpl_vec, dtype=np.float32).ravel()
        if vec.shape != query.shape:
            continue
        v_norm = float(np.linalg.norm(vec))
        if v_norm <= 1e-8:
            continue
        cos_sim = float(np.dot(query, vec / v_norm))
        scores.append((str(tpl_id), round(max(-1.0, min(1.0, cos_sim)), 4)))

    scores.sort(key=lambda pair: pair[1], reverse=True)
    return scores


def compute_ssim(img_a: Any, img_b: Any) -> float:
    """Compute Structural Similarity Index (SSIM) between two document images in [-1, 1]."""
    import cv2

    def _to_gray(img: Any) -> np.ndarray:
        arr = np.asarray(img)
        if arr.ndim == 2:
            return arr
        return cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)

    gray_a = _to_gray(img_a)
    gray_b = _to_gray(img_b)
    if gray_b.shape != gray_a.shape:
        gray_b = cv2.resize(gray_b, (gray_a.shape[1], gray_a.shape[0]), interpolation=cv2.INTER_AREA)

    try:
        from skimage.metrics import structural_similarity

        return round(float(structural_similarity(gray_a, gray_b, data_range=255)), 4)
    except Exception:
        a = gray_a.astype(np.float64)
        b = gray_b.astype(np.float64)
        c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
        mu_a = cv2.GaussianBlur(a, (11, 11), 1.5)
        mu_b = cv2.GaussianBlur(b, (11, 11), 1.5)
        sigma_a2 = cv2.GaussianBlur(a * a, (11, 11), 1.5) - mu_a * mu_a
        sigma_b2 = cv2.GaussianBlur(b * b, (11, 11), 1.5) - mu_b * mu_b
        sigma_ab = cv2.GaussianBlur(a * b, (11, 11), 1.5) - mu_a * mu_b
        ssim_map = ((2 * mu_a * mu_b + c1) * (2 * sigma_ab + c2)) / (
            (mu_a * mu_a + mu_b * mu_b + c1) * (sigma_a2 + sigma_b2 + c2)
        )
        return round(float(np.mean(ssim_map)), 4)

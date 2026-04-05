"""
Face restoration via GFPGAN.

Detects faces, restores them with a GAN-based model, and optionally
upscales the background using the existing upscaler pipeline.
"""

from __future__ import annotations

__all__ = [
    "FaceRestoreModel", "FaceRestoreState", "FaceRestoreResult",
    "MODEL_INFO_FACE", "download_face_model", "load_face_restorer",
    "restore_faces", "unload_face_restorer",
]

import gc
import logging
import os
import sys as _sys
import time
from dataclasses import dataclass
from pathlib import Path
from enum import Enum
from typing import Callable

import numpy as np
from PIL import Image

# Monkey-patch: basicsr (via gfpgan) imports torchvision.transforms.functional_tensor
# which was renamed to torchvision.transforms._functional_tensor in torchvision 0.18+.
if "torchvision.transforms.functional_tensor" not in _sys.modules:
    try:
        import torchvision.transforms.functional_tensor  # noqa: F401
    except ModuleNotFoundError:
        import torchvision.transforms._functional_tensor as _ft
        _sys.modules["torchvision.transforms.functional_tensor"] = _ft

# Set MPS fallback BEFORE any torch import (via _get_device or GFPGANer).
# If any GFPGAN/facexlib op isn't implemented on MPS, it silently falls back to CPU.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

logger = logging.getLogger(__name__)

FACE_MODEL_DIR = Path.home() / ".flopsy" / "models" / "face_restore"


class FaceRestoreModel(Enum):
    GFPGAN_V14 = "gfpgan-v1.4"


DETECTION_MODEL_URL = "https://github.com/xinntao/facexlib/releases/download/v0.1.0/detection_Resnet50_Final.pth"
DETECTION_MODEL_FILE = "detection_Resnet50_Final.pth"
DETECTION_MODEL_SIZE_MB = 110

MODEL_INFO_FACE = {
    FaceRestoreModel.GFPGAN_V14: {
        "name": "GFPGAN v1.4",
        "description": "Face restoration using generative facial prior. Best for portraits and character close-ups.",
        "model_url": "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth",
        "file_name": "GFPGANv1.4.pth",
        "size_mb": 349,
        "arch": "clean",
        "channel_multiplier": 2,
        "detection_model_size_mb": DETECTION_MODEL_SIZE_MB,
    },
}


@dataclass
class FaceRestoreState:
    model_key: FaceRestoreModel
    restorer: object  # GFPGANer instance
    device: str


@dataclass
class FaceRestoreResult:
    image: Image.Image
    original_size: tuple[int, int]
    output_size: tuple[int, int]
    num_faces_detected: int
    num_faces_restored: int
    time_seconds: float
    model_name: str


def _get_device() -> str:
    """Detect best available device for face restoration."""
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    elif torch.cuda.is_available():
        return "cuda"
    return "cpu"


def _download_file(
    url: str, dest: Path, label: str, size_mb: int,
    progress_callback: Callable[[int, int], None] | None = None,
) -> Path:
    """Download a file with progress tracking and atomic rename."""
    if dest.exists():
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)

    import requests

    logger.info(f"Downloading {label} ({size_mb}MB)...")
    tmp_path = dest.with_suffix(".tmp")
    try:
        resp = requests.get(url, stream=True, timeout=30)
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(tmp_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
                downloaded += len(chunk)
                if progress_callback:
                    progress_callback(downloaded, total)
        tmp_path.rename(dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    logger.info(f"Downloaded: {dest}")
    return dest


def _ensure_detection_model(
    progress_callback: Callable[[int, int], None] | None = None,
) -> Path:
    """Download the facexlib face detection model to Flopsy's model dir."""
    return _download_file(
        url=DETECTION_MODEL_URL,
        dest=FACE_MODEL_DIR / DETECTION_MODEL_FILE,
        label="Face Detection (RetinaFace)",
        size_mb=DETECTION_MODEL_SIZE_MB,
        progress_callback=progress_callback,
    )


def download_face_model(
    model_key: FaceRestoreModel = FaceRestoreModel.GFPGAN_V14,
    progress_callback: Callable[[int, int], None] | None = None,
) -> Path:
    """Download face restoration model weights AND the detection model."""
    # Download detection model first (needed at GFPGANer init time)
    _ensure_detection_model(progress_callback)

    info = MODEL_INFO_FACE[model_key]
    return _download_file(
        url=info["model_url"],
        dest=FACE_MODEL_DIR / info["file_name"],
        label=info["name"],
        size_mb=info["size_mb"],
        progress_callback=progress_callback,
    )


def load_face_restorer(
    model_key: FaceRestoreModel = FaceRestoreModel.GFPGAN_V14,
    upscale: int = 1,
) -> FaceRestoreState:
    """Load a face restoration model.

    Args:
        upscale: Output scale factor. Default 1 (native resolution) so the
                 separate upscaler module handles scaling. Set to 2 only if
                 using face restore standalone with bg_upsampler.

    Note: bg_upsampler is NOT passed at load time to avoid dangling references.
    It is set at enhance-time in the engine layer.
    """
    try:
        from gfpgan import GFPGANer
    except ImportError:
        raise ImportError(
            "Face restoration dependencies not installed. "
            "Run: pip install -e '.[face_restore]'"
        )

    import torch
    device = _get_device()
    model_path = download_face_model(model_key)
    info = MODEL_INFO_FACE[model_key]

    # Ensure detection model is available (facexlib will auto-download if
    # not found, but we pre-download to ~/.flopsy/ for consistency)
    detection_model_path = FACE_MODEL_DIR / DETECTION_MODEL_FILE
    if not detection_model_path.exists():
        _ensure_detection_model()

    restorer = GFPGANer(
        model_path=str(model_path),
        upscale=upscale,
        arch=info["arch"],
        channel_multiplier=info["channel_multiplier"],
        bg_upsampler=None,
        device=device,
    )

    # Warm-up: trigger Metal shader compilation on MPS.
    if device == "mps":
        logger.debug("Running GFPGAN warm-up for Metal shader compilation...")
        warmup_start = time.perf_counter()
        dummy = np.random.randint(0, 255, (256, 256, 3), dtype=np.uint8)
        try:
            restorer.enhance(dummy, has_aligned=False, paste_back=True)
        except Exception as e:
            logger.debug(f"GFPGAN warm-up produced expected exception: {e}")
        torch.mps.synchronize()
        warmup_elapsed = time.perf_counter() - warmup_start
        logger.info(f"GFPGAN Metal shader warm-up complete ({warmup_elapsed:.2f}s)")

    logger.info(f"Loaded {info['name']} on {device}")
    return FaceRestoreState(
        model_key=model_key,
        restorer=restorer,
        device=device,
    )


MAX_FACES = 10  # Advisory cap to prevent runaway processing on crowd photos


def restore_faces(
    state: FaceRestoreState,
    image: Image.Image,
    only_center_face: bool = False,
    weight: float = 0.5,
) -> FaceRestoreResult:
    """Restore faces in an image.

    Args:
        state: Loaded face restorer state.
        image: Input PIL Image (RGB).
        only_center_face: If True, only restore the largest/center face.
        weight: Blending weight for the restored face (0.0 = original, 1.0 = fully restored).
    """
    import torch

    original_size = image.size
    # GFPGANer expects BGR numpy array (OpenCV convention).
    img_bgr = np.array(image)[:, :, ::-1].copy()
    if img_bgr.ndim != 3 or img_bgr.shape[2] != 3:
        raise ValueError(f"Expected 3-channel RGB image, got shape {img_bgr.shape}")

    if state.device == "mps":
        torch.mps.synchronize()
    start = time.perf_counter()

    cropped_faces, restored_faces, restored_img = state.restorer.enhance(
        img_bgr,
        has_aligned=False,
        only_center_face=only_center_face,
        paste_back=True,
        weight=weight,
    )

    if not only_center_face and cropped_faces and len(cropped_faces) > MAX_FACES:
        logger.warning(
            f"Processed {len(cropped_faces)} faces (exceeds advisory cap of {MAX_FACES}). "
            f"Consider using only_center_face=True for large group photos."
        )

    if state.device == "mps":
        torch.mps.synchronize()
    elapsed = time.perf_counter() - start

    # Convert back to RGB PIL Image
    if restored_img is not None:
        output_image = Image.fromarray(restored_img[:, :, ::-1])
    else:
        # No faces detected -- return original
        output_image = image

    num_detected = len(cropped_faces) if cropped_faces else 0
    num_restored = len(restored_faces) if restored_faces else 0
    info = MODEL_INFO_FACE[state.model_key]

    logger.info(
        f"Face restore: {num_detected} detected, {num_restored} restored "
        f"({info['name']}, {elapsed:.2f}s)"
    )

    return FaceRestoreResult(
        image=output_image,
        original_size=original_size,
        output_size=output_image.size,
        num_faces_detected=num_detected,
        num_faces_restored=num_restored,
        time_seconds=round(elapsed, 2),
        model_name=info["name"],
    )


def unload_face_restorer(state: FaceRestoreState | None) -> None:
    """Unload face restorer and free memory."""
    if state is None:
        return

    import torch

    if state.device == "mps" and torch.backends.mps.is_available():
        torch.mps.synchronize()

    del state.restorer
    gc.collect()

    if torch.backends.mps.is_available():
        torch.mps.empty_cache()
    elif torch.cuda.is_available():
        torch.cuda.empty_cache()

    logger.info("Face restorer unloaded")

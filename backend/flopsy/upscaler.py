"""
Super-resolution upscaling via Real-ESRGAN and SwinIR.

Supports 2x and 4x scale factors with automatic tile-based processing
for memory efficiency. Models are loaded on-demand and cached.
"""

from __future__ import annotations

__all__ = [
    "UpscalerModel", "UpscalerState", "UpscaleResult", "MODEL_INFO",
    "download_model", "load_upscaler", "upscale", "unload",
]

import gc
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from enum import Enum

import numpy as np
from typing import Callable

from PIL import Image

# Monkey-patch: basicsr/realesrgan import torchvision.transforms.functional_tensor
# which was renamed to torchvision.transforms._functional_tensor in torchvision 0.18+.
# Must be applied before any basicsr import (basicsr.__init__ triggers the import chain).
import sys as _sys
if "torchvision.transforms.functional_tensor" not in _sys.modules:
    try:
        import torchvision.transforms.functional_tensor  # noqa: F401
    except ModuleNotFoundError:
        import torchvision.transforms._functional_tensor as _ft
        _sys.modules["torchvision.transforms.functional_tensor"] = _ft

logger = logging.getLogger(__name__)

UPSCALER_MODEL_DIR = Path.home() / ".flopsy" / "models" / "upscalers"

# Max output dimension (width or height) in pixels.
# Conservative default for Apple Silicon (24GB unified memory).
MAX_OUTPUT_RESOLUTION = 8192


class UpscalerModel(Enum):
    REALESRGAN_X4PLUS = "realesrgan-x4plus"
    REALESRGAN_ANIME = "realesrgan-x4plus-anime"
    SWINIR_CLASSICAL = "swinir-classical"


MODEL_INFO = {
    UpscalerModel.REALESRGAN_X4PLUS: {
        "name": "Real-ESRGAN x4plus",
        "description": "General-purpose 4x upscaler. Fast, good quality for photos and art.",
        "native_scale": 4,
        "model_url": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
        "file_name": "RealESRGAN_x4plus.pth",
        "size_mb": 64,
    },
    UpscalerModel.REALESRGAN_ANIME: {
        "name": "Real-ESRGAN Anime",
        "description": "Optimized for anime and illustration styles. 4x upscale.",
        "native_scale": 4,
        "model_url": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth",
        "file_name": "RealESRGAN_x4plus_anime_6B.pth",
        "size_mb": 40,
    },
    UpscalerModel.SWINIR_CLASSICAL: {
        "name": "SwinIR Classical SR",
        "description": "High-quality upscaler using Swin Transformer. Slower but better texture preservation.",
        "native_scale": 4,
        "model_url": "https://github.com/JingyunLiang/SwinIR/releases/download/v0.0/003_realSR_BSRGAN_DFOWMFC_s64w8_SwinIR-L_x4_GAN.pth",
        "file_name": "SwinIR_classicalSR_x4.pth",
        "size_mb": 120,
    },
}


@dataclass
class UpscalerState:
    model_key: UpscalerModel
    upsampler: object  # RealESRGANer instance or SwinIR model
    device: str
    native_scale: int
    tile_size: int = 400


@dataclass
class UpscaleResult:
    image: Image.Image
    original_size: tuple[int, int]
    upscaled_size: tuple[int, int]
    scale_factor: int
    model_name: str
    time_seconds: float


def _get_device() -> str:
    """Detect best available device for upscaling."""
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
    """Download a file with progress tracking and atomic rename.

    Skips if file already exists. Uses a .tmp intermediate to prevent
    partial files on failure.
    """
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


def _ensure_model_downloaded(
    model_key: UpscalerModel,
    progress_callback: Callable[[int, int], None] | None = None,
) -> Path:
    """Download upscaler weights if not already cached."""
    info = MODEL_INFO[model_key]
    return _download_file(
        url=info["model_url"],
        dest=UPSCALER_MODEL_DIR / info["file_name"],
        label=info["name"],
        size_mb=info["size_mb"],
        progress_callback=progress_callback,
    )


def download_model(
    model_key: UpscalerModel,
    progress_callback: Callable[[int, int], None] | None = None,
) -> Path:
    """Public API to download a model without loading it."""
    return _ensure_model_downloaded(model_key, progress_callback)


def load_upscaler(
    model_key: UpscalerModel = UpscalerModel.REALESRGAN_X4PLUS,
    tile_size: int = 400,
    half: bool | None = None,
) -> UpscalerState:
    """Load an upscaler model. Uses tile mode by default for memory safety.

    Args:
        model_key: Which upscaler model to load.
        tile_size: Tile size for processing. 0 = no tiling (uses more memory).
                   400 is safe for 24GB Macs with a diffusion model loaded.
        half: Use FP16. None = auto-detect (True on CUDA, False on MPS/CPU).
              MPS FP16 precision is less mature and can produce NaN artifacts,
              especially in attention-heavy models like SwinIR.
    """
    import torch
    device = _get_device()

    # Auto-detect FP16 safety per device
    if half is None:
        half = device == "cuda"  # Safe on CUDA, risky on MPS, unsupported on CPU
    if device == "cpu":
        half = False

    model_path = _ensure_model_downloaded(model_key)

    if model_key in (UpscalerModel.REALESRGAN_X4PLUS, UpscalerModel.REALESRGAN_ANIME):
        state = _load_realesrgan(model_key, model_path, tile_size, half, device)
    elif model_key == UpscalerModel.SWINIR_CLASSICAL:
        state = _load_swinir(model_key, model_path, tile_size, half, device)
    else:
        raise ValueError(f"Unknown upscaler model: {model_key}")

    # Warm-up: run a tiny dummy image to trigger Metal shader compilation on MPS.
    # First real inference is ~2-3x slower without this.
    if device == "mps":
        logger.debug("Running warm-up inference for Metal shader compilation...")
        warmup_start = time.perf_counter()
        dummy = np.random.randint(0, 255, (64, 64, 3), dtype=np.uint8)
        if model_key in (UpscalerModel.REALESRGAN_X4PLUS, UpscalerModel.REALESRGAN_ANIME):
            state.upsampler.enhance(dummy, outscale=4)
        elif model_key == UpscalerModel.SWINIR_CLASSICAL:
            _swinir_inference(state, dummy, tile_size=0)
        torch.mps.synchronize()
        warmup_elapsed = time.perf_counter() - warmup_start
        logger.info(f"Metal shader warm-up complete ({warmup_elapsed:.2f}s)")

    return state


def _load_realesrgan(
    model_key: UpscalerModel,
    model_path: Path,
    tile_size: int,
    half: bool,
    device: str,
) -> UpscalerState:
    """Load a Real-ESRGAN model."""
    try:
        from basicsr.archs.rrdbnet_arch import RRDBNet
        from realesrgan import RealESRGANer
    except ImportError:
        raise ImportError(
            "Upscaler dependencies not installed. Run: pip install -e '.[upscale]'"
        )

    info = MODEL_INFO[model_key]

    if model_key == UpscalerModel.REALESRGAN_ANIME:
        model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64,
                        num_block=6, num_grow_ch=32, scale=4)
    else:
        model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64,
                        num_block=23, num_grow_ch=32, scale=4)

    upsampler = RealESRGANer(
        scale=info["native_scale"],
        model_path=str(model_path),
        model=model,
        tile=tile_size,
        tile_pad=10,
        pre_pad=0,
        half=half,
        device=device,
    )

    logger.info(f"Loaded {info['name']} on {device} (tile={tile_size}, half={half})")
    return UpscalerState(
        model_key=model_key,
        upsampler=upsampler,
        device=device,
        native_scale=info["native_scale"],
        tile_size=tile_size,
    )


def _load_swinir(
    model_key: UpscalerModel,
    model_path: Path,
    tile_size: int,
    half: bool,
    device: str,
) -> UpscalerState:
    """Load a SwinIR model.

    NOTE: SwinIR doesn't use the RealESRGANer wrapper. It needs its own
    inference logic with manual tiling.
    """
    import torch
    try:
        from basicsr.archs.swinir_arch import SwinIR
    except ImportError:
        raise ImportError(
            "Upscaler dependencies not installed. Run: pip install -e '.[upscale]'"
        )

    model = SwinIR(
        upscale=4, in_chans=3, img_size=64, window_size=8,
        img_range=1.0, depths=[6, 6, 6, 6, 6, 6, 6, 6, 6],
        embed_dim=240, num_heads=[8, 8, 8, 8, 8, 8, 8, 8, 8],
        mlp_ratio=2, upsampler="nearest+conv", resi_connection="3conv",
    )
    state_dict = torch.load(str(model_path), map_location="cpu", weights_only=True)
    if "params_ema" in state_dict:
        state_dict = state_dict["params_ema"]
    elif "params" in state_dict:
        state_dict = state_dict["params"]
    model.load_state_dict(state_dict, strict=True)
    model.eval()
    model = model.to(device)
    if half:
        model = model.half()

    logger.info(f"Loaded SwinIR on {device} (half={half})")
    return UpscalerState(
        model_key=model_key,
        upsampler=model,
        device=device,
        native_scale=4,
        tile_size=tile_size,
    )


def upscale(
    state: UpscalerState,
    image: Image.Image,
    scale: int = 4,
) -> UpscaleResult:
    """Upscale an image using the loaded model.

    Args:
        state: Loaded upscaler state.
        image: Input PIL Image (RGB).
        scale: Desired output scale (2 or 4).

    For 2x output with a 4x-native model:
    - Real-ESRGAN: uses RealESRGANer's outscale parameter, which applies
      LANCZOS4 resampling to the 4x output. Still computes full 4x internally.
    - SwinIR: upscales 4x then downscales 2x via Lanczos.
    """
    if scale not in (2, 4, 8):
        raise ValueError(f"Scale must be 2, 4, or 8, got {scale}")

    original_size = image.size  # (width, height)

    # Validate output dimensions won't exceed the cap.
    out_w = original_size[0] * scale
    out_h = original_size[1] * scale
    if out_w > MAX_OUTPUT_RESOLUTION or out_h > MAX_OUTPUT_RESOLUTION:
        raise ValueError(
            f"Output {out_w}x{out_h} exceeds max {MAX_OUTPUT_RESOLUTION}px. "
            f"Use a smaller input or lower scale factor."
        )

    img_array = np.array(image)

    import torch

    # Synchronize MPS to get accurate timing (operations are queued async)
    if state.device == "mps":
        torch.mps.synchronize()
    start = time.perf_counter()

    def _run_once(arr, outscale=4):
        if state.model_key in (UpscalerModel.REALESRGAN_X4PLUS, UpscalerModel.REALESRGAN_ANIME):
            out, _ = state.upsampler.enhance(arr, outscale=outscale)
            return out
        elif state.model_key == UpscalerModel.SWINIR_CLASSICAL:
            return _swinir_inference(state, arr, tile_size=state.tile_size)
        else:
            raise ValueError(f"Unknown model: {state.model_key}")

    if scale == 8:
        # Two passes through the native 4x model for true 8x
        output_array = _run_once(img_array, outscale=4)
        output_array = _run_once(output_array, outscale=4)
    else:
        output_array = _run_once(img_array, outscale=scale)

    if state.device == "mps":
        torch.mps.synchronize()
    elapsed = time.perf_counter() - start
    output_image = Image.fromarray(output_array)

    # SwinIR has no native 2x -- downscale the 4x result
    if scale == 2 and state.model_key == UpscalerModel.SWINIR_CLASSICAL:
        target_w = original_size[0] * 2
        target_h = original_size[1] * 2
        output_image = output_image.resize((target_w, target_h), Image.LANCZOS)

    upscaled_size = output_image.size
    info = MODEL_INFO[state.model_key]

    logger.info(
        f"Upscaled {original_size[0]}x{original_size[1]} -> "
        f"{upscaled_size[0]}x{upscaled_size[1]} "
        f"({info['name']}, {elapsed:.2f}s)"
    )

    return UpscaleResult(
        image=output_image,
        original_size=original_size,
        upscaled_size=upscaled_size,
        scale_factor=scale,
        model_name=info["name"],
        time_seconds=round(elapsed, 2),
    )


def _swinir_inference(
    state: UpscalerState,
    img_array: np.ndarray,
    tile_size: int = 400,
    tile_pad: int = 16,
) -> np.ndarray:
    """Run SwinIR inference with tiling for memory safety.

    Splits the input into overlapping tiles, upscales each independently,
    and blends at seams.
    """
    import torch

    scale = state.native_scale
    window_size = 8
    h, w, c = img_array.shape

    # Convert to float tensor
    img = img_array.astype(np.float32) / 255.0
    img_tensor = torch.from_numpy(img).permute(2, 0, 1).unsqueeze(0)
    img_tensor = img_tensor.to(state.device)
    if next(state.upsampler.parameters()).dtype == torch.float16:
        img_tensor = img_tensor.half()

    def _pad_and_infer(tile: torch.Tensor) -> torch.Tensor:
        """Pad a tile to multiple of window_size, run inference, crop back."""
        _, _, th, tw = tile.shape
        pad_h = (window_size - th % window_size) % window_size
        pad_w = (window_size - tw % window_size) % window_size
        if pad_h > 0 or pad_w > 0:
            tile = torch.nn.functional.pad(tile, (0, pad_w, 0, pad_h), mode="reflect")
        with torch.no_grad():
            out = state.upsampler(tile)
        # Crop to actual output size (remove padding, scaled)
        return out[:, :, :th * scale, :tw * scale]

    if tile_size == 0 or (h <= tile_size and w <= tile_size):
        # No tiling needed -- process whole image
        output = _pad_and_infer(img_tensor)
    else:
        # Tiled processing with overlap blending
        output = torch.zeros(1, c, h * scale, w * scale,
                             dtype=img_tensor.dtype, device=state.device)
        weight = torch.zeros(1, 1, h * scale, w * scale,
                             dtype=img_tensor.dtype, device=state.device)

        for y in range(0, h, tile_size):
            for x in range(0, w, tile_size):
                # Extract tile with padding for overlap
                y1 = max(0, y - tile_pad)
                x1 = max(0, x - tile_pad)
                y2 = min(h, y + tile_size + tile_pad)
                x2 = min(w, x + tile_size + tile_pad)
                tile = img_tensor[:, :, y1:y2, x1:x2]

                tile_out = _pad_and_infer(tile)

                # Place output, accounting for padding offset
                oy1 = (y - y1) * scale
                ox1 = (x - x1) * scale
                oy2 = oy1 + min(tile_size, h - y) * scale
                ox2 = ox1 + min(tile_size, w - x) * scale

                dst_y1 = y * scale
                dst_x1 = x * scale
                dst_y2 = dst_y1 + (oy2 - oy1)
                dst_x2 = dst_x1 + (ox2 - ox1)

                output[:, :, dst_y1:dst_y2, dst_x1:dst_x2] += tile_out[:, :, oy1:oy2, ox1:ox2]
                weight[:, :, dst_y1:dst_y2, dst_x1:dst_x2] += 1

        output = output / weight.clamp(min=1)

    output = output.squeeze(0).permute(1, 2, 0).clamp(0, 1)
    output = (output.float().cpu().numpy() * 255).astype(np.uint8)
    return output


def unload(state: UpscalerState | None) -> None:
    """Unload upscaler model and free memory."""
    if state is None:
        return

    import torch

    # Ensure all pending MPS operations complete before freeing memory
    if state.device == "mps" and torch.backends.mps.is_available():
        torch.mps.synchronize()

    del state.upsampler
    gc.collect()

    if torch.backends.mps.is_available():
        torch.mps.empty_cache()
    elif torch.cuda.is_available():
        torch.cuda.empty_cache()

    logger.info("Upscaler unloaded")

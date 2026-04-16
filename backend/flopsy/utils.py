"""Shared utilities for backend modules."""

import logging
import random
import re
import sys
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

_WILDCARD_RE = re.compile(r"\{([^{}]*)\}")
_VARIABLE_RE = re.compile(r"\$([a-z][a-z0-9_]*)")


def safe_model_name(model_id: str) -> str:
    """Convert a model ID (e.g. 'runwayml/stable-diffusion-v1-5') to a filesystem-safe name."""
    return model_id.replace("/", "--").replace(":", "--")


def expand_prompt_wildcards(text: str, seed: int) -> str:
    """Expand A1111-style {a|b|c} wildcards by picking one option per group.

    Deterministic for a given seed so remixes with the same seed stay reproducible.
    Nested groups are resolved by iterating until the text stops changing.
    """
    if not text or "{" not in text:
        return text
    rng = random.Random(seed)
    prev = None
    while prev != text:
        prev = text
        text = _WILDCARD_RE.sub(lambda m: rng.choice(m.group(1).split("|")), text)
    return text


def expand_prompt_variables(
    text: str,
    variables: dict[str, list[str]],
    pins: dict[str, str] | None = None,
) -> str:
    """Rewrite $name references to {opt1|opt2|...} wildcard groups.

    Unknown names pass through literally (logged as warning) — a typo must
    not break generation. When `pins` contains a name, that $name resolves
    directly to the pinned value (used for pinning in stage 3 of the library
    feature).

    Pure function: no manager, no lock — takes a plain variables dict so it's
    trivial to unit test and mirrors expand_prompt_wildcards.
    """
    if not text or "$" not in text:
        return text

    pins = pins or {}

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in pins:
            return pins[name]
        if name in variables:
            return "{" + "|".join(variables[name]) + "}"
        logger.warning("Unknown variable in prompt: $%s", name)
        return match.group(0)

    return _VARIABLE_RE.sub(replace, text)


def patch_torchvision_compat() -> None:
    """Monkey-patch torchvision for basicsr/realesrgan/gfpgan compatibility.

    torchvision 0.18+ renamed transforms.functional_tensor to transforms._functional_tensor.
    basicsr (used by realesrgan and gfpgan) imports the old name. This must run before
    any basicsr import.
    """
    if "torchvision.transforms.functional_tensor" not in sys.modules:
        try:
            import torchvision.transforms.functional_tensor  # noqa: F401
        except ModuleNotFoundError:
            import torchvision.transforms._functional_tensor as _ft
            sys.modules["torchvision.transforms.functional_tensor"] = _ft


def get_torch_device() -> str:
    """Detect best available torch device: mps → cuda → cpu."""
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    elif torch.cuda.is_available():
        return "cuda"
    return "cpu"


def release_device_memory(device: str, *, sync: bool = False) -> None:
    """gc.collect + empty_cache for the given torch device.

    `sync=True` adds `torch.mps.synchronize()` first — required when freeing
    memory immediately after pending MPS ops (upscaler/face_restore).
    """
    import gc

    import torch

    if sync and device == "mps" and torch.backends.mps.is_available():
        torch.mps.synchronize()

    gc.collect()

    if device == "mps" and torch.backends.mps.is_available():
        torch.mps.empty_cache()
    elif device == "cuda" and torch.cuda.is_available():
        torch.cuda.empty_cache()


def download_file(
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

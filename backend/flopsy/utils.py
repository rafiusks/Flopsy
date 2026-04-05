"""Shared utilities for backend modules."""

import logging
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)


def get_torch_device() -> str:
    """Detect best available torch device: mps → cuda → cpu."""
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    elif torch.cuda.is_available():
        return "cuda"
    return "cpu"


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

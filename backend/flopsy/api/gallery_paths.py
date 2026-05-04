"""Shared gallery path validation helpers for API routes."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import HTTPException

GALLERY_DIR = Path.home() / ".flopsy" / "gallery"
_GALLERY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def validate_gallery_id(gallery_id: str) -> None:
    if not _GALLERY_ID_RE.match(gallery_id):
        raise HTTPException(400, "Invalid gallery ID")


def resolve_gallery_image(
    gallery_id: str,
    gallery_dir: str | Path = GALLERY_DIR,
) -> Path:
    """Validate gallery_id and return image path. Raises HTTPException on failure."""
    validate_gallery_id(gallery_id)
    img_path = Path(gallery_dir) / f"{gallery_id}.png"
    if not img_path.exists():
        raise HTTPException(404, f"Gallery image not found: {gallery_id}")
    return img_path

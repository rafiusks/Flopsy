"""Gallery REST routes."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from flopsy.api.gallery_paths import GALLERY_DIR, validate_gallery_id

router = APIRouter()


class GalleryEntryResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    prompt: str
    negative_prompt: str
    model_id: str
    width: int
    height: int
    steps: int
    guidance_scale: float
    seed: int
    time_seconds: float
    created_at: str
    has_image: bool


class DeleteGalleryEntryResponse(BaseModel):
    status: str
    id: str


def _list_gallery_sync() -> list[dict]:
    """Synchronous gallery scan; callers run it in an executor."""
    if not GALLERY_DIR.exists():
        return []
    entries: list[dict] = []
    for meta_file in sorted(GALLERY_DIR.glob("*.json"), reverse=True):
        try:
            meta = json.loads(meta_file.read_text())
            meta["has_image"] = (GALLERY_DIR / f"{meta['id']}.png").exists()
            entries.append(meta)
        except Exception:
            continue
    return entries


@router.get("/api/gallery", response_model=list[GalleryEntryResponse])
async def list_gallery():
    """List all gallery entries, newest first."""
    return await asyncio.get_running_loop().run_in_executor(None, _list_gallery_sync)


@router.get("/api/gallery/{gallery_id}/image")
async def get_gallery_image(gallery_id: str):
    """Serve a gallery image as PNG."""
    validate_gallery_id(gallery_id)
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    if not img_path.exists():
        raise HTTPException(404, "Image not found")
    return FileResponse(
        img_path,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@router.delete("/api/gallery/{gallery_id}", response_model=DeleteGalleryEntryResponse)
async def delete_gallery_entry(gallery_id: str):
    """Delete a gallery entry (image + metadata)."""
    validate_gallery_id(gallery_id)
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    meta_path = GALLERY_DIR / f"{gallery_id}.json"
    if not img_path.exists() and not meta_path.exists():
        raise HTTPException(404, "Gallery entry not found")
    if img_path.exists():
        img_path.unlink()
    if meta_path.exists():
        meta_path.unlink()
    return DeleteGalleryEntryResponse(status="deleted", id=gallery_id)

"""Gallery persistence for generated and processed images."""

from __future__ import annotations

import io
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_GALLERY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


@dataclass(frozen=True)
class GallerySaveResult:
    """Result of writing an image plus gallery metadata."""

    gallery_id: str
    image_path: Path


class GalleryService:
    """Writes gallery image files and metadata sidecars."""

    def __init__(self, gallery_dir: str | Path):
        self.gallery_dir = Path(gallery_dir)
        self.gallery_dir.mkdir(parents=True, exist_ok=True)

    def save_generation(self, image: Any, request: Any, seed: int, metrics: Any) -> str:
        gallery_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        img_path = self.gallery_dir / f"{gallery_id}.png"
        meta_path = self.gallery_dir / f"{gallery_id}.json"

        img_path.write_bytes(self.image_to_png_bytes(image))
        meta_path.write_text(json.dumps({
            "id": gallery_id,
            "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "model_id": request.model_id,
            "width": request.width,
            "height": request.height,
            "steps": request.steps,
            "guidance_scale": request.guidance_scale,
            "seed": seed,
            "time_seconds": metrics.time_seconds,
            "iterations_per_second": metrics.iterations_per_second,
            "peak_memory_mb": metrics.peak_memory_mb,
            "backend_name": metrics.backend_name,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }, indent=2))
        return gallery_id

    def resolve_image_path(self, gallery_id: str) -> Path:
        """Resolve a gallery id to an existing PNG path."""
        if not _GALLERY_ID_RE.match(gallery_id):
            raise ValueError(f"Invalid gallery ID: {gallery_id}")
        image_path = self.gallery_dir / f"{gallery_id}.png"
        if not image_path.exists():
            raise FileNotFoundError(f"Gallery image not found: {gallery_id}")
        return image_path

    def save_postprocess(
        self,
        image: Any,
        source_gallery_id: str,
        operation: str,
        filename_suffix: str,
        extra_meta: dict[str, Any],
    ) -> GallerySaveResult:
        """Save a post-processed image and metadata sidecar."""
        source_path = self.resolve_image_path(source_gallery_id)
        gallery_id = f"{source_path.stem}_{filename_suffix}_{uuid.uuid4().hex[:6]}"
        image_path = self.gallery_dir / f"{gallery_id}.png"
        meta_path = self.gallery_dir / f"{gallery_id}.json"

        image_path.write_bytes(self.image_to_png_bytes(image))
        source_meta = self._read_metadata(source_gallery_id)
        meta_path.write_text(json.dumps({
            "id": gallery_id,
            "prompt": source_meta.get("prompt", ""),
            "negative_prompt": source_meta.get("negative_prompt", ""),
            "model_id": source_meta.get("model_id", ""),
            "width": image.size[0],
            "height": image.size[1],
            "steps": source_meta.get("steps", 0),
            "guidance_scale": source_meta.get("guidance_scale", 0),
            "seed": source_meta.get("seed", 0),
            "time_seconds": extra_meta.get("time_seconds", 0),
            "iterations_per_second": 0,
            "peak_memory_mb": 0,
            "backend_name": operation,
            "source_id": source_gallery_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            **extra_meta,
        }, indent=2))
        return GallerySaveResult(gallery_id=gallery_id, image_path=image_path)

    def _read_metadata(self, gallery_id: str) -> dict[str, Any]:
        meta_path = self.gallery_dir / f"{gallery_id}.json"
        if not meta_path.exists():
            return {}
        try:
            data = json.loads(meta_path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}
        if isinstance(data, dict):
            return data
        return {}

    @staticmethod
    def image_to_png_bytes(image: Any) -> bytes:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

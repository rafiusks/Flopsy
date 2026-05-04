"""Generation job orchestration helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from flopsy.engine import GenerationRequest, GenerationResult


@dataclass(frozen=True)
class QueueGenerationResult:
    """Queue-facing generation result payload."""

    gallery_id: str
    image_url: str
    seed_used: int
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    backend_name: str

    @classmethod
    def from_engine_result(cls, result: GenerationResult) -> "QueueGenerationResult":
        """Build the stable queue payload from an engine generation result."""
        return cls(
            gallery_id=result.gallery_id,
            image_url=f"/api/gallery/{result.gallery_id}/image",
            seed_used=result.seed_used,
            time_seconds=result.time_seconds,
            iterations_per_second=result.iterations_per_second,
            peak_memory_mb=result.peak_memory_mb,
            backend_name=result.backend_name,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "gallery_id": self.gallery_id,
            "image_url": self.image_url,
            "seed_used": self.seed_used,
            "time_seconds": self.time_seconds,
            "iterations_per_second": self.iterations_per_second,
            "peak_memory_mb": self.peak_memory_mb,
            "backend_name": self.backend_name,
        }


class GenerationJobService:
    """Translates queued generation params into engine calls and queue payloads."""

    def __init__(self, engine) -> None:
        self.engine = engine

    def run(
        self,
        params: Mapping[str, Any],
        *,
        step_callback: Callable[..., None] | None = None,
    ) -> QueueGenerationResult:
        request = GenerationRequest(**dict(params))
        result = self.engine.generate(request, step_callback=step_callback)
        return QueueGenerationResult.from_engine_result(result)

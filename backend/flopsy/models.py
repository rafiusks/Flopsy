"""
Model registry — knows what's available and what your hardware can run.

Each model entry includes VRAM requirements so Flopsy can tell you
upfront: "this will work on your machine" vs "you'll need more VRAM".
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from flopsy.hardware import SystemProfile, Accelerator


class ModelCategory(str, Enum):
    GENERAL = "general"
    ANIME = "anime"
    PHOTOREALISTIC = "photorealistic"
    ARTISTIC = "artistic"


class CompatibilityLevel(str, Enum):
    FULL = "full"               # Runs great, plenty of headroom
    COMPATIBLE = "compatible"   # Will work, may be slow or need optimizations
    TIGHT = "tight"             # Possible with aggressive memory optimization
    INCOMPATIBLE = "incompatible"  # Won't fit


@dataclass
class ModelEntry:
    """A model that Flopsy knows about."""
    id: str                         # HuggingFace repo ID
    name: str                       # Display name
    description: str
    category: ModelCategory
    min_vram_mb: int                # Minimum VRAM to run at all
    recommended_vram_mb: int        # VRAM for comfortable generation
    default_width: int = 512
    default_height: int = 512
    default_steps: int = 20
    supports_cpu: bool = False      # Can run on CPU (slowly)

    def check_compatibility(self, profile: SystemProfile) -> CompatibilityLevel:
        """Check if this model can run on the given hardware."""
        available = profile.best_vram_mb

        if available == 0 and not self.supports_cpu:
            # No GPU and model doesn't support CPU
            if profile.ram_mb >= self.recommended_vram_mb * 2:
                return CompatibilityLevel.TIGHT  # CPU with enough RAM
            return CompatibilityLevel.INCOMPATIBLE

        if available == 0 and self.supports_cpu:
            return CompatibilityLevel.COMPATIBLE

        if available >= self.recommended_vram_mb:
            return CompatibilityLevel.FULL
        elif available >= self.min_vram_mb:
            return CompatibilityLevel.COMPATIBLE
        elif available >= self.min_vram_mb * 0.8:
            return CompatibilityLevel.TIGHT
        else:
            return CompatibilityLevel.INCOMPATIBLE


# ------------------------------------------------------------------
# Built-in model registry
# Users can extend this, but these ship out of the box.
# ------------------------------------------------------------------

BUILTIN_MODELS: list[ModelEntry] = [
    ModelEntry(
        id="stabilityai/stable-diffusion-xl-base-1.0",
        name="Stable Diffusion XL",
        description="High-quality 1024x1024 generation. The versatile workhorse.",
        category=ModelCategory.GENERAL,
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=25,
    ),
    ModelEntry(
        id="runwayml/stable-diffusion-v1-5",
        name="Stable Diffusion 1.5",
        description="Classic SD. Lighter, faster, huge ecosystem of fine-tunes.",
        category=ModelCategory.GENERAL,
        min_vram_mb=3500,
        recommended_vram_mb=4000,
        default_width=512,
        default_height=512,
        default_steps=20,
        supports_cpu=True,
    ),
    ModelEntry(
        id="black-forest-labs/FLUX.1-schnell",
        name="FLUX.1 Schnell",
        description="Fast, high-quality generation. Great for iteration.",
        category=ModelCategory.GENERAL,
        min_vram_mb=8000,
        recommended_vram_mb=12000,
        default_width=1024,
        default_height=1024,
        default_steps=4,
    ),
    ModelEntry(
        id="black-forest-labs/FLUX.1-dev",
        name="FLUX.1 Dev",
        description="Higher quality FLUX variant. Slower but stunning results.",
        category=ModelCategory.GENERAL,
        min_vram_mb=12000,
        recommended_vram_mb=16000,
        default_width=1024,
        default_height=1024,
        default_steps=20,
    ),
    ModelEntry(
        id="Linaqruf/anything-v3.0",
        name="Anything V3",
        description="Popular anime-focused model. Great for illustration styles.",
        category=ModelCategory.ANIME,
        min_vram_mb=3500,
        recommended_vram_mb=4000,
        default_width=512,
        default_height=512,
        default_steps=20,
        supports_cpu=True,
    ),
]


def get_compatible_models(profile: SystemProfile) -> list[tuple[ModelEntry, CompatibilityLevel]]:
    """
    Return all models with their compatibility level for the given hardware.
    Sorted: FULL first, then COMPATIBLE, then TIGHT. INCOMPATIBLE last.
    """
    results = [
        (model, model.check_compatibility(profile))
        for model in BUILTIN_MODELS
    ]

    priority = {
        CompatibilityLevel.FULL: 0,
        CompatibilityLevel.COMPATIBLE: 1,
        CompatibilityLevel.TIGHT: 2,
        CompatibilityLevel.INCOMPATIBLE: 3,
    }

    results.sort(key=lambda x: priority[x[1]])
    return results

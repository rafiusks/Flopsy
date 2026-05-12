"""
Model sources — discover and download models from HuggingFace + Civitai.

Two tiers:
  1. Featured: hand-curated list of proven, tested models with Flopsy metadata.
  2. Search:   live queries against HuggingFace Hub and Civitai APIs.

Download manager handles progress tracking, cancellation, and disk management.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable

from huggingface_hub import (
    HfApi,
    hf_hub_download,
)
from huggingface_hub.utils import RepositoryNotFoundError

from .utils import safe_model_name

logger = logging.getLogger("flopsy.sources")

HF_SEARCH_SORT_FIELDS = {
    "trending": "trendingScore",
    "downloads": "downloads",
    "likes": "likes",
}


class RegionBlockedError(Exception):
    """Raised when an API blocks access based on region."""

    pass


# ── Data types ───────────────────────────────────────────────────


class ModelSource(str, Enum):
    FEATURED = "featured"
    HUGGINGFACE = "huggingface"
    CIVITAI = "civitai"
    LOCAL = "local"


class DownloadStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class PipelineType(str, Enum):
    TEXT2IMG = "text2img"
    IMG2IMG = "img2img"
    INPAINT = "inpaint"
    UNKNOWN = "unknown"


@dataclass
class RemoteModel:
    """A model discovered from any source (HuggingFace, Civitai, or featured list)."""

    id: str  # HuggingFace repo ID or Civitai model ID
    name: str
    description: str
    source: ModelSource
    author: str = ""
    likes: int = 0
    downloads: int = 0
    tags: list[str] = field(default_factory=list)
    pipeline_type: PipelineType = PipelineType.TEXT2IMG
    # VRAM estimates (0 = unknown, frontend will show "unknown")
    min_vram_mb: int = 0
    recommended_vram_mb: int = 0
    # Defaults
    default_width: int = 512
    default_height: int = 512
    default_steps: int = 20
    # Size on disk
    size_mb: int = 0
    # Is this already downloaded locally?
    is_local: bool = False
    local_path: str | None = None
    # Featured models get extra metadata
    is_featured: bool = False
    featured_badge: str = ""  # e.g. "Staff Pick", "Fast", "Beginner Friendly"
    # Preview image URL (Civitai provides these, HF sometimes)
    preview_url: str = ""
    # For Civitai models, the direct download URL
    download_url: str = ""
    # Pre-computed variants for featured models (bypasses repo scanning)
    precomputed_variants: list[dict] | None = None
    # Architecture type — used for backend routing ("sd", "sdxl", "sd3", "flux")
    arch: str = "sd15"
    # Fast generation metadata
    fast_gen: bool = False
    default_guidance_scale: float = 7.5
    min_steps: int = 1
    max_steps: int = 150
    scheduler_class: str = ""  # Override scheduler on load
    scheduler_config: dict = field(default_factory=dict)
    # ── Metadata for Model Card ──
    license: str | None = None
    trigger_words: list[str] = field(default_factory=list)
    model_type: str = "checkpoint"  # checkpoint | lora | vae | controlnet | other
    format: str | None = None  # "fp16", "fp8", "bf16", "gguf-q4_0", "single-file", ...
    base_model: str | None = None  # for LoRAs/VAEs — the checkpoint they target


@dataclass
class FileProgress:
    """Tracks a single file in a download."""

    filename: str
    size_mb: float
    status: str = "pending"  # "pending", "downloading", "completed"


@dataclass
class DownloadTask:
    """Tracks an in-progress download."""

    model_id: str
    model_name: str
    source: ModelSource
    status: DownloadStatus = DownloadStatus.QUEUED
    progress: float = 0.0  # 0.0 - 1.0
    downloaded_mb: float = 0.0
    total_mb: float = 0.0
    speed_mbps: float = 0.0
    error: str = ""
    started_at: float = 0.0
    completed_at: float = 0.0
    files: list[FileProgress] = field(default_factory=list)
    current_file: str = ""
    _cancel: bool = False
    _pause: bool = False


# ── Featured models registry ─────────────────────────────────────
# These are hand-tested models with accurate VRAM numbers and defaults.

FEATURED_MODELS: list[RemoteModel] = [
    # --- Beginner-friendly, low VRAM ---
    RemoteModel(
        id="runwayml/stable-diffusion-v1-5",
        name="Stable Diffusion 1.5",
        description="The classic. Lightweight, fast, massive ecosystem of fine-tunes and LoRAs. Perfect starting point.",
        source=ModelSource.FEATURED,
        author="Runway ML",
        likes=15000,
        downloads=5000000,
        tags=["sd1.5", "general", "lightweight"],
        min_vram_mb=3500,
        recommended_vram_mb=4000,
        default_width=512,
        default_height=512,
        default_steps=20,
        size_mb=4200,
        is_featured=True,
        featured_badge="Beginner Friendly",
        preview_url="https://huggingface.co/runwayml/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly-thumbnail.png",
        arch="sd15",
        precomputed_variants=[
            {
                "key": "fp16_safetensors",
                "precision": "fp16",
                "format": "safetensors",
                "total_size_mb": 2615,
                "file_count": 15,
                "label": "Half precision — smaller, faster, recommended for GPU",
            },
            {
                "key": "fp32_safetensors",
                "precision": "fp32",
                "format": "safetensors",
                "total_size_mb": 5228,
                "file_count": 15,
                "label": "Full precision — larger, only needed for training",
            },
        ],
    ),
    RemoteModel(
        id="Lykon/dreamshaper-8",
        name="DreamShaper 8",
        description="Versatile fine-tune of SD 1.5. Excellent photorealism and artistic style in one model.",
        source=ModelSource.FEATURED,
        author="Lykon",
        likes=3200,
        downloads=800000,
        tags=["sd1.5", "general", "photorealistic", "artistic"],
        min_vram_mb=3500,
        recommended_vram_mb=4000,
        default_width=512,
        default_height=512,
        default_steps=25,
        size_mb=2100,
        is_featured=True,
        featured_badge="Versatile",
        preview_url="https://huggingface.co/Lykon/dreamshaper-8/resolve/main/image.png",
        arch="sd15",
    ),
    RemoteModel(
        id="Linaqruf/anything-v3.0",
        name="Anything V3",
        description="The go-to anime/illustration model. Beautiful stylized outputs with minimal prompting.",
        source=ModelSource.FEATURED,
        author="Linaqruf",
        likes=2800,
        downloads=600000,
        tags=["sd1.5", "anime", "illustration"],
        min_vram_mb=3500,
        recommended_vram_mb=4000,
        default_width=512,
        default_height=512,
        default_steps=20,
        size_mb=4100,
        is_featured=True,
        featured_badge="Best Anime",
        arch="sd15",
    ),
    # --- Mid-range, good quality ---
    RemoteModel(
        id="stabilityai/stable-diffusion-xl-base-1.0",
        name="Stable Diffusion XL",
        description="High-quality 1024×1024 generation. The versatile workhorse for serious work.",
        source=ModelSource.FEATURED,
        author="Stability AI",
        likes=8000,
        downloads=3000000,
        tags=["sdxl", "general", "high-quality"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=25,
        size_mb=6900,
        is_featured=True,
        featured_badge="Staff Pick",
        preview_url="https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/01.png",
        arch="sdxl",
        default_guidance_scale=6.0,
    ),
    RemoteModel(
        id="SG161222/RealVisXL_V4.0",
        name="RealVisXL V4",
        description="Photorealistic SDXL fine-tune. Stunning lifelike images with natural lighting.",
        source=ModelSource.FEATURED,
        author="SG161222",
        likes=1800,
        downloads=400000,
        tags=["sdxl", "photorealistic", "realistic"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=25,
        size_mb=6900,
        is_featured=True,
        featured_badge="Best Photo",
        arch="sdxl",
        default_guidance_scale=6.0,
    ),
    RemoteModel(
        id="Corcelio/mobius",
        name="Mobius",
        description="SDXL fine-tune optimized for prompt adherence. Does exactly what you ask.",
        source=ModelSource.FEATURED,
        author="Corcelio",
        likes=1200,
        downloads=200000,
        tags=["sdxl", "general", "prompt-adherent"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=30,
        size_mb=6900,
        is_featured=True,
        featured_badge="Prompt Accurate",
        arch="sdxl",
        default_guidance_scale=6.0,
    ),
    RemoteModel(
        id="stablediffusionapi/juggernaut-xl-v9",
        name="Juggernaut XL v9",
        description="Top-tier SDXL model for photorealism. Cinematic quality with great faces.",
        source=ModelSource.FEATURED,
        author="Juggernaut",
        likes=2500,
        downloads=500000,
        tags=["sdxl", "photorealistic", "cinematic"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=30,
        size_mb=6900,
        is_featured=True,
        featured_badge="Cinematic",
        arch="sdxl",
        default_guidance_scale=6.0,
    ),
    # --- Fast generation (Turbo / Lightning) ---
    RemoteModel(
        id="stabilityai/sdxl-turbo",
        name="SDXL Turbo",
        description="Distilled SDXL for real-time generation. Designed for 1-4 steps, no negative prompt.",
        source=ModelSource.FEATURED,
        author="Stability AI",
        likes=4000,
        downloads=1200000,
        tags=["sdxl", "turbo", "fast"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=512,
        default_height=512,
        default_steps=4,
        size_mb=6900,
        is_featured=True,
        featured_badge="Turbo",
        arch="sdxl",
        fast_gen=True,
        default_guidance_scale=0.0,
        min_steps=1,
        scheduler_class="EulerAncestralDiscreteScheduler",
        scheduler_config={"timestep_spacing": "trailing"},
    ),
    RemoteModel(
        id="ByteDance/SDXL-Lightning",
        name="SDXL Lightning",
        description="4-step SDXL via progressive distillation. Best quality among fast-gen models.",
        source=ModelSource.FEATURED,
        author="ByteDance",
        likes=3500,
        downloads=900000,
        tags=["sdxl", "lightning", "fast"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=4,
        size_mb=6900,
        is_featured=True,
        featured_badge="Lightning",
        arch="sdxl",
        fast_gen=True,
        default_guidance_scale=0.0,
        min_steps=4,
        max_steps=4,
        scheduler_class="EulerDiscreteScheduler",
        scheduler_config={"timestep_spacing": "trailing"},
    ),
    # --- High-end, needs more VRAM ---
    RemoteModel(
        id="black-forest-labs/FLUX.1-schnell",
        name="FLUX.1 Schnell",
        description="Lightning-fast generation in just 4 steps. Best speed/quality ratio available.",
        source=ModelSource.FEATURED,
        author="Black Forest Labs",
        likes=5000,
        downloads=1500000,
        tags=["flux", "fast", "high-quality"],
        min_vram_mb=16000,
        recommended_vram_mb=32000,
        default_width=1024,
        default_height=1024,
        default_steps=4,
        size_mb=23000,
        is_featured=True,
        featured_badge="Fast",
        preview_url="https://huggingface.co/black-forest-labs/FLUX.1-schnell/resolve/main/schnell_grid.jpeg",
        arch="flux",
    ),
    RemoteModel(
        id="black-forest-labs/FLUX.1-dev",
        name="FLUX.1 Dev",
        description="The best open-source image model. Exceptional quality, strong prompt following.",
        source=ModelSource.FEATURED,
        author="Black Forest Labs",
        likes=9000,
        downloads=2000000,
        tags=["flux", "high-quality", "state-of-art"],
        min_vram_mb=20000,
        recommended_vram_mb=32000,
        default_width=1024,
        default_height=1024,
        default_steps=20,
        size_mb=23000,
        is_featured=True,
        featured_badge="Best Quality",
        preview_url="https://huggingface.co/black-forest-labs/FLUX.1-dev/resolve/main/dev_grid.jpg",
        arch="flux",
    ),
    RemoteModel(
        id="stabilityai/stable-diffusion-3.5-large",
        name="Stable Diffusion 3.5 Large",
        description="Stability's latest architecture. Great text rendering and composition.",
        source=ModelSource.FEATURED,
        author="Stability AI",
        likes=3000,
        downloads=800000,
        tags=["sd3", "high-quality", "text-rendering"],
        min_vram_mb=10000,
        recommended_vram_mb=16000,
        default_width=1024,
        default_height=1024,
        default_steps=28,
        size_mb=16000,
        is_featured=True,
        featured_badge="Latest",
        preview_url="https://huggingface.co/stabilityai/stable-diffusion-3.5-large/resolve/main/sd3.5_large_demo.png",
        arch="sd3",
    ),
    RemoteModel(
        id="stabilityai/stable-diffusion-3.5-medium",
        name="Stable Diffusion 3.5 Medium",
        description="SD3 in a smaller package. Good balance of quality and resource usage.",
        source=ModelSource.FEATURED,
        author="Stability AI",
        likes=2000,
        downloads=500000,
        tags=["sd3", "balanced"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=28,
        size_mb=10000,
        is_featured=True,
        featured_badge="Balanced",
        preview_url="https://huggingface.co/stabilityai/stable-diffusion-3.5-medium/resolve/main/sd3.5_medium_demo.jpg",
        arch="sd3",
    ),
    RemoteModel(
        id="black-forest-labs/FLUX.2-klein-4B",
        name="FLUX.2 Klein 4B",
        description="Compact FLUX model. Fast generation with good quality at a fraction of the size.",
        source=ModelSource.FEATURED,
        author="Black Forest Labs",
        likes=500,
        downloads=100000,
        tags=["flux", "fast", "compact"],
        min_vram_mb=12000,
        recommended_vram_mb=24000,
        default_width=512,
        default_height=512,
        default_steps=4,
        size_mb=8000,
        is_featured=True,
        featured_badge="Compact",
        arch="flux",
    ),
    # --- Z Image Turbo (DiT, distilled) ---
    # NOTE: On Apple Silicon, mflux handles its own download from HF Hub cache.
    # The precomputed_variants below are for the Diffusers download path (CUDA).
    # The repo has bf16 weights but without .fp16. filename suffix, so the
    # variant scanner misidentifies them as fp32. We bypass with precomputed.
    RemoteModel(
        id="Tongyi-MAI/Z-Image-Turbo",
        name="Z Image Turbo",
        description="6B DiT distilled for 8-step generation. #1 open-source on AI Arena. No negative prompts (distilled).",
        source=ModelSource.FEATURED,
        author="Tongyi-MAI",
        likes=0,
        downloads=0,
        tags=["zimage", "fast", "high-quality", "dit", "distilled"],
        min_vram_mb=6000,
        recommended_vram_mb=16000,
        default_width=1024,
        default_height=1024,
        default_steps=9,
        size_mb=31327,
        is_featured=True,
        featured_badge="New",
        arch="z-image",
        fast_gen=True,
        default_guidance_scale=0.0,
        min_steps=4,
        max_steps=12,
        precomputed_variants=[
            {
                "key": "bf16_safetensors",
                "precision": "bf16",
                "format": "safetensors",
                "total_size_mb": 31327,
                "file_count": 19,
                "label": "BFloat16 — native precision, recommended",
            },
        ],
    ),
    RemoteModel(
        id="filipstrand/Z-Image-Turbo-mflux-4bit",
        name="Z Image Turbo (MLX 4-bit)",
        description="Pre-quantized 4-bit Z Image Turbo for mflux. Fastest option for 8-16 GB Macs — skips quantization at load time.",
        source=ModelSource.FEATURED,
        author="filipstrand",
        likes=0,
        downloads=0,
        tags=["zimage", "fast", "quantized", "mlx", "apple-silicon"],
        min_vram_mb=4000,
        recommended_vram_mb=8000,
        default_width=1024,
        default_height=1024,
        default_steps=9,
        size_mb=3500,
        is_featured=True,
        featured_badge="8 GB Mac",
        arch="z-image",
        fast_gen=True,
        default_guidance_scale=0.0,
        min_steps=4,
        max_steps=12,
    ),
]


# ── HuggingFace source ───────────────────────────────────────────


class HuggingFaceSource:
    """Search and download models from HuggingFace Hub."""

    def __init__(self):
        self.api = HfApi()

    def search(
        self, query: str, limit: int = 20, sort: str = "downloads"
    ) -> list[RemoteModel]:
        """Search HuggingFace for diffusion models."""
        try:
            models = self.api.list_models(
                search=query,
                pipeline_tag="text-to-image",
                sort=HF_SEARCH_SORT_FIELDS.get(sort, "downloads"),
                limit=limit,
                cardData=True,
            )
            return [self._to_remote_model(m) for m in models]
        except Exception as e:
            logger.error(f"HuggingFace search failed: {e}")
            return []

    def list_popular(self, limit: int = 30) -> list[RemoteModel]:
        """List trending text-to-image models on HuggingFace.

        Uses sort='trendingScore' rather than all-time downloads, which would
        be dominated by fossilized SD 1.5-era repos. Single-file safetensors
        repos are kept (not filtered) because they are the majority of what
        Flopsy's SD/SDXL users care about; the download path handles them via
        single_file=True.
        """
        try:
            models = self.api.list_models(
                pipeline_tag="text-to-image",
                sort="trendingScore",
                limit=limit,
                cardData=True,
            )
            return [self._to_remote_model(m) for m in models]
        except Exception as e:
            logger.error(f"HuggingFace list_popular failed: {e}")
            return []

    def get_model_info(self, model_id: str) -> RemoteModel | None:
        """Get detailed info for a specific HuggingFace model."""
        try:
            info = self.api.model_info(model_id)
            return self._to_remote_model(info)
        except (RepositoryNotFoundError, Exception) as e:
            logger.error(f"Failed to get model info for {model_id}: {e}")
            return None

    def _to_remote_model(self, model) -> RemoteModel:
        """Convert a Hugging Face ModelInfo into Flopsy's remote model shape."""
        tags = list(getattr(model, "tags", []) or [])
        arch = self._infer_arch(model, tags)
        return RemoteModel(
            id=model.id,
            name=model.id.split("/")[-1].replace("-", " ").title(),
            description=self._get_short_description(model),
            source=ModelSource.HUGGINGFACE,
            author=model.id.split("/")[0] if "/" in model.id else "",
            likes=getattr(model, "likes", 0) or 0,
            downloads=getattr(model, "downloads", 0) or 0,
            tags=tags,
            pipeline_type=PipelineType.TEXT2IMG,
            size_mb=self._estimate_size(model),
            arch=arch,
            license=self._extract_license(model, tags),
            trigger_words=[],
            model_type="checkpoint",
            format=self._infer_format(tags),
            base_model=self._extract_base_model(model, tags),
        )

    def _card_value(self, model, key: str):
        cd = getattr(model, "card_data", None)
        return getattr(cd, key, None) if cd is not None else None

    def _extract_license(self, model, tags: list[str]) -> str | None:
        raw = self._card_value(model, "license")
        if raw:
            return raw
        for tag in tags:
            if tag.startswith("license:"):
                return tag.split(":", 1)[1] or None
        return None

    def _extract_base_model(self, model, tags: list[str]) -> str | None:
        raw = self._card_value(model, "base_model")
        if isinstance(raw, list) and raw:
            return raw[0]
        if isinstance(raw, str) and raw:
            return raw
        relation_value = None
        for tag in tags:
            if not tag.startswith("base_model:"):
                continue
            parts = tag.split(":", 2)
            if len(parts) == 2:
                return parts[1]
            if len(parts) == 3 and relation_value is None:
                relation_value = parts[2]
        return relation_value

    def _infer_arch(self, model, tags: list[str]) -> str:
        tokens = " ".join([model.id, *tags]).lower()
        if "z-image" in tokens or "zimage" in tokens or "zimagepipeline" in tokens:
            return "z-image"
        if "flux" in tokens:
            return "flux"
        if "stable-diffusion-3" in tokens or "sd3" in tokens:
            return "sd3"
        if "pony" in tokens:
            return "pony"
        if "illustrious" in tokens:
            return "illustrious"
        if "noob" in tokens:
            return "noob"
        if "stable-diffusion-xl" in tokens or "sdxl" in tokens:
            return "sdxl"
        if "stable-diffusion-2" in tokens or "sd2" in tokens or "sd-2" in tokens:
            return "sd21"
        if "stable-diffusion" in tokens or "sd15" in tokens or "sd-1" in tokens:
            return "sd15"
        return "other"

    def _infer_format(self, tags: list[str]) -> str | None:
        lowered = {t.lower() for t in tags}
        if "gguf" in lowered and "safetensors" in lowered:
            return "multiple"
        if "gguf" in lowered:
            return "gguf"
        for fmt in ("fp8", "bf16", "fp16", "safetensors"):
            if fmt in lowered:
                return fmt
        return None

    def _get_short_description(self, model) -> str:
        """Extract a short description from model card or tags."""
        # HF model cards can be huge; just grab key tags
        tags = list(getattr(model, "tags", []) or [])
        arch_tags = [
            t
            for t in tags
            if t
            in (
                "stable-diffusion",
                "stable-diffusion-xl",
                "sdxl",
                "flux",
                "sd3",
                "z-image",
                "zimage",
                "lora",
                "controlnet",
            )
        ]
        if arch_tags:
            return f"Architecture: {', '.join(arch_tags)}"
        return "Text-to-image diffusion model"

    def _estimate_size(self, model) -> int:
        """Rough size estimate from sibling files. Returns MB."""
        siblings = getattr(model, "siblings", None)
        if not siblings:
            return 0
        total = sum(getattr(s, "size", 0) or 0 for s in siblings)
        return int(total / (1024 * 1024))


# ── Civitai source ───────────────────────────────────────────────


class CivitaiSource:
    """Search and download models from Civitai."""

    BASE_URL = "https://civitai.com/api/v1"

    _CIVITAI_TYPE_MAP = {
        "checkpoint": "checkpoint",
        "lora": "lora",
        "locon": "lora",
        "lycoris": "lora",
        "vae": "vae",
        "controlnet": "controlnet",
    }

    async def search(self, query: str, limit: int = 20) -> list[RemoteModel]:
        """Search Civitai for image generation models."""
        import aiohttp

        try:
            params = {
                "query": query,
                "limit": limit,
                "types": "Checkpoint",
                "sort": "Most Downloaded",
            }
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.BASE_URL}/models", params=params
                ) as resp:
                    if resp.status != 200:
                        logger.error(f"Civitai API returned {resp.status}")
                        return []
                    data = await resp.json()

            # Check for region block
            if "error" in data and "region" in data.get("error", "").lower():
                raise RegionBlockedError(data["error"])

            return self._parse_response(data)
        except RegionBlockedError:
            raise
        except Exception as e:
            logger.error(f"Civitai search failed: {e}")
            return []

    async def list_popular(self, limit: int = 30) -> list[RemoteModel]:
        """List trending image-gen models on Civitai.

        Uses sort='Highest Rated' to avoid the stale all-time-downloads list,
        which is dominated by very old SD 1.5 anime checkpoints. Forces
        nsfw=false to match Flopsy's family-safe default. nsfwLevel is also
        capped because the single nsfw flag under-filters in the current API.
        """
        import aiohttp

        try:
            params = {
                "limit": limit,
                "types": "Checkpoint",
                "sort": "Highest Rated",
                "period": "Month",
                "nsfw": "false",
                "nsfwLevel": "1",
            }
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.BASE_URL}/models", params=params
                ) as resp:
                    if resp.status != 200:
                        logger.error(f"Civitai list_popular returned {resp.status}")
                        return []
                    data = await resp.json()

            if "error" in data and "region" in (data.get("error") or "").lower():
                raise RegionBlockedError(data["error"])

            return self._parse_response(data)
        except RegionBlockedError:
            raise
        except Exception as e:
            logger.error(f"Civitai list_popular failed: {e}")
            return []

    def _parse_response(self, payload: dict) -> list[RemoteModel]:
        """Parse a Civitai /models response into RemoteModel rows.

        Extracted so tests can call it directly without spinning up HTTP.
        """
        results: list[RemoteModel] = []
        for item in payload.get("items", []):
            versions = item.get("modelVersions") or []
            if not versions:
                continue
            primary_version = versions[0]
            files = primary_version.get("files") or []
            primary_file = next(
                (f for f in files if f.get("primary")),
                files[0] if files else {},
            )
            preview = ""
            images = primary_version.get("images") or []
            if images:
                preview = images[0].get("url", "")
            fp = (primary_file.get("metadata") or {}).get("fp")
            type_str = (item.get("type") or "Checkpoint").lower()
            results.append(
                RemoteModel(
                    id=f"civitai:{item['id']}",
                    name=item.get("name", "Unknown"),
                    description=self._clean_description(
                        item.get("description", "") or ""
                    ),
                    source=ModelSource.CIVITAI,
                    author=(item.get("creator") or {}).get("username", ""),
                    likes=(item.get("stats") or {}).get("favoriteCount", 0) or 0,
                    downloads=(item.get("stats") or {}).get("downloadCount", 0) or 0,
                    tags=list(item.get("tags") or []),
                    pipeline_type=PipelineType.TEXT2IMG,
                    size_mb=int((primary_file.get("sizeKB") or 0) / 1024),
                    preview_url=preview,
                    download_url=primary_file.get("downloadUrl", ""),
                    license=item.get("license")
                    if isinstance(item.get("license"), str)
                    else None,
                    trigger_words=list(primary_version.get("trainedWords") or []),
                    model_type=self._CIVITAI_TYPE_MAP.get(type_str, "other"),
                    format=fp,
                    base_model=primary_version.get("baseModel"),
                )
            )
        return results

    def _clean_description(self, html: str) -> str:
        """Strip HTML tags from Civitai descriptions."""
        import re

        clean = re.sub(r"<[^>]+>", "", html)
        clean = clean.strip()
        if len(clean) > 200:
            clean = clean[:197] + "..."
        return clean


# ── Download manager ─────────────────────────────────────────────


class DownloadManager:
    """Manages model downloads with progress tracking and cancellation."""

    def __init__(self, models_dir: str | Path | None = None):
        if models_dir is None:
            # Default: ~/.flopsy/models
            models_dir = Path.home() / ".flopsy" / "models"
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.active_downloads: dict[str, DownloadTask] = {}
        self._hf = HuggingFaceSource()
        self._civitai = CivitaiSource()
        self._progress_callbacks: list[Callable] = []

    def on_progress(self, callback: Callable[[DownloadTask], None]):
        """Register a progress callback."""
        self._progress_callbacks.append(callback)

    def _notify(self, task: DownloadTask):
        for cb in self._progress_callbacks:
            try:
                cb(task)
            except Exception:
                pass

    # ── Local model classification ───────────────────────────────

    _CLASS_NAME_TO_ARCH = {
        "StableDiffusionPipeline": "sd15",
        "StableDiffusionXLPipeline": "sdxl",
        "StableDiffusion3Pipeline": "sd3",
        "FluxPipeline": "flux",
        "ZImagePipeline": "z-image",
    }

    def _infer_arch_from_model_index(self, model_dir: Path) -> str:
        """Read model_index.json and map _class_name → arch enum."""
        name_lc = model_dir.name.lower()
        idx = model_dir / "model_index.json"
        nested_idx = model_dir / "diffusers" / "model_index.json"
        if not idx.exists() and nested_idx.exists():
            idx = nested_idx
        if not idx.exists():
            # No pipeline manifest — fall back to name heuristics so mflux-only
            # layouts (e.g. filipstrand--Z-Image-Turbo-mflux-4bit) still get
            # tagged correctly instead of collapsing to "other".
            if "z-image" in name_lc or "z_image" in name_lc or "zimage" in name_lc:
                return "z-image"
            if "flux" in name_lc:
                return "flux"
            return "other"
        try:
            data = json.loads(idx.read_text())
        except (OSError, json.JSONDecodeError):
            return "other"
        cls = data.get("_class_name", "")
        # Heuristic for SDXL fine-tunes — directory name often signals the family
        base = self._CLASS_NAME_TO_ARCH.get(cls, "other")
        if base == "sdxl":
            if "pony" in name_lc:
                return "pony"
            if "illustrious" in name_lc:
                return "illustrious"
            if "noob" in name_lc:
                return "noob"
        if base == "other" and ("z-image" in name_lc or "z_image" in name_lc):
            return "z-image"
        return base

    def _infer_model_type(
        self,
        entry: Path,
        has_model_index: bool,
        has_safetensors: bool,
    ) -> str:
        """Classify a local entry into checkpoint / lora / vae / controlnet / other.

        Takes pre-computed flags so the caller's single directory walk can be
        reused instead of re-globbing.
        """
        if entry.is_dir():
            if has_model_index:
                return "checkpoint"
            # Lone VAE / ControlNet folders
            name = entry.name.lower()
            if "vae" in name:
                return "vae"
            if "controlnet" in name or "control_net" in name:
                return "controlnet"
            # Pipeline-shaped dir with component subfolders but no model_index.json
            # (e.g. mflux-quantized Z-Image Turbo) is still a checkpoint.
            if (entry / "transformer").is_dir() or (entry / "unet").is_dir():
                return "checkpoint"
            if has_safetensors:
                return "lora"
            return "other"
        # Single-file at root
        name = entry.name.lower()
        if name.endswith(".safetensors"):
            if "lora" in name:
                return "lora"
            if "vae" in name:
                return "vae"
            if "controlnet" in name:
                return "controlnet"
            return "checkpoint"
        return "other"

    def _infer_format(self, entry: Path, weight_filenames: list[str]) -> str | None:
        """Best-effort hint string from weight filenames present on disk.

        Takes a pre-collected list of weight filenames so the caller's single
        walk can be reused.
        """
        if entry.is_dir() and (entry / "diffusers" / "model_index.json").exists():
            return "diffusers"
        for n in weight_filenames:
            if ".gguf" in n:
                m = re.search(r"(q\d+_\d+|q\d+|nf4|fp8|bf16|fp16|fp32)", n)
                return f"gguf-{m.group(1)}" if m else "gguf"
            if "fp8" in n:
                return "fp8"
            if "nf4" in n:
                return "nf4"
            if "bf16" in n:
                return "bf16"
            if ".fp16." in n:
                return "fp16"
        # Diffusers folder with no fp16 marker → assume fp32
        if entry.is_dir() and any(n.endswith(".safetensors") for n in weight_filenames):
            return "fp32"
        return None

    def get_local_models(self, current_loaded_id: str | None = None) -> list[dict]:
        """List all downloaded models with rich metadata.

        Walks each entry exactly once: a single rglob collects sizes plus the
        weight filenames, and the inference helpers reuse that data instead of
        re-walking for arch/type/format.

        Args:
            current_loaded_id: model id currently held by InferenceEngine, used
                to populate the per-row `is_loaded` flag.
        """
        from flopsy import library_state

        last_used = library_state.read_last_used()
        # Sibling directories inside ~/.flopsy/models/ that are tool caches,
        # not actual models — skip them so they don't show up as LoRAs.
        SKIP_DIRS = {"coreml", "face_restore", "upscalers", "gguf"}
        models: list[dict] = []
        if not self.models_dir.exists():
            return models

        for entry in self.models_dir.iterdir():
            if entry.name in SKIP_DIRS:
                continue
            # Diffusers folder
            if entry.is_dir():
                total_size = 0
                weight_filenames: list[str] = []
                has_safetensors_top = False
                for f in entry.rglob("*"):
                    if not f.is_file():
                        continue
                    total_size += f.stat().st_size
                    name_lower = f.name.lower()
                    if name_lower.endswith((".safetensors", ".bin", ".gguf")):
                        weight_filenames.append(name_lower)
                    if f.parent == entry and name_lower.endswith(".safetensors"):
                        has_safetensors_top = True

                has_model_index = (entry / "model_index.json").exists() or (
                    entry / "diffusers" / "model_index.json"
                ).exists()
                has_config = (entry / "config.json").exists()
                # Nested-only layouts (e.g. mflux-quantized Z-Image Turbo) have
                # no model_index.json and no top-level safetensors — all weights
                # live under component subdirs. Accept them if the rglob picked
                # up at least one weight file.
                has_nested_weights = bool(weight_filenames)
                if not (
                    has_model_index
                    or has_config
                    or has_safetensors_top
                    or has_nested_weights
                ):
                    continue

                model_id = entry.name
                models.append(
                    {
                        "id": model_id,
                        "path": str(entry),
                        "size_mb": int(total_size / (1024 * 1024)),
                        "arch": self._infer_arch_from_model_index(entry),
                        "model_type": self._infer_model_type(
                            entry,
                            has_model_index,
                            bool(weight_filenames),
                        ),
                        "format": self._infer_format(entry, weight_filenames),
                        "is_loaded": model_id == current_loaded_id,
                        "last_used_at": last_used.get(model_id),
                    }
                )
                continue
            # Single-file checkpoint/lora at the models_dir root
            if entry.is_file() and entry.suffix == ".safetensors":
                size = entry.stat().st_size
                model_id = entry.stem
                models.append(
                    {
                        "id": model_id,
                        "path": str(entry),
                        "size_mb": int(size / (1024 * 1024)),
                        "arch": "other",
                        "model_type": self._infer_model_type(entry, False, True),
                        "format": self._infer_format(entry, [entry.name.lower()]),
                        "is_loaded": model_id == current_loaded_id,
                        "last_used_at": last_used.get(model_id),
                    }
                )
        return models

    def is_downloaded(self, model_id: str) -> bool:
        """Check if a model is fully downloaded locally (has actual model files)."""
        model_path = self.models_dir / safe_model_name(model_id)
        if not model_path.exists():
            return False
        # Must have actual model files, not just cache/metadata
        has_pipeline = (model_path / "model_index.json").exists()
        has_safetensors = any(model_path.glob("*.safetensors"))
        has_nested_model = any(model_path.rglob("*.safetensors")) or any(
            model_path.rglob("*.bin")
        )
        return has_pipeline or has_safetensors or has_nested_model

    def get_model_path(self, model_id: str) -> Path | None:
        """Get the local path for a downloaded model."""
        model_path = self.models_dir / safe_model_name(model_id)
        if model_path.exists():
            return model_path
        return None

    def disk_usage(self) -> dict:
        """Get total disk usage of downloaded models."""
        total = 0
        count = 0
        for entry in self.models_dir.iterdir():
            if entry.is_dir():
                size = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
                total += size
                count += 1
        free = shutil.disk_usage(self.models_dir).free
        return {
            "models_count": count,
            "total_mb": int(total / (1024 * 1024)),
            "free_disk_mb": int(free / (1024 * 1024)),
        }

    def _classify_weight_file(self, filename: str) -> tuple[str, str] | None:
        """Classify a weight file into (precision, format). Returns None if not a weight file."""
        if "non_ema" in filename or "openvino" in filename:
            return None
        lower = filename.lower()
        if lower.endswith(".gguf"):
            match = re.search(r"(q\d+_\w+|q\d+|nf4|fp8|bf16|fp16|fp32)", lower)
            precision = match.group(1) if match else "mixed"
            return (precision, "gguf")
        if "bf16" in lower:
            return ("bf16", "safetensors")
        if "fp8" in lower:
            return ("fp8", "safetensors")
        if filename.endswith(".fp16.safetensors"):
            return ("fp16", "safetensors")
        if filename.endswith(".safetensors"):
            return ("fp32", "safetensors")
        if filename.endswith(".fp16.bin"):
            return ("fp16", "bin")
        if filename.endswith(".bin"):
            return ("fp32", "bin")
        return None

    def _get_repo_file_index(
        self, model_id: str
    ) -> tuple[list[dict], dict[str, list[dict]]]:
        """Fetch and classify repo files into config files and weight files grouped by dir.

        Returns: (config_files, weight_files_by_dir)
        """
        ignore_exts = {
            ".md",
            ".png",
            ".jpg",
            ".jpeg",
            ".gif",
            ".ckpt",
            ".yaml",
            ".pdf",
            ".onnx",
            ".onnx_data",  # ONNX exports — Flopsy uses PyTorch
            ".msgpack",  # Flax/JAX weights
        }
        ignore_names = {".gitattributes", "README.md"}

        info = self._hf.api.model_info(model_id, files_metadata=True)

        config_files: list[dict] = []
        weights_by_dir: dict[str, list[dict]] = {}

        for sibling in getattr(info, "siblings", []):
            name = sibling.rfilename
            if name in ignore_names:
                continue
            if any(name.endswith(ext) for ext in ignore_exts):
                continue
            size = getattr(sibling, "size", 0) or 0

            # Skip root-level single-file checkpoints
            if "/" not in name and (
                name.endswith(".safetensors") or name.endswith(".bin")
            ):
                continue
            # Skip non-ema and openvino variants
            if "non_ema" in name or "openvino" in name:
                continue

            # Classify weight files
            variant = self._classify_weight_file(name)
            if variant is None:
                # Not a weight file — treat as config/metadata (json, txt, etc.)
                config_files.append({"filename": name, "size": size})
                continue

            dir_name = name.rsplit("/", 1)[0] if "/" in name else ""
            precision, fmt = variant
            weights_by_dir.setdefault(dir_name, []).append(
                {
                    "filename": name,
                    "size": size,
                    "precision": precision,
                    "format": fmt,
                }
            )

        return config_files, weights_by_dir

    def _get_nested_diffusers_files(self, model_id: str) -> list[dict]:
        """Return files for repos that expose a loadable pipeline under diffusers/."""
        info = self._hf.api.model_info(model_id, files_metadata=True)
        files: list[dict] = []
        has_model_index = False
        has_weights = False

        for sibling in getattr(info, "siblings", []):
            name = sibling.rfilename
            if not name.startswith("diffusers/"):
                continue
            if name == "diffusers/model_index.json":
                has_model_index = True
            if name.endswith((".safetensors", ".bin")):
                has_weights = True
            files.append({"filename": name, "size": getattr(sibling, "size", 0) or 0})

        return files if has_model_index and has_weights else []

    def list_variants(self, model_id: str) -> list[dict]:
        """List available download variants with total sizes.

        Groups weight files by (precision, format), only returns variants
        where every component directory has a matching file.
        """
        # Check for pre-computed variants on featured models
        for fm in FEATURED_MODELS:
            if fm.id == model_id and fm.precomputed_variants:
                return fm.precomputed_variants

        nested_diffusers = self._get_nested_diffusers_files(model_id)
        if nested_diffusers:
            total_size = sum(f["size"] for f in nested_diffusers)
            return [
                {
                    "key": "diffusers",
                    "precision": "mixed",
                    "format": "diffusers",
                    "total_size_mb": int(total_size / (1024 * 1024)),
                    "file_count": len(nested_diffusers),
                    "label": "Diffusers pipeline — recommended for Flopsy",
                }
            ]

        config_files, weights_by_dir = self._get_repo_file_index(model_id)
        if not weights_by_dir:
            return []

        config_size = sum(f["size"] for f in config_files)

        # Prefer safetensors; only include bin if safetensors isn't available
        possible = [
            ("fp16", "safetensors"),
            ("fp32", "safetensors"),
        ]

        # Check if any safetensors variants are complete
        has_safetensors = False
        for precision, fmt in possible:
            complete = all(
                any(f["precision"] == precision and f["format"] == fmt for f in files)
                for files in weights_by_dir.values()
            )
            if complete:
                has_safetensors = True
                break

        if not has_safetensors:
            possible.extend(
                [
                    ("fp16", "bin"),
                    ("fp32", "bin"),
                ]
            )

        variants = []
        for precision, fmt in possible:
            total_size = config_size
            file_count = len(config_files)
            complete = True

            for _dir, files in weights_by_dir.items():
                matching = [
                    f
                    for f in files
                    if f["precision"] == precision and f["format"] == fmt
                ]
                if not matching:
                    complete = False
                    break
                total_size += sum(f["size"] for f in matching)
                file_count += len(matching)

            if complete:
                if precision == "fp16":
                    label = "Half precision — smaller, faster, recommended for GPU"
                else:
                    label = "Full precision — larger, only needed for training"

                variants.append(
                    {
                        "key": f"{precision}_{fmt}",
                        "precision": precision,
                        "format": fmt,
                        "total_size_mb": int(total_size / (1024 * 1024)),
                        "file_count": file_count,
                        "label": label,
                    }
                )

        return variants

    def _list_repo_files(
        self, model_id: str, variant: str = "fp16_safetensors"
    ) -> list[dict]:
        """Get file list for a specific variant (precision_format key)."""
        if variant == "diffusers":
            files = self._get_nested_diffusers_files(model_id)
            if files:
                return files
            raise ValueError(f"{model_id} does not expose a nested Diffusers pipeline")

        config_files, weights_by_dir = self._get_repo_file_index(model_id)

        if not weights_by_dir:
            raise ValueError(
                f"{model_id} has no loadable pipeline weights — it's a single-file "
                f"checkpoint (ComfyUI/LoRA) repo that Flopsy can't use as a base model."
            )

        parts = variant.split("_", 1)
        target_precision = parts[0]
        target_format = parts[1] if len(parts) > 1 else "safetensors"

        selected = list(config_files)
        for _dir, files in weights_by_dir.items():
            # Try exact match first
            matching = [
                f
                for f in files
                if f["precision"] == target_precision and f["format"] == target_format
            ]
            if not matching:
                # Fallback: same format any precision, or same precision any format
                matching = [f for f in files if f["format"] == target_format]
            if not matching:
                matching = [f for f in files if f["precision"] == target_precision]
            if not matching:
                matching = files  # last resort: pick anything
            selected.extend(
                {"filename": f["filename"], "size": f["size"]} for f in matching
            )

        return selected

    async def download_hf_model(
        self, model_id: str, model_name: str = "", variant: str = "fp16_safetensors"
    ) -> DownloadTask:
        """Download a HuggingFace model file-by-file with progress tracking."""
        task = DownloadTask(
            model_id=model_id,
            model_name=model_name or model_id,
            source=ModelSource.HUGGINGFACE,
            status=DownloadStatus.DOWNLOADING,
            started_at=time.time(),
        )
        self.active_downloads[model_id] = task
        self._notify(task)

        dest = self.models_dir / safe_model_name(model_id)
        loop = asyncio.get_running_loop()

        try:
            # Get file list for selected variant (blocking call)
            repo_files = await loop.run_in_executor(
                None,
                self._list_repo_files,
                model_id,
                variant,
            )

            total_bytes = sum(f["size"] for f in repo_files)
            task.total_mb = total_bytes / (1024 * 1024)
            task.files = [
                FileProgress(
                    filename=f["filename"],
                    size_mb=round(f["size"] / (1024 * 1024), 1),
                )
                for f in repo_files
            ]
            downloaded_bytes = 0

            # Download each file individually for progress tracking
            for i, file_info in enumerate(repo_files):
                if task._cancel:
                    task.status = DownloadStatus.CANCELLED
                    self._notify(task)
                    return task

                filename = file_info["filename"]
                file_size = file_info["size"]
                task.current_file = filename
                task.files[i].status = "downloading"
                self._notify(task)

                await loop.run_in_executor(
                    None,
                    lambda fn=filename: hf_hub_download(
                        repo_id=model_id,
                        filename=fn,
                        local_dir=str(dest),
                    ),
                )

                task.files[i].status = "completed"
                downloaded_bytes += file_size
                task.downloaded_mb = downloaded_bytes / (1024 * 1024)
                if total_bytes > 0:
                    task.progress = downloaded_bytes / total_bytes
                elapsed = time.time() - task.started_at
                if elapsed > 0:
                    task.speed_mbps = task.downloaded_mb / elapsed
                self._notify(task)

            task.status = DownloadStatus.COMPLETED
            task.progress = 1.0
            task.completed_at = time.time()
        except Exception as e:
            task.status = DownloadStatus.FAILED
            task.error = str(e)
            logger.error(f"Download failed for {model_id}: {e}")
            # Clean up partial download
            if dest.exists() and not self.is_downloaded(model_id):
                shutil.rmtree(dest, ignore_errors=True)
                logger.info(f"Cleaned up partial download: {dest}")
        finally:
            self._notify(task)

        return task

    async def download_civitai_model(
        self, model_id: str, download_url: str, model_name: str = ""
    ) -> DownloadTask:
        """Download a Civitai model from its direct URL."""
        import aiohttp

        task = DownloadTask(
            model_id=model_id,
            model_name=model_name or model_id,
            source=ModelSource.CIVITAI,
            status=DownloadStatus.DOWNLOADING,
            started_at=time.time(),
        )
        self.active_downloads[model_id] = task
        self._notify(task)

        dest = self.models_dir / safe_model_name(model_id)
        dest.mkdir(parents=True, exist_ok=True)

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(download_url) as resp:
                    if resp.status != 200:
                        raise Exception(f"Civitai returned HTTP {resp.status}")

                    total = int(resp.headers.get("content-length", 0))
                    task.total_mb = total / (1024 * 1024)

                    # Determine filename
                    filename = "model.safetensors"
                    cd = resp.headers.get("content-disposition", "")
                    if "filename=" in cd:
                        filename = cd.split("filename=")[-1].strip('"')

                    filepath = dest / filename
                    downloaded = 0
                    start_time = time.time()

                    with open(filepath, "wb") as f:
                        async for chunk in resp.content.iter_chunked(1024 * 1024):
                            if task._cancel:
                                task.status = DownloadStatus.CANCELLED
                                self._notify(task)
                                return task
                            f.write(chunk)
                            downloaded += len(chunk)
                            task.downloaded_mb = downloaded / (1024 * 1024)
                            if total > 0:
                                task.progress = downloaded / total
                            elapsed = time.time() - start_time
                            if elapsed > 0:
                                task.speed_mbps = (downloaded / (1024 * 1024)) / elapsed
                            self._notify(task)

            task.status = DownloadStatus.COMPLETED
            task.progress = 1.0
            task.completed_at = time.time()
        except Exception as e:
            task.status = DownloadStatus.FAILED
            task.error = str(e)
            logger.error(f"Civitai download failed for {model_id}: {e}")
        finally:
            self._notify(task)

        return task

    def cancel_download(self, model_id: str) -> bool:
        """Cancel an in-progress download."""
        task = self.active_downloads.get(model_id)
        if task and task.status == DownloadStatus.DOWNLOADING:
            task._cancel = True
            return True
        return False

    def model_disk_usage(self, model_id: str) -> dict:
        """Get disk usage for a specific model (flopsy dir + HF cache)."""
        safe_name = safe_model_name(model_id)
        flopsy_path = self.models_dir / safe_name
        hf_cache_path = (
            Path.home() / ".cache" / "huggingface" / "hub" / f"models--{safe_name}"
        )

        def dir_size_mb(path: Path) -> float:
            if not path.exists():
                return 0.0
            total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
            return round(total / (1024 * 1024), 1)

        flopsy_mb = dir_size_mb(flopsy_path)
        hf_cache_mb = dir_size_mb(hf_cache_path)

        return {
            "model_id": model_id,
            "flopsy_mb": flopsy_mb,
            "hf_cache_mb": hf_cache_mb,
            "total_mb": round(flopsy_mb + hf_cache_mb, 1),
        }

    def delete_model(self, model_id: str) -> bool:
        """Delete a downloaded model from disk (flopsy dir + HF cache)."""
        deleted = False
        model_path = self.models_dir / safe_model_name(model_id)
        if model_path.exists():
            shutil.rmtree(model_path)
            logger.info(f"Deleted model from flopsy: {model_id}")
            deleted = True

        # Also clean HF cache
        safe_name = safe_model_name(model_id)
        hf_cache_path = (
            Path.home() / ".cache" / "huggingface" / "hub" / f"models--{safe_name}"
        )
        if hf_cache_path.exists():
            shutil.rmtree(hf_cache_path)
            logger.info(f"Deleted HF cache for: {model_id}")
            deleted = True

        return deleted

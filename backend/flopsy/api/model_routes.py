"""Model discovery, download, local-library, preview, and model-card routes."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import aiohttp
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from flopsy.api.deps import get_services
from flopsy.app_services import AppServices
from flopsy.background_tasks import spawn_background as _spawn_background
from flopsy.hardware import SystemProfile
from flopsy.library import atomic_write_json
from flopsy.sources import DownloadManager, DownloadStatus, FEATURED_MODELS, RemoteModel
from flopsy.utils import safe_model_name

logger = logging.getLogger("flopsy")
router = APIRouter()

HuggingFaceSearchSort = Literal["trending", "downloads", "likes"]


class RemoteModelResponse(BaseModel):
    id: str
    name: str
    description: str
    source: str
    author: str
    likes: int
    downloads: int
    tags: list[str]
    min_vram_mb: int
    recommended_vram_mb: int
    default_width: int
    default_height: int
    default_steps: int
    size_mb: int
    is_local: bool
    is_featured: bool
    featured_badge: str
    preview_url: str
    download_url: str
    compatibility: str
    arch: str = "sd"
    fast_gen: bool = False
    default_guidance_scale: float = 7.5
    min_steps: int = 1
    max_steps: int = 150
    license: str | None = None
    trigger_words: list[str] = Field(default_factory=list)
    model_type: str = "checkpoint"
    format: str | None = None
    base_model: str | None = None


class DiscoverResponse(BaseModel):
    models: list[RemoteModelResponse]
    sources_status: dict[str, str]


class FileProgressResponse(BaseModel):
    filename: str
    size_mb: float
    status: str


class DownloadTaskResponse(BaseModel):
    model_id: str
    model_name: str
    source: str
    status: str
    progress: float
    downloaded_mb: float
    total_mb: float
    speed_mbps: float
    error: str
    current_file: str
    files: list[FileProgressResponse]


class DiskUsageResponse(BaseModel):
    models_count: int
    total_mb: int
    free_disk_mb: int


class LocalModelInfo(BaseModel):
    id: str
    path: str
    size_mb: int
    arch: str
    model_type: str
    format: str | None
    is_loaded: bool
    last_used_at: float | None


class VariantResponse(BaseModel):
    key: str
    precision: str
    format: str
    total_size_mb: int
    file_count: int
    label: str
    is_recommended: bool
    compatibility: str


class ReadmeResponse(BaseModel):
    readme: str | None
    source: str
    cached: bool


class ExampleImage(BaseModel):
    url: str
    thumbnail_url: str | None = None


class ExamplesResponse(BaseModel):
    images: list[ExampleImage]


def model_to_response(
    m: RemoteModel,
    *,
    download_mgr: DownloadManager | None,
    hw_profile: SystemProfile | None,
) -> RemoteModelResponse:
    """Convert a RemoteModel to API response, adding compatibility + local status."""
    is_local = bool(download_mgr and download_mgr.is_downloaded(m.id))

    compat = "unknown"
    if m.min_vram_mb > 0 and hw_profile:
        avail = hw_profile.best_vram_mb
        if avail >= m.recommended_vram_mb * 2:
            compat = "full"
        elif avail >= m.recommended_vram_mb:
            compat = "compatible"
        elif avail >= m.min_vram_mb:
            compat = "tight"
        elif avail > 0:
            compat = "incompatible"

    return RemoteModelResponse(
        id=m.id,
        name=m.name,
        description=m.description,
        source=m.source.value,
        author=m.author,
        likes=m.likes,
        downloads=m.downloads,
        tags=m.tags,
        min_vram_mb=m.min_vram_mb,
        recommended_vram_mb=m.recommended_vram_mb,
        default_width=m.default_width,
        default_height=m.default_height,
        default_steps=m.default_steps,
        size_mb=m.size_mb,
        is_local=is_local,
        is_featured=m.is_featured,
        featured_badge=m.featured_badge,
        preview_url=m.preview_url,
        download_url=m.download_url,
        compatibility=compat,
        arch=m.arch,
        fast_gen=m.fast_gen,
        default_guidance_scale=m.default_guidance_scale,
        min_steps=m.min_steps,
        max_steps=m.max_steps,
        license=m.license,
        trigger_words=list(m.trigger_words),
        model_type=m.model_type,
        format=m.format,
        base_model=m.base_model,
    )


def _model_to_response(m: RemoteModel, services: AppServices) -> RemoteModelResponse:
    return model_to_response(
        m,
        download_mgr=services.download_mgr,
        hw_profile=services.hw_profile,
    )


@router.get("/api/sources/featured", response_model=list[RemoteModelResponse])
async def get_featured_models(services: AppServices = Depends(get_services)):
    """Return curated featured models with compatibility info."""
    return [_model_to_response(m, services) for m in FEATURED_MODELS]


@router.get("/api/sources/search/hf", response_model=list[RemoteModelResponse])
async def search_huggingface(
    q: str,
    limit: int = 20,
    sort: HuggingFaceSearchSort = "downloads",
    services: AppServices = Depends(get_services),
):
    """Search HuggingFace Hub for text-to-image models."""
    loop = asyncio.get_running_loop()
    results = await loop.run_in_executor(None, services.hf_source.search, q, limit, sort)
    return [_model_to_response(m, services) for m in results]


@router.get("/api/sources/search/civitai", response_model=list[RemoteModelResponse])
async def search_civitai(
    q: str,
    limit: int = 20,
    services: AppServices = Depends(get_services),
):
    """Search Civitai for image generation models."""
    from flopsy.sources import RegionBlockedError

    try:
        results = await services.civitai_source.search(q, limit=limit)
    except RegionBlockedError as e:
        raise HTTPException(451, str(e))
    return [_model_to_response(m, services) for m in results]


_discover_cache: dict[tuple, tuple[DiscoverResponse, float]] = {}
_DISCOVER_TTL_SECONDS = 60 * 60


@router.get("/api/sources/discover", response_model=DiscoverResponse)
async def get_discover_models(services: AppServices = Depends(get_services)):
    """Merged Featured + popular HF + popular Civitai, deduped + cached 1h."""
    cache_key: tuple = ()
    cached = _discover_cache.get(cache_key)
    if cached and (time.time() - cached[1] < _DISCOVER_TTL_SECONDS):
        return cached[0]

    sources_status: dict[str, str] = {}
    loop = asyncio.get_running_loop()
    hf_result, civ_result = await asyncio.gather(
        loop.run_in_executor(None, services.hf_source.list_popular, 30),
        services.civitai_source.list_popular(limit=30),
        return_exceptions=True,
    )

    hf_models: list = []
    if isinstance(hf_result, BaseException):
        logger.warning("HF list_popular failed: %s", hf_result)
        sources_status["huggingface"] = f"error: {hf_result}"
    else:
        hf_models = hf_result
        sources_status["huggingface"] = "ok"

    civ_models: list = []
    if isinstance(civ_result, BaseException):
        logger.warning("Civitai list_popular failed: %s", civ_result)
        sources_status["civitai"] = f"error: {civ_result}"
    else:
        civ_models = civ_result
        sources_status["civitai"] = "ok"

    trending_ids = {m.id for m in hf_models} | {m.id for m in civ_models}
    featured_filtered = []
    for f in FEATURED_MODELS:
        deprecated_by = getattr(f, "deprecated_if_trending", None) or []
        if any(d in trending_ids for d in deprecated_by):
            continue
        featured_filtered.append(f)

    merged: list = []
    seen: set[str] = set()
    for m in hf_models + civ_models + featured_filtered:
        if m.id in seen:
            continue
        seen.add(m.id)
        merged.append(m)

    response = DiscoverResponse(
        models=[_model_to_response(m, services) for m in merged],
        sources_status=sources_status,
    )
    _discover_cache[cache_key] = (response, time.time())
    return response


@router.get("/api/sources/variants", response_model=list[VariantResponse])
async def get_variants(model_id: str, services: AppServices = Depends(get_services)):
    """List available download variants for a HuggingFace model."""
    loop = asyncio.get_running_loop()
    variants = await loop.run_in_executor(None, services.download_mgr.list_variants, model_id)
    free_disk = services.download_mgr.disk_usage()["free_disk_mb"]

    results = []
    for v in variants:
        size = v["total_size_mb"]
        is_rec = v["key"] in {"fp16_safetensors", "diffusers"}

        if size > free_disk:
            compat = "no_space"
        elif is_rec:
            compat = "recommended"
        else:
            compat = "compatible"

        results.append(VariantResponse(
            key=v["key"],
            precision=v["precision"],
            format=v["format"],
            total_size_mb=size,
            file_count=v["file_count"],
            label=v["label"],
            is_recommended=is_rec,
            compatibility=compat,
        ))

    return results


@router.post("/api/downloads/start")
async def start_download(
    model_id: str,
    source: str = "huggingface",
    model_name: str = "",
    download_url: str = "",
    variant: str = "fp16_safetensors",
    services: AppServices = Depends(get_services),
):
    """Start downloading a model."""
    if model_id in services.download_mgr.active_downloads:
        existing = services.download_mgr.active_downloads[model_id]
        if existing.status == DownloadStatus.DOWNLOADING:
            raise HTTPException(400, "Download already in progress")

    if source == "civitai" and download_url:
        _spawn_background(
            services.download_mgr.download_civitai_model(model_id, download_url, model_name),
            name=f"download-civitai:{model_id}",
        )
    else:
        _spawn_background(
            services.download_mgr.download_hf_model(model_id, model_name, variant),
            name=f"download-hf:{model_id}",
        )

    return {"status": "started", "model_id": model_id}


@router.get("/api/downloads", response_model=list[DownloadTaskResponse])
async def list_downloads(services: AppServices = Depends(get_services)):
    """List all active/recent downloads."""
    return [
        DownloadTaskResponse(
            model_id=t.model_id,
            model_name=t.model_name,
            source=t.source.value,
            status=t.status.value,
            progress=t.progress,
            downloaded_mb=round(t.downloaded_mb, 1),
            total_mb=round(t.total_mb, 1),
            speed_mbps=round(t.speed_mbps, 2),
            error=t.error,
            current_file=t.current_file,
            files=[
                FileProgressResponse(
                    filename=f.filename,
                    size_mb=f.size_mb,
                    status=f.status,
                )
                for f in t.files
            ],
        )
        for t in services.download_mgr.active_downloads.values()
    ]


@router.post("/api/downloads/cancel")
async def cancel_download(
    model_id: str,
    services: AppServices = Depends(get_services),
):
    """Cancel an in-progress download."""
    if services.download_mgr.cancel_download(model_id):
        return {"status": "cancelled", "model_id": model_id}
    raise HTTPException(404, "No active download for this model")


@router.get("/api/downloads/disk", response_model=DiskUsageResponse)
async def get_disk_usage(services: AppServices = Depends(get_services)):
    """Get disk usage info for downloaded models."""
    return DiskUsageResponse(**services.download_mgr.disk_usage())


@router.get("/api/models/local", response_model=list[LocalModelInfo])
async def list_local_models(services: AppServices = Depends(get_services)):
    """List all locally downloaded models with rich metadata."""
    current = services.engine.current_model_id if services.engine else None
    if current:
        current = safe_model_name(current)
    return services.download_mgr.get_local_models(current_loaded_id=current)


@router.get("/api/models/local/usage")
async def get_model_usage(
    model_id: str,
    services: AppServices = Depends(get_services),
):
    """Get disk usage for a specific model."""
    return services.download_mgr.model_disk_usage(model_id)


@router.delete("/api/models/local")
async def delete_local_model(
    model_id: str,
    services: AppServices = Depends(get_services),
):
    """Delete a downloaded model."""
    if services.engine and services.engine.current_model_id == model_id:
        services.engine.unload()
    if services.download_mgr.delete_model(model_id):
        return {"status": "deleted", "model_id": model_id}
    raise HTTPException(404, "Model not found locally")


PREVIEW_CACHE_DIR = Path.home() / ".flopsy" / "cache" / "previews"
PREVIEW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
README_CACHE_DIR = Path.home() / ".flopsy" / "cache" / "readmes"
README_CACHE_DIR.mkdir(parents=True, exist_ok=True)
README_CACHE_TTL_SECONDS = 7 * 86400

EXAMPLES_CACHE_DIR = Path.home() / ".flopsy" / "cache" / "example_urls"
EXAMPLES_CACHE_DIR.mkdir(parents=True, exist_ok=True)
EXAMPLES_CACHE_TTL_SECONDS = 7 * 86400
EXAMPLES_LIMIT = 6
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")

_featured_by_id = {m.id: m for m in FEATURED_MODELS}

_PREVIEW_ALLOWED_DOMAINS = {
    "huggingface.co",
    "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs.huggingface.co",
    "image.civitai.com",
    "cdn.civitai.com",
}
_PREVIEW_MAX_BYTES = 2 * 1024 * 1024
_PREVIEW_TIMEOUT = aiohttp.ClientTimeout(total=5)
_preview_semaphore = asyncio.Semaphore(3)


def _is_allowed_preview_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in _PREVIEW_ALLOWED_DOMAINS


@router.get("/api/models/preview")
async def get_model_preview(model_id: str):
    """Return preview image for a model. Caches locally after first fetch."""
    safe = safe_model_name(model_id)
    for ext in ("jpg", "png"):
        cached = PREVIEW_CACHE_DIR / f"{safe}.{ext}"
        if cached.exists():
            return FileResponse(cached, media_type="image/jpeg")

    fm = _featured_by_id.get(model_id)
    preview_url = fm.preview_url if fm else ""

    if not preview_url:
        raise HTTPException(404, "No preview available")

    if not _is_allowed_preview_url(preview_url):
        logger.warning("Preview URL blocked by allowlist: %s", preview_url)
        raise HTTPException(403, "Preview URL not allowed")

    try:
        async with _preview_semaphore:
            async with aiohttp.ClientSession(timeout=_PREVIEW_TIMEOUT) as session:
                async with session.get(preview_url) as resp:
                    if resp.status != 200:
                        logger.warning("Preview fetch failed for %s: HTTP %s", model_id, resp.status)
                        raise HTTPException(502, "Failed to fetch preview")

                    content_length = resp.content_length or 0
                    if content_length > _PREVIEW_MAX_BYTES:
                        raise HTTPException(502, "Preview image too large")

                    data = await resp.content.read(_PREVIEW_MAX_BYTES + 1)
                    if len(data) > _PREVIEW_MAX_BYTES:
                        raise HTTPException(502, "Preview image too large")

                    content_type = resp.headers.get("content-type", "image/jpeg")
                    ext = ".jpg" if "jpeg" in content_type else ".png" if "png" in content_type else ".jpg"
                    cache_path = PREVIEW_CACHE_DIR / f"{safe}{ext}"
                    cache_path.write_bytes(data)

                    return Response(content=data, media_type=content_type)
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Preview fetch error for %s: %s", model_id, e)
        raise HTTPException(502, "Failed to fetch preview")


_README_HTTP_MAX_BYTES = 1 * 1024 * 1024
_README_HTTP_TIMEOUT = aiohttp.ClientTimeout(total=10)
_readme_http_semaphore = asyncio.Semaphore(3)


def _readme_cache_paths(model_id: str, source: str) -> tuple[Path, Path]:
    safe = f"{safe_model_name(model_id)}__{source}"
    return README_CACHE_DIR / f"{safe}.md", README_CACHE_DIR / f"{safe}.meta.json"


def _read_cached_readme(model_id: str, source: str) -> tuple[str, dict] | None:
    md_path, meta_path = _readme_cache_paths(model_id, source)
    if not md_path.exists() or not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if (time.time() - float(meta.get("fetched_at", 0))) > README_CACHE_TTL_SECONDS:
        return None
    try:
        return md_path.read_text(), meta
    except OSError:
        return None


def _strip_model_card_front_matter(markdown: str) -> str:
    """Remove Hugging Face model-card YAML front matter from rendered README text."""
    if not markdown.startswith("---"):
        return markdown

    lines = markdown.splitlines()
    if not lines or lines[0].strip() != "---":
        return markdown

    for index, line in enumerate(lines[1:80], start=1):
        if line.strip() == "---":
            return "\n".join(lines[index + 1:]).lstrip("\n")
    return markdown


def _write_readme_cache(model_id: str, readme: str, source: str) -> None:
    md_path, meta_path = _readme_cache_paths(model_id, source)
    try:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(readme)
        atomic_write_json(meta_path, {"source": source, "fetched_at": time.time()})
    except OSError as e:
        logger.warning("Failed to write readme cache for %s: %s", model_id, e)


async def _fetch_text_capped(url: str) -> str | None:
    """Fetch a text body with timeout, semaphore, and size cap."""
    async with _readme_http_semaphore:
        async with aiohttp.ClientSession(timeout=_README_HTTP_TIMEOUT) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                content_length = resp.content_length or 0
                if content_length > _README_HTTP_MAX_BYTES:
                    return None
                data = await resp.content.read(_README_HTTP_MAX_BYTES + 1)
                if len(data) > _README_HTTP_MAX_BYTES:
                    return None
                return data.decode("utf-8", errors="replace")


@router.get("/api/models/readme", response_model=ReadmeResponse)
async def get_model_readme(model_id: str, source: str):
    """Fetch and cache the README for a model from HF or Civitai."""
    loop = asyncio.get_running_loop()
    cached = await loop.run_in_executor(None, _read_cached_readme, model_id, source)
    if cached is not None:
        return ReadmeResponse(
            readme=_strip_model_card_front_matter(cached[0]),
            source=cached[1].get("source", source),
            cached=True,
        )

    readme: str | None = None
    if source == "huggingface":
        try:
            readme = await _fetch_text_capped(
                f"https://huggingface.co/{model_id}/raw/main/README.md"
            )
        except Exception as e:
            logger.debug("HF raw README fetch failed for %s: %s", model_id, e)
    elif source == "civitai":
        try:
            text = await _fetch_text_capped(
                f"https://civitai.com/api/v1/models/{model_id}"
            )
            if text:
                data = json.loads(text)
                readme = data.get("description")
        except Exception as e:
            logger.debug("Civitai readme fetch failed for %s: %s", model_id, e)

    if readme:
        await loop.run_in_executor(None, _write_readme_cache, model_id, readme, source)
        readme = _strip_model_card_front_matter(readme)
    return ReadmeResponse(readme=readme, source=source, cached=False)


def _examples_cache_path(model_id: str, source: str) -> Path:
    safe = f"{safe_model_name(model_id)}__{source}"
    return EXAMPLES_CACHE_DIR / f"{safe}.json"


def _read_cached_examples(model_id: str, source: str) -> list[dict] | None:
    p = _examples_cache_path(model_id, source)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if (time.time() - float(data.get("fetched_at", 0))) > EXAMPLES_CACHE_TTL_SECONDS:
        return None
    return data.get("images") or []


def _write_examples_cache(model_id: str, images: list[dict], source: str) -> None:
    p = _examples_cache_path(model_id, source)
    try:
        atomic_write_json(p, {"images": images, "fetched_at": time.time()})
    except OSError as e:
        logger.warning("Failed to write examples cache for %s: %s", model_id, e)


@router.get("/api/models/examples", response_model=ExamplesResponse)
async def get_model_examples(
    model_id: str,
    source: str,
    services: AppServices = Depends(get_services),
):
    """Return up to EXAMPLES_LIMIT example image URLs for a model."""
    cached = _read_cached_examples(model_id, source)
    if cached is not None:
        return ExamplesResponse(images=[ExampleImage(**img) for img in cached])

    images: list[dict] = []
    if source == "huggingface":
        try:
            loop = asyncio.get_running_loop()
            info = await loop.run_in_executor(None, services.hf_source.api.model_info, model_id)
            siblings = list(getattr(info, "siblings", []) or [])
            image_files = [
                s.rfilename for s in siblings
                if getattr(s, "rfilename", "").lower().endswith(_IMAGE_EXTS)
            ][:EXAMPLES_LIMIT]
            images = [
                {
                    "url": f"https://huggingface.co/{model_id}/resolve/main/{fname}",
                    "thumbnail_url": None,
                }
                for fname in image_files
            ]
        except Exception as e:
            logger.debug("HF examples fetch failed for %s: %s", model_id, e)
    elif source == "civitai":
        try:
            text = await _fetch_text_capped(
                f"https://civitai.com/api/v1/models/{model_id}"
            )
            if text:
                data = json.loads(text)
                versions = data.get("modelVersions") or []
                primary = versions[0] if versions else {}
                for img in (primary.get("images") or [])[:EXAMPLES_LIMIT]:
                    url = img.get("url")
                    if url:
                        images.append({"url": url, "thumbnail_url": None})
        except Exception as e:
            logger.debug("Civitai examples fetch failed for %s: %s", model_id, e)

    if images:
        _write_examples_cache(model_id, images, source)
    return ExamplesResponse(images=[ExampleImage(**img) for img in images])

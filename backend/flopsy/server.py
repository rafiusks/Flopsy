"""
FastAPI server — the bridge between the Tauri frontend and the inference engine.

Runs as a sidecar process. The frontend talks to it over localhost HTTP.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import uvicorn
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
import aiohttp
from pydantic import BaseModel

from pydantic import field_validator, model_validator

from flopsy.hardware import detect_hardware, SystemProfile
from flopsy.engine import InferenceEngine, GenerationRequest
from flopsy.sources import (
    HuggingFaceSource, CivitaiSource, DownloadManager,
    FEATURED_MODELS, RemoteModel, DownloadStatus,
)

logger = logging.getLogger("flopsy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

# ── Global state ──────────────────────────────────────────────────

engine: InferenceEngine | None = None
hw_profile: SystemProfile | None = None
download_mgr: DownloadManager | None = None
hf_source: HuggingFaceSource | None = None
civitai_source: CivitaiSource | None = None
inference_lock = asyncio.Lock()


class GenerationCancelled(Exception):
    """Raised inside step_callback when the client cancels a WebSocket generation."""
    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: detect hardware, initialize engine."""
    global engine, hw_profile, download_mgr, hf_source, civitai_source
    logger.info("Flopsy backend starting up...")
    hw_profile = detect_hardware()
    engine = InferenceEngine(profile=hw_profile)
    download_mgr = DownloadManager()
    hf_source = HuggingFaceSource()
    civitai_source = CivitaiSource()
    logger.info(f"Platform: {hw_profile.os}/{hw_profile.arch}")
    logger.info(f"RAM: {hw_profile.ram_mb} MB")
    if hw_profile.has_gpu:
        for gpu in hw_profile.gpus:
            logger.info(f"GPU: {gpu.name} ({gpu.vram_mb} MB VRAM) [{gpu.accelerator.value}]")
    else:
        logger.info("No GPU detected — will use CPU (slower)")
    logger.info(f"Recommended accelerator: {hw_profile.recommended_accelerator.value}")
    yield
    if engine:
        engine.unload()
    logger.info("Flopsy backend shut down.")


app = FastAPI(title="Flopsy", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tauri serves from localhost
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Pydantic schemas ─────────────────────────────────────────────

class HardwareResponse(BaseModel):
    os: str
    arch: str
    ram_mb: int
    gpus: list[dict]
    recommended_accelerator: str
    has_gpu: bool
    best_vram_mb: int


class GenerateRequest(BaseModel):
    model_id: str
    prompt: str
    negative_prompt: str = ""
    width: int = 512
    height: int = 512
    steps: int = 20
    guidance_scale: float = 7.5
    seed: int | None = None


class GenerateResponse(BaseModel):
    gallery_id: str
    image_url: str
    seed_used: int
    time_seconds: float
    model_id: str
    iterations_per_second: float = 0.0
    peak_memory_mb: int = 0
    backend_name: str = ""


# ── Routes ────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/hardware", response_model=HardwareResponse)
async def get_hardware():
    """Return detected hardware profile — the frontend uses this everywhere."""
    return HardwareResponse(
        os=hw_profile.os,
        arch=hw_profile.arch,
        ram_mb=hw_profile.ram_mb,
        gpus=[
            {
                "name": gpu.name,
                "vram_mb": gpu.vram_mb,
                "accelerator": gpu.accelerator.value,
                "compute_capability": gpu.compute_capability,
            }
            for gpu in hw_profile.gpus
        ],
        recommended_accelerator=hw_profile.recommended_accelerator.value,
        has_gpu=hw_profile.has_gpu,
        best_vram_mb=hw_profile.best_vram_mb,
    )


@app.post("/api/generate", response_model=GenerateResponse)
async def generate(req: GenerateRequest):
    """Generate an image. This is the main event."""
    if req.width < 128 or req.width > 2048 or req.height < 128 or req.height > 2048:
        raise HTTPException(400, "Width and height must be between 128 and 2048")
    if req.steps < 1 or req.steps > 150:
        raise HTTPException(400, "Steps must be between 1 and 150")
    if req.guidance_scale < 0 or req.guidance_scale > 30:
        raise HTTPException(400, "Guidance scale must be between 0 and 30")

    async with inference_lock:
        try:
            loop = asyncio.get_running_loop()
            gen_req = GenerationRequest(
                model_id=req.model_id,
                prompt=req.prompt,
                negative_prompt=req.negative_prompt,
                width=req.width,
                height=req.height,
                steps=req.steps,
                guidance_scale=req.guidance_scale,
                seed=req.seed,
            )
            result = await loop.run_in_executor(None, engine.generate, gen_req)
            return GenerateResponse(
                gallery_id=result.gallery_id,
                image_url=f"/api/gallery/{result.gallery_id}/image",
                seed_used=result.seed_used,
                time_seconds=result.time_seconds,
                model_id=result.model_id,
                iterations_per_second=result.iterations_per_second,
                peak_memory_mb=result.peak_memory_mb,
                backend_name=result.backend_name,
            )
        except Exception as e:
            logger.error(f"Generation failed: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws/generate")
async def ws_generate(websocket: WebSocket):
    """WebSocket endpoint for image generation with live progress updates.

    Protocol:
    - Client sends: {"type": "generate", "model_id": ..., "prompt": ..., ...}
    - Server sends: {"type": "started", ...}
    - Server sends: {"type": "step", "step": N, "total_steps": M, "preview": ...} (repeated)
    - Server sends: {"type": "complete", ...} or {"type": "error", ...} or {"type": "cancelled"}
    - Client can send: {"type": "cancel"} at any time to abort generation.
    """
    await websocket.accept()

    # These will be assigned inside the try block; declare here for finally cleanup
    listener_task = None
    sender_task = None
    send_queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    try:
        data = await websocket.receive_json()

        # Validate request — strip "type" key before constructing Pydantic model
        req = GenerateRequest(**{k: v for k, v in data.items() if k != "type"})
        logger.info(f"WebSocket generate request: model_id={req.model_id}")

        if req.width < 128 or req.width > 2048 or req.height < 128 or req.height > 2048:
            await websocket.send_json({"type": "error", "message": "Width/height must be 128-2048"})
            return
        if req.steps < 1 or req.steps > 150:
            await websocket.send_json({"type": "error", "message": "Steps must be 1-150"})
            return

        cancel_event = threading.Event()

        # Listener for cancel messages from client
        async def listen_for_commands():
            try:
                while True:
                    msg = await websocket.receive_json()
                    if msg.get("type") == "cancel":
                        cancel_event.set()
                        break
            except WebSocketDisconnect:
                cancel_event.set()

        listener_task = asyncio.create_task(listen_for_commands())

        # Queue-based async bridge for sending from sync thread
        async def sender():
            while True:
                payload = await send_queue.get()
                if payload is None:
                    break
                try:
                    await websocket.send_json(payload)
                except Exception:
                    break

        sender_task = asyncio.create_task(sender())

        # Step callback — runs in sync thread via run_in_executor
        def step_callback(current_step: int, total_steps: int, preview_image=None):
            if cancel_event.is_set():
                raise GenerationCancelled()

            payload = {
                "type": "step",
                "step": current_step,
                "total_steps": total_steps,
            }

            if preview_image is not None:
                import io as _io
                import base64 as _b64
                buf = _io.BytesIO()
                preview_image.save(buf, format="JPEG", quality=50)
                payload["preview"] = _b64.b64encode(buf.getvalue()).decode()

            loop.call_soon_threadsafe(send_queue.put_nowait, payload)

        async with inference_lock:
            gen_req = GenerationRequest(
                model_id=req.model_id,
                prompt=req.prompt,
                negative_prompt=req.negative_prompt,
                width=req.width,
                height=req.height,
                steps=req.steps,
                guidance_scale=req.guidance_scale,
                seed=req.seed,
            )

            await websocket.send_json({
                "type": "started",
                "model_id": req.model_id,
                "backend_name": engine.active_backend or "unknown",
            })

            try:
                # Pre-load model if needed (sends "loading" status to client)
                if engine.current_model_id != gen_req.model_id:
                    await websocket.send_json({
                        "type": "loading",
                        "message": f"Loading {gen_req.model_id}...",
                    })
                    await loop.run_in_executor(
                        None, lambda: engine.load_model(gen_req.model_id))
                await websocket.send_json({
                    "type": "generating",
                })

                result = await loop.run_in_executor(
                    None, lambda: engine.generate(gen_req, step_callback=step_callback))

                try:
                    await websocket.send_json({
                        "type": "complete",
                        "gallery_id": result.gallery_id,
                        "image_url": f"/api/gallery/{result.gallery_id}/image",
                        "seed_used": result.seed_used,
                        "time_seconds": result.time_seconds,
                        "iterations_per_second": result.iterations_per_second,
                        "peak_memory_mb": result.peak_memory_mb,
                        "backend_name": result.backend_name,
                    })
                except Exception:
                    pass  # Client disconnected before we could send result
            except GenerationCancelled:
                try:
                    await websocket.send_json({"type": "cancelled"})
                except Exception:
                    pass
            except Exception as e:
                logger.error(f"Generation error: {e}", exc_info=True)
                try:
                    await websocket.send_json({"type": "error", "message": str(e)})
                except Exception:
                    pass

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WebSocket error: {e}", exc_info=True)
    finally:
        try:
            loop.call_soon_threadsafe(send_queue.put_nowait, None)
            if listener_task is not None:
                listener_task.cancel()
            if sender_task is not None:
                await sender_task
        except Exception:
            pass
        try:
            await websocket.close()
        except Exception:
            pass


@app.post("/api/model/load")
async def load_model(model_id: str):
    """Pre-load a model so generation is faster."""
    async with inference_lock:
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, engine.load_model, model_id)
            return {"status": "loaded", "model_id": model_id}
        except Exception as e:
            logger.error(f"Failed to load model: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/model/unload")
async def unload_model():
    """Unload current model and free memory."""
    engine.unload()
    return {"status": "unloaded"}


@app.post("/api/benchmark/run")
async def run_benchmark_endpoint(model_id: str, runs: int = 3, resolution: str = "512x512", steps: int = 20):
    """Run a quick benchmark on a model. Returns timing results."""
    from flopsy.benchmark import run_benchmark

    async with inference_lock:
        loop = asyncio.get_running_loop()
        results = await loop.run_in_executor(
            None, lambda: run_benchmark(engine, model_id, resolution, steps, "none", runs))

    return {
        "results": [
            {
                "backend": r.backend,
                "time_seconds": r.time_seconds,
                "iterations_per_second": r.iterations_per_second,
                "peak_memory_mb": r.peak_memory_mb,
            }
            for r in results
        ],
        "average_time": round(sum(r.time_seconds for r in results) / len(results), 2),
        "average_its": round(sum(r.iterations_per_second for r in results) / len(results), 2),
    }


@app.post("/api/model/lcm")
async def enable_lcm_mode():
    """Enable LCM-LoRA on the currently loaded model."""
    async with inference_lock:
        try:
            result = engine.enable_lcm()
            return result
        except Exception as e:
            raise HTTPException(400, str(e))


@app.delete("/api/model/lcm")
async def disable_lcm_mode():
    """Disable LCM-LoRA and restore normal generation."""
    async with inference_lock:
        result = engine.disable_lcm()
        return result


@app.get("/api/model/status")
async def get_model_status():
    """Return current model state including LCM and backend info."""
    return {
        "model_id": engine.current_model_id,
        "backend": engine.active_backend,
        "lcm_active": engine.lcm_active,
        "pipeline_type": engine.get_pipeline_type(),
        "optimizations": engine.get_active_optimizations(),
    }


@app.post("/api/models/optimize-coreml")
async def optimize_for_coreml(model_id: str):
    """Optimize a downloaded model for Core ML. Tries pre-converted first, then local conversion."""
    if not download_mgr.is_downloaded(model_id):
        raise HTTPException(400, "Model must be downloaded first")

    try:
        from flopsy.backend_coreml import has_cached_model
        if has_cached_model(model_id):
            return {"status": "already_optimized", "model_id": model_id}
    except ImportError:
        raise HTTPException(501, "Core ML not available (coremltools not installed)")

    asyncio.create_task(_run_coreml_optimization(model_id))
    return {"status": "started", "model_id": model_id}


_coreml_conversion_status: dict[str, dict] = {}


async def _run_coreml_optimization(model_id: str):
    """Try pre-converted download first, fall back to local conversion."""
    _coreml_conversion_status[model_id] = {
        "status": "checking", "progress": 0,
        "message": "Checking for pre-converted model...",
    }
    try:
        loop = asyncio.get_running_loop()
        from flopsy.backend_coreml import download_preconverted, has_cached_model

        result = await loop.run_in_executor(None, download_preconverted, model_id)
        if result and has_cached_model(model_id):
            _coreml_conversion_status[model_id] = {
                "status": "completed", "progress": 100,
                "message": "Pre-converted model downloaded",
            }
            return

        # No pre-converted model — fall back to local conversion
        _coreml_conversion_status[model_id] = {
            "status": "converting", "progress": 0,
            "message": "Starting Core ML conversion (~15 min)...",
        }
        from flopsy.coreml_convert import convert_model
        await loop.run_in_executor(None, convert_model, model_id)
        _coreml_conversion_status[model_id] = {
            "status": "completed", "progress": 100,
            "message": "Conversion complete",
        }
    except Exception as e:
        status = _coreml_conversion_status.get(model_id, {})
        if status.get("status") != "cancelled":
            _coreml_conversion_status[model_id] = {
                "status": "failed", "progress": 0, "message": str(e),
            }


@app.get("/api/models/convert-coreml/status")
async def get_coreml_conversion_status(model_id: str):
    return _coreml_conversion_status.get(model_id, {"status": "none"})


@app.delete("/api/models/convert-coreml")
async def cancel_coreml_conversion(model_id: str):
    """Cancel an in-progress Core ML conversion."""
    from flopsy.coreml_convert import _active_processes
    proc = _active_processes.get(model_id)
    if proc is None:
        raise HTTPException(404, f"No active conversion for {model_id}")
    proc.terminate()
    _coreml_conversion_status[model_id] = {
        "status": "cancelled", "progress": 0,
        "message": "Conversion cancelled by user",
    }
    return {"status": "cancelled", "model_id": model_id}


@app.get("/api/models/resolution-limits")
async def get_resolution_limits(model_id: str):
    """Return safe resolution limits for a model (based on pipeline type)."""
    limits = engine.get_resolution_limits(model_id)
    pipeline_type = engine._detect_pipeline_type(model_id)
    return {"model_id": model_id, "pipeline_type": pipeline_type, **limits}


# ── Model sources routes ─────────────────────────────────────────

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


class VariantResponse(BaseModel):
    key: str
    precision: str
    format: str
    total_size_mb: int
    file_count: int
    label: str
    is_recommended: bool
    compatibility: str  # "recommended", "compatible", "no_space"


def _model_to_response(m: RemoteModel) -> RemoteModelResponse:
    """Convert a RemoteModel to API response, adding compatibility + local status."""
    # Check local status
    is_local = download_mgr.is_downloaded(m.id)

    # Check compatibility — thresholds match the spec:
    # full: can run comfortably with headroom (>= 2x recommended)
    # compatible: meets recommended requirements
    # tight: meets minimum but below recommended
    # incompatible: below minimum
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
    )


@app.get("/api/sources/featured", response_model=list[RemoteModelResponse])
async def get_featured_models():
    """Return curated featured models with compatibility info."""
    return [_model_to_response(m) for m in FEATURED_MODELS]


@app.get("/api/sources/search/hf", response_model=list[RemoteModelResponse])
async def search_huggingface(q: str, limit: int = 20):
    """Search HuggingFace Hub for text-to-image models."""
    loop = asyncio.get_running_loop()
    results = await loop.run_in_executor(None, hf_source.search, q, limit)
    return [_model_to_response(m) for m in results]


@app.get("/api/sources/search/civitai", response_model=list[RemoteModelResponse])
async def search_civitai(q: str, limit: int = 20):
    """Search Civitai for image generation models."""
    results = await civitai_source.search(q, limit=limit)
    return [_model_to_response(m) for m in results]


@app.get("/api/sources/variants", response_model=list[VariantResponse])
async def get_variants(model_id: str):
    """List available download variants (precision x format) for a HuggingFace model."""
    loop = asyncio.get_running_loop()
    variants = await loop.run_in_executor(None, download_mgr.list_variants, model_id)

    free_disk = download_mgr.disk_usage()["free_disk_mb"]

    results = []
    for v in variants:
        size = v["total_size_mb"]
        # Best variant: fp16 safetensors (smallest, GPU-optimized)
        is_rec = v["key"] == "fp16_safetensors"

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


@app.post("/api/downloads/start")
async def start_download(
    model_id: str,
    source: str = "huggingface",
    model_name: str = "",
    download_url: str = "",
    variant: str = "fp16_safetensors",
):
    """Start downloading a model."""
    if model_id in download_mgr.active_downloads:
        existing = download_mgr.active_downloads[model_id]
        if existing.status == DownloadStatus.DOWNLOADING:
            raise HTTPException(400, "Download already in progress")

    if source == "civitai" and download_url:
        asyncio.create_task(
            download_mgr.download_civitai_model(model_id, download_url, model_name)
        )
    else:
        asyncio.create_task(
            download_mgr.download_hf_model(model_id, model_name, variant)
        )

    return {"status": "started", "model_id": model_id}


@app.get("/api/downloads", response_model=list[DownloadTaskResponse])
async def list_downloads():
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
        for t in download_mgr.active_downloads.values()
    ]


@app.post("/api/downloads/cancel")
async def cancel_download(model_id: str):
    """Cancel an in-progress download."""
    if download_mgr.cancel_download(model_id):
        return {"status": "cancelled", "model_id": model_id}
    raise HTTPException(404, "No active download for this model")


@app.get("/api/downloads/disk", response_model=DiskUsageResponse)
async def get_disk_usage():
    """Get disk usage info for downloaded models."""
    usage = download_mgr.disk_usage()
    return DiskUsageResponse(**usage)


@app.get("/api/models/local")
async def list_local_models():
    """List all locally downloaded models."""
    return download_mgr.get_local_models()


@app.get("/api/models/local/usage")
async def get_model_usage(model_id: str):
    """Get disk usage for a specific model (flopsy dir + HF cache)."""
    return download_mgr.model_disk_usage(model_id)


@app.delete("/api/models/local")
async def delete_local_model(model_id: str):
    """Delete a downloaded model (flopsy dir + HF cache)."""
    # Unload from engine if currently loaded
    if engine and engine.current_model_id == model_id:
        engine.unload()
    if download_mgr.delete_model(model_id):
        return {"status": "deleted", "model_id": model_id}
    raise HTTPException(404, "Model not found locally")


# ── Model preview routes ────────────────────────────────────────

PREVIEW_CACHE_DIR = Path.home() / ".flopsy" / "cache" / "previews"
PREVIEW_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Preview proxy security
_PREVIEW_ALLOWED_DOMAINS = {
    "huggingface.co",
    "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs.huggingface.co",
    "image.civitai.com",
    "cdn.civitai.com",
}
_PREVIEW_MAX_BYTES = 2 * 1024 * 1024  # 2 MB
_PREVIEW_TIMEOUT = aiohttp.ClientTimeout(total=5)
_preview_semaphore = asyncio.Semaphore(3)


def _is_allowed_preview_url(url: str) -> bool:
    """Only allow HTTPS URLs from known image hosting domains."""
    from urllib.parse import urlparse
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in _PREVIEW_ALLOWED_DOMAINS


@app.get("/api/models/preview")
async def get_model_preview(model_id: str):
    """Return preview image for a model. Caches locally after first fetch."""

    # Check disk cache first
    safe_name = model_id.replace("/", "--").replace(":", "--")
    cached = list(PREVIEW_CACHE_DIR.glob(f"{safe_name}.*"))
    if cached:
        return FileResponse(cached[0], media_type="image/jpeg")

    # Find preview_url from featured models
    preview_url = ""
    for fm in FEATURED_MODELS:
        if fm.id == model_id:
            preview_url = fm.preview_url
            break

    if not preview_url:
        raise HTTPException(404, "No preview available")

    if not _is_allowed_preview_url(preview_url):
        logger.warning(f"Preview URL blocked by allowlist: {preview_url}")
        raise HTTPException(403, "Preview URL not allowed")

    try:
        async with _preview_semaphore:
            async with aiohttp.ClientSession(timeout=_PREVIEW_TIMEOUT) as session:
                async with session.get(preview_url) as resp:
                    if resp.status != 200:
                        logger.warning(f"Preview fetch failed for {model_id}: HTTP {resp.status}")
                        raise HTTPException(502, "Failed to fetch preview")

                    # Enforce max size
                    content_length = resp.content_length or 0
                    if content_length > _PREVIEW_MAX_BYTES:
                        raise HTTPException(502, "Preview image too large")

                    data = await resp.content.read(_PREVIEW_MAX_BYTES + 1)
                    if len(data) > _PREVIEW_MAX_BYTES:
                        raise HTTPException(502, "Preview image too large")

                    content_type = resp.headers.get("content-type", "image/jpeg")

                    # Cache to disk
                    ext = ".jpg" if "jpeg" in content_type else ".png" if "png" in content_type else ".jpg"
                    cache_path = PREVIEW_CACHE_DIR / f"{safe_name}{ext}"
                    cache_path.write_bytes(data)

                    return Response(content=data, media_type=content_type)
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Preview fetch error for {model_id}: {e}")
        raise HTTPException(502, "Failed to fetch preview")


# ── Upscale / Face-Restore / Enhance routes ─────────────────────

GALLERY_DIR = Path.home() / ".flopsy" / "gallery"
ALLOWED_IMAGE_DIRS = [GALLERY_DIR]
_GALLERY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")

# -- Upscale models --

try:
    from flopsy.upscaler import UpscalerModel, MODEL_INFO as UPSCALER_MODEL_INFO, UPSCALER_MODEL_DIR
    VALID_UPSCALER_MODELS = {m.value for m in UpscalerModel}
except ImportError:
    VALID_UPSCALER_MODELS = set()

# -- Face restore models --

try:
    from flopsy.face_restore import FaceRestoreModel, MODEL_INFO_FACE, FACE_MODEL_DIR
    VALID_FACE_MODELS = {m.value for m in FaceRestoreModel}
except ImportError:
    VALID_FACE_MODELS = set()


def _resolve_gallery_image(gallery_id: str) -> Path:
    """Resolve a gallery_id to an image path, with validation."""
    if not _GALLERY_ID_RE.match(gallery_id):
        raise HTTPException(400, "Invalid gallery ID")
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    if not img_path.exists():
        raise HTTPException(404, f"Gallery image not found: {gallery_id}")
    return img_path


class UpscaleRequest(BaseModel):
    gallery_id: str
    scale: int = 4
    model: str = "realesrgan-x4plus"

    @field_validator("scale")
    @classmethod
    def validate_scale(cls, v: int) -> int:
        if v not in (2, 4):
            raise ValueError("Scale must be 2 or 4")
        return v

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if VALID_UPSCALER_MODELS and v not in VALID_UPSCALER_MODELS:
            raise ValueError(f"Unknown model '{v}'. Valid: {sorted(VALID_UPSCALER_MODELS)}")
        return v


class UpscaleResponse(BaseModel):
    output_path: str
    original_size: list[int]
    upscaled_size: list[int]
    scale_factor: int
    model: str
    time_seconds: float


@app.post("/api/upscale", response_model=UpscaleResponse)
async def upscale_image(req: UpscaleRequest):
    """Upscale a gallery image. Returns path to the upscaled image."""
    from PIL import Image as PILImage

    src = _resolve_gallery_image(req.gallery_id)

    async with inference_lock:
        loop = asyncio.get_running_loop()
        img = PILImage.open(src).convert("RGB")

        result = await loop.run_in_executor(
            None, engine.upscale_image, img, req.scale, req.model
        )

    # Save with unique suffix to avoid overwriting previous upscales
    import uuid
    short_id = uuid.uuid4().hex[:6]
    suffix = src.suffix or ".png"
    output_path = src.parent / f"{src.stem}_upscaled_{req.scale}x_{short_id}{suffix}"
    save_kwargs = {}
    if suffix.lower() in (".jpg", ".jpeg", ".webp"):
        save_kwargs["quality"] = 95
    result.image.save(str(output_path), **save_kwargs)

    return UpscaleResponse(
        output_path=str(output_path),
        original_size=list(result.original_size),
        upscaled_size=list(result.upscaled_size),
        scale_factor=result.scale_factor,
        model=result.model_name,
        time_seconds=result.time_seconds,
    )


class UpscalerModelResponse(BaseModel):
    id: str
    name: str
    description: str
    native_scale: int
    size_mb: int
    is_downloaded: bool


class UpscalerModelListResponse(BaseModel):
    models: list[UpscalerModelResponse]


@app.get("/api/upscale/models", response_model=UpscalerModelListResponse)
async def list_upscaler_models():
    """List available upscaler models with download status."""
    if not VALID_UPSCALER_MODELS:
        return UpscalerModelListResponse(models=[])

    models = []
    for key, info in UPSCALER_MODEL_INFO.items():
        model_path = UPSCALER_MODEL_DIR / info["file_name"]
        models.append(UpscalerModelResponse(
            id=key.value,
            name=info["name"],
            description=info["description"],
            native_scale=info["native_scale"],
            size_mb=info["size_mb"],
            is_downloaded=model_path.exists(),
        ))
    return UpscalerModelListResponse(models=models)


class UpscalerDownloadRequest(BaseModel):
    model: str = "realesrgan-x4plus"

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if VALID_UPSCALER_MODELS and v not in VALID_UPSCALER_MODELS:
            raise ValueError(f"Unknown model '{v}'. Valid: {sorted(VALID_UPSCALER_MODELS)}")
        return v


@app.post("/api/upscale/download")
async def download_upscaler_model(req: UpscalerDownloadRequest):
    """Pre-download an upscaler model without loading it."""
    from flopsy.upscaler import UpscalerModel as UM, download_model
    model_key = UM(req.model)
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, download_model, model_key)
    return {"status": "downloaded", "model": req.model}


# -- Face Restore endpoints --

class FaceRestoreRequest(BaseModel):
    gallery_id: str
    model: str = "gfpgan-v1.4"
    only_center_face: bool = False
    weight: float = 0.5

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if VALID_FACE_MODELS and v not in VALID_FACE_MODELS:
            raise ValueError(f"Unknown model '{v}'. Valid: {sorted(VALID_FACE_MODELS)}")
        return v

    @field_validator("weight")
    @classmethod
    def validate_weight(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("Weight must be between 0.0 and 1.0")
        return v


class FaceRestoreResponse(BaseModel):
    output_path: str
    original_size: list[int]
    output_size: list[int]
    num_faces_detected: int
    num_faces_restored: int
    model: str
    time_seconds: float


@app.post("/api/face-restore", response_model=FaceRestoreResponse)
async def face_restore(req: FaceRestoreRequest):
    """Restore faces in a gallery image using GFPGAN."""
    from PIL import Image as PILImage

    src = _resolve_gallery_image(req.gallery_id)

    async with inference_lock:
        loop = asyncio.get_running_loop()
        img = PILImage.open(src).convert("RGB")
        result = await loop.run_in_executor(
            None, engine.restore_faces, img, req.model,
            req.only_center_face, req.weight,
        )

    import uuid
    short_id = uuid.uuid4().hex[:6]
    suffix = src.suffix or ".png"
    output_path = src.parent / f"{src.stem}_facefix_{short_id}{suffix}"
    save_kwargs = {}
    if suffix.lower() in (".jpg", ".jpeg", ".webp"):
        save_kwargs["quality"] = 95
    result.image.save(str(output_path), **save_kwargs)

    return FaceRestoreResponse(
        output_path=str(output_path),
        original_size=list(result.original_size),
        output_size=list(result.output_size),
        num_faces_detected=result.num_faces_detected,
        num_faces_restored=result.num_faces_restored,
        model=result.model_name,
        time_seconds=result.time_seconds,
    )


class FaceModelResponse(BaseModel):
    id: str
    name: str
    description: str
    size_mb: int
    detection_model_size_mb: int
    is_downloaded: bool


class FaceModelListResponse(BaseModel):
    models: list[FaceModelResponse]


@app.get("/api/face-restore/models", response_model=FaceModelListResponse)
async def list_face_models():
    """List available face restoration models with download status."""
    if not VALID_FACE_MODELS:
        return FaceModelListResponse(models=[])

    models = []
    for key, info in MODEL_INFO_FACE.items():
        model_path = FACE_MODEL_DIR / info["file_name"]
        models.append(FaceModelResponse(
            id=key.value,
            name=info["name"],
            description=info["description"],
            size_mb=info["size_mb"],
            detection_model_size_mb=info["detection_model_size_mb"],
            is_downloaded=model_path.exists(),
        ))
    return FaceModelListResponse(models=models)


class FaceDownloadRequest(BaseModel):
    model: str = "gfpgan-v1.4"

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if VALID_FACE_MODELS and v not in VALID_FACE_MODELS:
            raise ValueError(f"Unknown model '{v}'. Valid: {sorted(VALID_FACE_MODELS)}")
        return v


@app.post("/api/face-restore/download")
async def download_face_model_endpoint(req: FaceDownloadRequest):
    """Pre-download a face restoration model."""
    from flopsy.face_restore import FaceRestoreModel as FRM, download_face_model
    model_key = FRM(req.model)
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, download_face_model, model_key)
    return {"status": "downloaded", "model": req.model}


# -- Enhance (one-click: face-restore -> upscale) --

class EnhanceRequest(BaseModel):
    gallery_id: str
    scale: int = 4
    upscaler_model: str = "realesrgan-x4plus"
    face_model: str = "gfpgan-v1.4"
    face_weight: float = 0.5
    only_center_face: bool = False
    skip_face_restore: bool = False
    skip_upscale: bool = False

    @model_validator(mode="after")
    def check_not_both_skipped(self) -> "EnhanceRequest":
        if self.skip_face_restore and self.skip_upscale:
            raise ValueError(
                "Cannot skip both face restore and upscale -- "
                "at least one processing step must be enabled"
            )
        return self

    @field_validator("scale")
    @classmethod
    def validate_scale(cls, v: int) -> int:
        if v not in (2, 4):
            raise ValueError("Scale must be 2 or 4")
        return v

    @field_validator("upscaler_model")
    @classmethod
    def validate_upscaler_model(cls, v: str) -> str:
        if VALID_UPSCALER_MODELS and v not in VALID_UPSCALER_MODELS:
            raise ValueError(f"Unknown upscaler model '{v}'")
        return v

    @field_validator("face_model")
    @classmethod
    def validate_face_model(cls, v: str) -> str:
        if VALID_FACE_MODELS and v not in VALID_FACE_MODELS:
            raise ValueError(f"Unknown face model '{v}'")
        return v

    @field_validator("face_weight")
    @classmethod
    def validate_face_weight(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("face_weight must be between 0.0 and 1.0")
        return v


class EnhanceResponse(BaseModel):
    output_path: str
    original_size: list[int]
    output_size: list[int]
    faces_restored: int
    face_restore_time: float | None
    upscale_time: float | None
    total_time: float
    face_model_used: str | None = None
    upscaler_model_used: str | None = None


@app.post("/api/enhance", response_model=EnhanceResponse)
async def enhance_image(req: EnhanceRequest):
    """One-click enhance: face-restore -> upscale in optimal order."""
    from functools import partial
    from PIL import Image as PILImage
    import time as _time
    import uuid

    src = _resolve_gallery_image(req.gallery_id)

    engine.check_enhance_memory(
        need_face=not req.skip_face_restore,
        need_upscale=not req.skip_upscale,
    )

    async with inference_lock:
        loop = asyncio.get_running_loop()
        img = PILImage.open(src).convert("RGB")
        original_size = img.size
        total_start = _time.perf_counter()

        faces_restored = 0
        face_time = None
        upscale_time = None
        face_model_used = None
        upscaler_model_used = None

        # Step 1: Face restore (at native resolution -- optimal for GFPGAN)
        if not req.skip_face_restore:
            face_fn = partial(
                engine.restore_faces, img,
                model=req.face_model,
                only_center_face=req.only_center_face,
                weight=req.face_weight,
                use_bg_upsampler=False,
            )
            face_result = await loop.run_in_executor(None, face_fn)
            img = face_result.image
            faces_restored = face_result.num_faces_restored
            face_time = face_result.time_seconds
            face_model_used = face_result.model_name

        # Step 2: Upscale (on the face-restored image)
        if not req.skip_upscale:
            upscale_fn = partial(
                engine.upscale_image, img,
                scale=req.scale,
                model=req.upscaler_model,
            )
            upscale_result = await loop.run_in_executor(None, upscale_fn)
            img = upscale_result.image
            upscale_time = upscale_result.time_seconds
            upscaler_model_used = upscale_result.model_name

        total_time = round(_time.perf_counter() - total_start, 2)

    short_id = uuid.uuid4().hex[:6]
    suffix = src.suffix or ".png"
    output_path = src.parent / f"{src.stem}_enhanced_{short_id}{suffix}"
    save_kwargs = {}
    if suffix.lower() in (".jpg", ".jpeg", ".webp"):
        save_kwargs["quality"] = 95
    img.save(str(output_path), **save_kwargs)

    return EnhanceResponse(
        output_path=str(output_path),
        original_size=list(original_size),
        output_size=list(img.size),
        faces_restored=faces_restored,
        face_restore_time=face_time,
        upscale_time=upscale_time,
        total_time=total_time,
        face_model_used=face_model_used,
        upscaler_model_used=upscaler_model_used,
    )


# ── Gallery routes ───────────────────────────────────────────────


def _validate_gallery_id(gallery_id: str) -> None:
    if not _GALLERY_ID_RE.match(gallery_id):
        raise HTTPException(400, "Invalid gallery ID")


@app.get("/api/gallery")
async def list_gallery():
    """List all gallery entries, newest first."""
    if not GALLERY_DIR.exists():
        return []
    entries = []
    for meta_file in sorted(GALLERY_DIR.glob("*.json"), reverse=True):
        try:
            meta = json.loads(meta_file.read_text())
            meta["has_image"] = (GALLERY_DIR / f"{meta['id']}.png").exists()
            entries.append(meta)
        except Exception:
            continue
    return entries


@app.get("/api/gallery/{gallery_id}/image")
async def get_gallery_image(gallery_id: str):
    """Serve a gallery image as PNG."""
    _validate_gallery_id(gallery_id)
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    if not img_path.exists():
        raise HTTPException(404, "Image not found")
    return FileResponse(img_path, media_type="image/png")


@app.delete("/api/gallery/{gallery_id}")
async def delete_gallery_entry(gallery_id: str):
    """Delete a gallery entry (image + metadata)."""
    _validate_gallery_id(gallery_id)
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    meta_path = GALLERY_DIR / f"{gallery_id}.json"
    if not img_path.exists() and not meta_path.exists():
        raise HTTPException(404, "Gallery entry not found")
    if img_path.exists():
        img_path.unlink()
    if meta_path.exists():
        meta_path.unlink()
    return {"status": "deleted", "id": gallery_id}


def main():
    """Entry point when run as sidecar or standalone."""
    uvicorn.run(app, host="127.0.0.1", port=18423, log_level="info")


if __name__ == "__main__":
    main()

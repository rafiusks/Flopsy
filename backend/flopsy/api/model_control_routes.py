"""Loaded-model, benchmark, LCM, and Core ML control routes."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from flopsy.api.deps import get_services
from flopsy.app_services import AppServices
from flopsy.background_tasks import spawn_background
from flopsy.engine import InferenceEngine
from flopsy.job_queue import QueueManager

logger = logging.getLogger("flopsy")
router = APIRouter()


class ModelStatusResponse(BaseModel):
    model_id: str | None
    backend: str | None
    lcm_active: bool
    pipeline_type: str | None
    optimizations: list[str]


def _runtime(services: AppServices) -> tuple[InferenceEngine, QueueManager]:
    if services.engine is None or services.queue_mgr is None:
        raise HTTPException(status_code=503, detail="Backend runtime is not initialized")
    return services.engine, services.queue_mgr


@router.post("/api/model/load")
async def load_model(model_id: str, services: AppServices = Depends(get_services)):
    """Pre-load a model so generation is faster."""
    engine, queue_mgr = _runtime(services)
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            queue_mgr._gpu_executor, engine.load_model, model_id,
        )
        # Touch happens at the route layer, not inside engine.load_model,
        # so engine logic stays testable without filesystem state.
        from flopsy import library_state
        try:
            library_state.touch(model_id)
        except Exception as e:
            logger.warning("Failed to touch library_state for %s: %s", model_id, e)
        return {"status": "loaded", "model_id": model_id}
    except Exception as e:
        logger.error("Failed to load model: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/model/unload")
async def unload_model(services: AppServices = Depends(get_services)):
    """Unload current model and free memory."""
    engine, _queue_mgr = _runtime(services)
    engine.unload()
    return {"status": "unloaded"}


@router.post("/api/benchmark/run")
async def run_benchmark_endpoint(
    model_id: str,
    runs: int = 3,
    resolution: str = "512x512",
    steps: int = 20,
    services: AppServices = Depends(get_services),
):
    """Run a quick benchmark on a model. Returns timing results."""
    from flopsy.benchmark import run_benchmark

    engine, queue_mgr = _runtime(services)
    loop = asyncio.get_running_loop()
    results = await loop.run_in_executor(
        queue_mgr._gpu_executor,
        lambda: run_benchmark(engine, model_id, resolution, steps, "none", runs),
    )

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


@router.post("/api/model/lcm")
async def enable_lcm_mode(services: AppServices = Depends(get_services)):
    """Enable LCM-LoRA on the currently loaded model."""
    engine, queue_mgr = _runtime(services)
    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            queue_mgr._gpu_executor, engine.enable_lcm,
        )
        return result
    except Exception as e:
        raise HTTPException(400, str(e))


@router.delete("/api/model/lcm")
async def disable_lcm_mode(services: AppServices = Depends(get_services)):
    """Disable LCM-LoRA and restore normal generation."""
    engine, queue_mgr = _runtime(services)
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        queue_mgr._gpu_executor, engine.disable_lcm,
    )
    return result


@router.get("/api/model/status", response_model=ModelStatusResponse)
async def get_model_status(services: AppServices = Depends(get_services)):
    """Return current model state including LCM and backend info."""
    engine, _queue_mgr = _runtime(services)
    return ModelStatusResponse(
        model_id=engine.current_model_id,
        backend=engine.active_backend,
        lcm_active=engine.lcm_active,
        pipeline_type=engine.get_pipeline_type(),
        optimizations=engine.get_active_optimizations(),
    )


@router.post("/api/models/optimize-coreml")
async def optimize_for_coreml(model_id: str, services: AppServices = Depends(get_services)):
    """Optimize a downloaded model for Core ML. Tries pre-converted first, then local conversion."""
    if services.download_mgr is None:
        raise HTTPException(status_code=503, detail="Download manager is not initialized")
    if not services.download_mgr.is_downloaded(model_id):
        raise HTTPException(400, "Model must be downloaded first")

    try:
        from flopsy.backend_coreml import has_cached_model
        if has_cached_model(model_id):
            return {"status": "already_optimized", "model_id": model_id}
    except ImportError:
        raise HTTPException(501, "Core ML not available (coremltools not installed)")

    spawn_background(_run_coreml_optimization(model_id), name=f"coreml-optimize:{model_id}")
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


@router.get("/api/models/convert-coreml/status")
async def get_coreml_conversion_status(model_id: str):
    return _coreml_conversion_status.get(model_id, {"status": "none"})


@router.delete("/api/models/convert-coreml")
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


@router.get("/api/models/resolution-limits")
async def get_resolution_limits(
    model_id: str,
    services: AppServices = Depends(get_services),
):
    """Return safe resolution limits for a model (based on pipeline type)."""
    engine, _queue_mgr = _runtime(services)
    limits = engine.get_resolution_limits(model_id)
    pipeline_type = engine._detect_pipeline_type(model_id)
    return {"model_id": model_id, "pipeline_type": pipeline_type, **limits}

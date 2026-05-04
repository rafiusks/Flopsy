"""Synchronous generation route backed by the job queue."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException

from flopsy.api.deps import get_services
from flopsy.api.schemas import GenerateRequest, GenerateResponse, validate_generate_request
from flopsy.app_services import AppServices
from flopsy.job_queue import JobStatus, JobType

logger = logging.getLogger("flopsy")
router = APIRouter()


@router.post("/api/generate", response_model=GenerateResponse)
async def generate(req: GenerateRequest, services: AppServices = Depends(get_services)):
    """Generate an image. This is the main event."""
    try:
        validate_generate_request(req)
    except ValueError as e:
        raise HTTPException(400, str(e))

    queue_mgr = services.queue_mgr
    if queue_mgr is None:
        raise HTTPException(status_code=503, detail="Queue manager is not initialized")

    try:
        job = await queue_mgr.submit(JobType.GENERATE, {
            "model_id": req.model_id,
            "prompt": req.prompt,
            "negative_prompt": req.negative_prompt,
            "width": req.width,
            "height": req.height,
            "steps": req.steps,
            "guidance_scale": req.guidance_scale,
            "seed": req.seed,
            "pins": req.pins,
        })
        try:
            job = await queue_mgr.wait_for_job(job.id, timeout=600)
        except asyncio.TimeoutError:
            raise HTTPException(504, "Generation timed out (10 min)")
        if not job or job.status == JobStatus.FAILED:
            raise HTTPException(500, (job.error if job else None) or "Generation failed")
        r = job.result or {}
        return GenerateResponse(
            gallery_id=r.get("gallery_id", ""),
            image_url=r.get("image_url", ""),
            seed_used=r.get("seed_used", 0),
            time_seconds=r.get("time_seconds", 0),
            model_id=req.model_id,
            iterations_per_second=r.get("iterations_per_second", 0),
            peak_memory_mb=r.get("peak_memory_mb", 0),
            backend_name=r.get("backend_name", ""),
        )
    except ValueError as e:
        raise HTTPException(503, str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Generation failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

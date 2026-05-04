"""Queue REST routes and queue payload validation."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from flopsy.api.deps import get_services
from flopsy.api.gallery_paths import resolve_gallery_image
from flopsy.api.schemas import (
    CancelJobResponse,
    EnhanceRequest,
    FaceRestoreRequest,
    GenerateRequest,
    QueueJobDetailResponse,
    QueueResponse,
    SubmitJobRequest,
    SubmitJobResponse,
    UpscaleRequest,
    validate_generate_request,
    validation_detail,
)
from flopsy.app_services import AppServices
from flopsy.job_queue import JobType

router = APIRouter()


def validate_job_params(
    job_type: JobType,
    params: dict,
    *,
    gallery_dir: str | Path | None = None,
) -> dict:
    """Validate queue params with the same request models used by REST routes."""
    if job_type == JobType.GENERATE:
        parsed = GenerateRequest.model_validate(params)
        validate_generate_request(parsed)
        return parsed.model_dump()
    if job_type == JobType.UPSCALE:
        parsed = UpscaleRequest.model_validate(params)
        resolve_gallery_image(parsed.gallery_id, gallery_dir or Path.home() / ".flopsy" / "gallery")
        return parsed.model_dump()
    if job_type == JobType.FACE_RESTORE:
        parsed = FaceRestoreRequest.model_validate(params)
        resolve_gallery_image(parsed.gallery_id, gallery_dir or Path.home() / ".flopsy" / "gallery")
        return parsed.model_dump()
    if job_type == JobType.ENHANCE:
        parsed = EnhanceRequest.model_validate(params)
        resolve_gallery_image(parsed.gallery_id, gallery_dir or Path.home() / ".flopsy" / "gallery")
        return parsed.model_dump()
    raise ValueError(f"Unknown job type: {job_type.value}")


@router.post("/api/queue/submit", response_model=SubmitJobResponse)
async def submit_job(
    req: SubmitJobRequest,
    services: AppServices = Depends(get_services),
):
    """Submit a job to the queue. Returns immediately with job ID."""
    job_type = JobType(req.type)
    try:
        params = validate_job_params(
            job_type,
            req.params,
            gallery_dir=services.config.gallery_dir,
        )
    except ValidationError as e:
        raise HTTPException(400, validation_detail(e))
    except ValueError as e:
        raise HTTPException(400, str(e))

    try:
        job = await services.queue_mgr.submit(job_type, params, priority=req.priority)
    except ValueError as e:
        raise HTTPException(status_code=503, detail=str(e))

    snapshot = services.queue_mgr.get_queue_snapshot()
    position = next(
        (i for i, j in enumerate(snapshot) if j["id"] == job.id),
        len(snapshot) - 1,
    )

    return SubmitJobResponse(
        job_id=job.id,
        status=job.status.value,
        position=position,
    )


@router.get("/api/queue", response_model=QueueResponse)
async def get_queue(services: AppServices = Depends(get_services)):
    """Get all active jobs (queued + running)."""
    return QueueResponse(jobs=services.queue_mgr.get_queue_snapshot())


@router.get("/api/queue/history", response_model=QueueResponse)
async def get_queue_history(
    limit: int = 50,
    services: AppServices = Depends(get_services),
):
    """Get recent completed/failed/cancelled jobs."""
    return QueueResponse(jobs=services.queue_mgr.get_history(limit=limit))


@router.get("/api/queue/{job_id}", response_model=QueueJobDetailResponse)
async def get_job(job_id: str, services: AppServices = Depends(get_services)):
    """Get a specific job by ID."""
    job = services.queue_mgr.get_job(job_id)
    if not job:
        raise HTTPException(404, f"Job not found: {job_id}")
    return QueueJobDetailResponse(job=job.to_dict())


@router.post("/api/queue/{job_id}/cancel", response_model=CancelJobResponse)
async def cancel_job(job_id: str, services: AppServices = Depends(get_services)):
    """Cancel a queued or running job."""
    success = await services.queue_mgr.cancel(job_id)
    if not success:
        raise HTTPException(400, f"Cannot cancel job {job_id}")
    return CancelJobResponse(status="cancelled", job_id=job_id)

"""Upscale, face-restore, and enhance routes."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException

from flopsy.api.deps import get_services
from flopsy.api.gallery_paths import resolve_gallery_image
from flopsy.api.schemas import (
    EnhanceRequest,
    EnhanceResponse,
    FaceDownloadRequest,
    FACE_MODEL_DIR,
    FaceModelListResponse,
    FaceModelResponse,
    FaceRestoreRequest,
    FaceRestoreResponse,
    MODEL_INFO_FACE,
    UPSCALER_MODEL_DIR,
    UPSCALER_MODEL_INFO,
    UpscaleRequest,
    UpscaleResponse,
    UpscalerDownloadRequest,
    UpscalerModelListResponse,
    UpscalerModelResponse,
    VALID_FACE_MODELS,
    VALID_UPSCALER_MODELS,
)
from flopsy.app_services import AppServices
from flopsy.job_queue import JobStatus, JobType

router = APIRouter()


@router.post("/api/upscale", response_model=UpscaleResponse)
async def upscale_image(
    req: UpscaleRequest,
    services: AppServices = Depends(get_services),
):
    """Upscale a gallery image via the job queue."""
    resolve_gallery_image(req.gallery_id, services.config.gallery_dir)

    job = await services.queue_mgr.submit(JobType.UPSCALE, {
        "gallery_id": req.gallery_id,
        "scale": req.scale,
        "model": req.model,
    })
    try:
        job = await services.queue_mgr.wait_for_job(job.id, timeout=300)
    except asyncio.TimeoutError:
        raise HTTPException(504, "Upscale timed out")
    if not job or job.status == JobStatus.FAILED:
        raise HTTPException(500, (job.error if job else None) or "Upscale failed")
    r = job.result or {}
    return UpscaleResponse(
        output_path=r.get("output_path", ""),
        original_size=r.get("original_size", [0, 0]),
        upscaled_size=r.get("upscaled_size", [0, 0]),
        scale_factor=r.get("scale_factor", 0),
        model=r.get("model", ""),
        time_seconds=r.get("time_seconds", 0),
    )


@router.get("/api/upscale/models", response_model=UpscalerModelListResponse)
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


@router.post("/api/upscale/download")
async def download_upscaler_model(req: UpscalerDownloadRequest):
    """Pre-download an upscaler model without loading it."""
    from flopsy.upscaler import UpscalerModel as UM, download_model

    model_key = UM(req.model)
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, download_model, model_key)
    return {"status": "downloaded", "model": req.model}


@router.post("/api/face-restore", response_model=FaceRestoreResponse)
async def face_restore(
    req: FaceRestoreRequest,
    services: AppServices = Depends(get_services),
):
    """Restore faces in a gallery image via the job queue."""
    resolve_gallery_image(req.gallery_id, services.config.gallery_dir)

    job = await services.queue_mgr.submit(JobType.FACE_RESTORE, {
        "gallery_id": req.gallery_id,
        "model": req.model,
        "only_center_face": req.only_center_face,
        "weight": req.weight,
    })
    try:
        job = await services.queue_mgr.wait_for_job(job.id, timeout=300)
    except asyncio.TimeoutError:
        raise HTTPException(504, "Face restore timed out")
    if not job or job.status == JobStatus.FAILED:
        raise HTTPException(500, (job.error if job else None) or "Face restore failed")
    r = job.result or {}
    return FaceRestoreResponse(
        output_path=r.get("output_path", ""),
        original_size=r.get("original_size", [0, 0]),
        output_size=r.get("output_size", [0, 0]),
        num_faces_detected=r.get("num_faces_detected", 0),
        num_faces_restored=r.get("num_faces_restored", 0),
        model=r.get("model", ""),
        time_seconds=r.get("time_seconds", 0),
    )


@router.get("/api/face-restore/models", response_model=FaceModelListResponse)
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


@router.post("/api/face-restore/download")
async def download_face_model_endpoint(req: FaceDownloadRequest):
    """Pre-download a face restoration model."""
    from flopsy.face_restore import FaceRestoreModel as FRM, download_face_model

    model_key = FRM(req.model)
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, download_face_model, model_key)
    return {"status": "downloaded", "model": req.model}


@router.post("/api/enhance", response_model=EnhanceResponse)
async def enhance_image(
    req: EnhanceRequest,
    services: AppServices = Depends(get_services),
):
    """One-click enhance via the job queue."""
    resolve_gallery_image(req.gallery_id, services.config.gallery_dir)

    job = await services.queue_mgr.submit(JobType.ENHANCE, {
        "gallery_id": req.gallery_id,
        "scale": req.scale,
        "upscaler_model": req.upscaler_model,
        "face_model": req.face_model,
        "face_weight": req.face_weight,
        "only_center_face": req.only_center_face,
        "skip_face_restore": req.skip_face_restore,
        "skip_upscale": req.skip_upscale,
    })
    try:
        job = await services.queue_mgr.wait_for_job(job.id, timeout=600)
    except asyncio.TimeoutError:
        raise HTTPException(504, "Enhance timed out")
    if not job or job.status == JobStatus.FAILED:
        raise HTTPException(500, (job.error if job else None) or "Enhance failed")
    r = job.result or {}
    return EnhanceResponse(
        output_path=r.get("output_path", ""),
        original_size=r.get("original_size", [0, 0]),
        output_size=r.get("output_size", [0, 0]),
        faces_restored=r.get("faces_restored", 0),
        face_restore_time=r.get("face_restore_time"),
        upscale_time=r.get("upscale_time"),
        total_time=r.get("total_time", 0),
        face_model_used=r.get("face_model_used"),
        upscaler_model_used=r.get("upscaler_model_used"),
    )

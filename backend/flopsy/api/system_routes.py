"""System health and hardware routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from flopsy.api.deps import get_services
from flopsy.app_services import AppServices

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    version: str


class GPUResponse(BaseModel):
    name: str
    vram_mb: int
    accelerator: str
    compute_capability: str | None


class HardwareResponse(BaseModel):
    os: str
    arch: str
    ram_mb: int
    gpus: list[GPUResponse]
    recommended_accelerator: str
    has_gpu: bool
    best_vram_mb: int
    available_backends: list[str]


@router.get("/api/health", response_model=HealthResponse)
async def health():
    return HealthResponse(status="ok", version="0.1.0")


@router.get("/api/hardware", response_model=HardwareResponse)
async def get_hardware(services: AppServices = Depends(get_services)):
    """Return detected hardware profile — the frontend uses this everywhere."""
    profile = services.hw_profile
    return HardwareResponse(
        os=profile.os,
        arch=profile.arch,
        ram_mb=profile.ram_mb,
        gpus=[
            {
                "name": gpu.name,
                "vram_mb": gpu.vram_mb,
                "accelerator": gpu.accelerator.value,
                "compute_capability": gpu.compute_capability,
            }
            for gpu in profile.gpus
        ],
        recommended_accelerator=profile.recommended_accelerator.value,
        has_gpu=profile.has_gpu,
        best_vram_mb=profile.best_vram_mb,
        available_backends=services.available_backends or [],
    )

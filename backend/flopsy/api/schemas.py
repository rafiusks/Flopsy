"""Shared API request/response schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError, field_validator, model_validator

from flopsy.job_queue import JobType


class GenerateRequest(BaseModel):
    model_id: str
    prompt: str
    negative_prompt: str = ""
    width: int = 512
    height: int = 512
    steps: int = 20
    guidance_scale: float = 7.5
    seed: int | None = None
    pins: dict[str, str] | None = None


def validate_generate_request(req: GenerateRequest) -> None:
    """Shared validation for all generation entrypoints."""
    if req.width < 128 or req.width > 2048 or req.height < 128 or req.height > 2048:
        raise ValueError("Width and height must be between 128-2048")
    if req.steps < 1 or req.steps > 150:
        raise ValueError("Steps must be between 1-150")
    if req.guidance_scale < 0 or req.guidance_scale > 30:
        raise ValueError("Guidance scale must be between 0-30")


def validation_detail(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Invalid request"
    first = errors[0]
    loc = ".".join(str(part) for part in first.get("loc", ()))
    msg = first.get("msg", "Invalid value")
    return f"{loc}: {msg}" if loc else msg


class GenerateResponse(BaseModel):
    gallery_id: str
    image_url: str
    seed_used: int
    time_seconds: float
    model_id: str
    iterations_per_second: float = 0.0
    peak_memory_mb: int = 0
    backend_name: str = ""


class SubmitJobRequest(BaseModel):
    type: str
    params: dict
    priority: int = 10

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        valid = {t.value for t in JobType}
        if v not in valid:
            raise ValueError(f"Unknown job type '{v}'. Valid: {sorted(valid)}")
        return v

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: int) -> int:
        if not 0 <= v <= 100:
            raise ValueError("Priority must be between 0 and 100")
        return v


class SubmitJobResponse(BaseModel):
    job_id: str
    status: str
    position: int


class QueueJobResponse(BaseModel):
    id: str
    type: str
    status: str
    params: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    created_at: str
    started_at: str | None
    completed_at: str | None
    current_step: int
    total_steps: int
    preview_b64: str | None
    priority: int
    time_seconds: float | None


class QueueResponse(BaseModel):
    jobs: list[QueueJobResponse]


class QueueJobDetailResponse(BaseModel):
    job: QueueJobResponse


class CancelJobResponse(BaseModel):
    status: str
    job_id: str


try:
    from flopsy.upscaler import (
        MODEL_INFO as UPSCALER_MODEL_INFO,
        UPSCALER_MODEL_DIR,
        UpscalerModel,
    )

    VALID_UPSCALER_MODELS = {m.value for m in UpscalerModel}
except ImportError:
    UPSCALER_MODEL_INFO = {}
    UPSCALER_MODEL_DIR = None
    VALID_UPSCALER_MODELS = set()


try:
    from flopsy.face_restore import FACE_MODEL_DIR, MODEL_INFO_FACE, FaceRestoreModel

    VALID_FACE_MODELS = {m.value for m in FaceRestoreModel}
except ImportError:
    FACE_MODEL_DIR = None
    MODEL_INFO_FACE = {}
    VALID_FACE_MODELS = set()


class UpscaleRequest(BaseModel):
    gallery_id: str
    scale: int = 4
    model: str = "realesrgan-x4plus"

    @field_validator("scale")
    @classmethod
    def validate_scale(cls, v: int) -> int:
        if v not in (2, 4, 8):
            raise ValueError("Scale must be 2, 4, or 8")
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


class UpscalerModelResponse(BaseModel):
    id: str
    name: str
    description: str
    native_scale: int
    size_mb: int
    is_downloaded: bool


class UpscalerModelListResponse(BaseModel):
    models: list[UpscalerModelResponse]


class UpscalerDownloadRequest(BaseModel):
    model: str = "realesrgan-x4plus"

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if VALID_UPSCALER_MODELS and v not in VALID_UPSCALER_MODELS:
            raise ValueError(f"Unknown model '{v}'. Valid: {sorted(VALID_UPSCALER_MODELS)}")
        return v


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


class FaceModelResponse(BaseModel):
    id: str
    name: str
    description: str
    size_mb: int
    detection_model_size_mb: int
    is_downloaded: bool


class FaceModelListResponse(BaseModel):
    models: list[FaceModelResponse]


class FaceDownloadRequest(BaseModel):
    model: str = "gfpgan-v1.4"

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if VALID_FACE_MODELS and v not in VALID_FACE_MODELS:
            raise ValueError(f"Unknown model '{v}'. Valid: {sorted(VALID_FACE_MODELS)}")
        return v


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
        if v not in (2, 4, 8):
            raise ValueError("Scale must be 2, 4, or 8")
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

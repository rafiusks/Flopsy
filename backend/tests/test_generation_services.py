from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from flopsy.engine import (
    BackendMetrics,
    GenerationRequest,
    GenerationResult,
    RawGenerationResult,
)
from flopsy.gallery_service import GalleryService
from flopsy.generation_job_service import GenerationJobService, QueueGenerationResult
from flopsy.generation_orchestrator import (
    GenerationOrchestrator,
    GenerationPersistenceService,
)
from flopsy.model_policy import (
    apply_fast_generation_policy,
    clamp_resolution,
    ui_arch_to_pipeline_type,
)
from flopsy.prompt_service import expand_generation_prompts


def test_model_policy_collapses_ui_architectures() -> None:
    assert ui_arch_to_pipeline_type("sd15") == "sd"
    assert ui_arch_to_pipeline_type("pony") == "sdxl"
    assert ui_arch_to_pipeline_type("z-image") == "zimage"
    assert ui_arch_to_pipeline_type("flux") == "flux"


def test_prompt_expansion_applies_variables_pins_and_seeded_wildcards() -> None:
    prompt, negative = expand_generation_prompts(
        "$subject wearing {red|blue}",
        "{noisy|blurry}",
        variables={"subject": ["cat", "dog"]},
        pins={"subject": "dog"},
        seed=123,
    )

    assert prompt.startswith("dog wearing ")
    assert negative in {"noisy", "blurry"}


@dataclass
class _Request:
    prompt: str = "prompt"
    negative_prompt: str = ""
    model_id: str = "model"
    width: int = 512
    height: int = 512
    steps: int = 20
    guidance_scale: float = 7.5


@dataclass
class _Metrics:
    time_seconds: float = 1.25
    iterations_per_second: float = 2.5
    peak_memory_mb: int = 123
    backend_name: str = "test-backend"


def test_gallery_service_saves_image_and_metadata(tmp_path: Path) -> None:
    service = GalleryService(tmp_path)
    image = Image.new("RGB", (8, 8), color="white")

    gallery_id = service.save_generation(image, _Request(), 42, _Metrics())

    image_path = tmp_path / f"{gallery_id}.png"
    meta_path = tmp_path / f"{gallery_id}.json"
    assert image_path.exists()
    assert '"seed": 42' in meta_path.read_text()
    assert '"backend_name": "test-backend"' in meta_path.read_text()


def test_gallery_service_saves_postprocess_image_and_metadata(tmp_path: Path) -> None:
    service = GalleryService(tmp_path)
    source = Image.new("RGB", (8, 8), color="white")
    source_id = service.save_generation(source, _Request(), 42, _Metrics())

    result = service.save_postprocess(
        image=Image.new("RGB", (16, 16), color="blue"),
        source_gallery_id=source_id,
        operation="upscale-2x",
        filename_suffix="upscaled_2x",
        extra_meta={"time_seconds": 0.5, "upscale_scale": 2},
    )

    assert result.gallery_id.startswith(f"{source_id}_upscaled_2x_")
    assert result.image_path.exists()
    meta = (tmp_path / f"{result.gallery_id}.json").read_text()
    assert f'"source_id": "{source_id}"' in meta
    assert '"backend_name": "upscale-2x"' in meta
    assert '"upscale_scale": 2' in meta


def test_generation_persistence_service_saves_image_and_metadata(tmp_path: Path) -> None:
    gallery = GalleryService(tmp_path)
    image = Image.new("RGB", (64, 64), color="red")
    request = GenerationRequest(
        model_id="test/model",
        prompt="a red square",
        width=64,
        height=64,
    )
    metrics = BackendMetrics(
        time_seconds=1.5,
        iterations_per_second=13.3,
        peak_memory_mb=2048,
        backend_name="diffusers-mps",
    )

    gallery_id = GenerationPersistenceService(gallery).save_generation(
        image,
        request,
        42,
        metrics,
    )

    assert (tmp_path / f"{gallery_id}.png").exists()
    meta = (tmp_path / f"{gallery_id}.json").read_text()
    assert '"prompt": "a red square"' in meta
    assert '"model_id": "test/model"' in meta
    assert '"seed": 42' in meta
    assert '"backend_name": "diffusers-mps"' in meta


def test_model_policy_applies_fast_generation_and_resolution_limits() -> None:
    request = GenerationRequest(
        model_id="model",
        prompt="prompt",
        negative_prompt="negative",
        width=2048,
        height=1152,
        steps=30,
        guidance_scale=7.5,
    )

    apply_fast_generation_policy(
        request,
        is_fast_gen=True,
        lcm_active=False,
        pipeline_type="zimage",
    )
    clamped = clamp_resolution(request, {"native": 1024, "max": 1024})

    assert request.guidance_scale == 0.0
    assert request.negative_prompt == ""
    assert request.steps == 9
    assert request.width == 1024
    assert request.height == 1024
    assert clamped is True


def test_queue_generation_result_preserves_payload_shape() -> None:
    result = QueueGenerationResult.from_engine_result(
        GenerationResult(
            image_base64="",
            seed_used=123,
            time_seconds=1.5,
            model_id="model",
            gallery_id="gallery-id",
            iterations_per_second=2.5,
            peak_memory_mb=512,
            backend_name="fake",
        )
    )

    assert result.to_dict() == {
        "gallery_id": "gallery-id",
        "image_url": "/api/gallery/gallery-id/image",
        "seed_used": 123,
        "time_seconds": 1.5,
        "iterations_per_second": 2.5,
        "peak_memory_mb": 512,
        "backend_name": "fake",
    }


class _GenerationEngine:
    def __init__(self) -> None:
        self.request = None
        self.callback = None

    def generate(self, request, step_callback=None):
        self.request = request
        self.callback = step_callback
        if step_callback:
            step_callback(1, 2, None)
        return GenerationResult(
            image_base64="",
            seed_used=42,
            time_seconds=0.75,
            model_id=request.model_id,
            gallery_id="generated",
            iterations_per_second=4.0,
            peak_memory_mb=256,
            backend_name="fake",
        )


def test_generation_job_service_builds_request_and_result_payload() -> None:
    engine = _GenerationEngine()
    steps = []

    result = GenerationJobService(engine).run(
        {
            "model_id": "model",
            "prompt": "prompt",
            "negative_prompt": "negative",
            "width": 640,
            "height": 512,
            "steps": 12,
            "guidance_scale": 6.5,
            "seed": 42,
        },
        step_callback=lambda current, total, preview=None: steps.append(
            (current, total)
        ),
    )

    assert engine.request.model_id == "model"
    assert engine.request.prompt == "prompt"
    assert engine.request.width == 640
    assert engine.request.height == 512
    assert engine.request.steps == 12
    assert steps == [(1, 2)]
    assert result.to_dict()["gallery_id"] == "generated"


class _Library:
    def snapshot(self):
        return {"subject": ["cat", "dog"]}


class _RawEngine:
    def __init__(self, gallery_dir: Path) -> None:
        self.gallery_dir = gallery_dir
        self.gallery = GalleryService(gallery_dir)
        self._library = _Library()
        self.prepared = []
        self.raw_requests = []
        self.upscale_calls = []

    @property
    def lcm_active(self) -> bool:
        return False

    def prepare_generation_backend(self, model_id: str) -> None:
        self.prepared.append(model_id)

    def _get_featured_model_meta(self, model_id: str):
        return SimpleNamespace(fast_gen=True)

    def get_pipeline_type(self) -> str:
        return "zimage"

    def _detect_pipeline_type(self, model_id: str) -> str:
        return "zimage"

    def get_resolution_limits(self, model_id: str) -> dict[str, int]:
        return {"native": 1024, "max": 1024}

    def generate_raw(self, request, *, seed: int, step_callback=None):
        self.raw_requests.append((request, seed))
        return RawGenerationResult(
            image=Image.new("RGB", (request.width, request.height), color="green"),
            metrics=BackendMetrics(
                time_seconds=0.5,
                iterations_per_second=3.0,
                peak_memory_mb=128,
                backend_name="fake",
            ),
        )

    def upscale_image(self, image, scale: int, model: str):
        self.upscale_calls.append((image.size, scale, model))
        return SimpleNamespace(
            image=image.resize((image.size[0] * scale, image.size[1] * scale)),
            upscaled_size=(image.size[0] * scale, image.size[1] * scale),
            time_seconds=0.2,
        )


def test_generation_orchestrator_applies_policy_prompt_gallery_and_auto_upscale(
    tmp_path: Path,
) -> None:
    engine = _RawEngine(tmp_path)
    request = GenerationRequest(
        model_id="model",
        prompt="$subject wearing {red|blue}",
        negative_prompt="negative",
        width=2048,
        height=1152,
        steps=30,
        guidance_scale=7.5,
        seed=123,
        pins={"subject": "dog"},
        auto_upscale=2,
        upscaler_model="fake-upscaler",
    )

    result = GenerationOrchestrator(engine).generate(request)

    assert engine.prepared == ["model"]
    assert request.prompt.startswith("dog wearing ")
    assert request.negative_prompt == ""
    assert request.guidance_scale == 0.0
    assert request.steps == 9
    assert request.width == 1024
    assert request.height == 1024
    assert result.gallery_id
    assert result.seed_used == 123
    assert result.backend_name == "fake"
    assert engine.upscale_calls == [((1024, 1024), 2, "fake-upscaler")]
    assert (tmp_path / f"{result.gallery_id}.png").exists()
    assert list(tmp_path.glob(f"{result.gallery_id}_upscaled_2x_*.png"))

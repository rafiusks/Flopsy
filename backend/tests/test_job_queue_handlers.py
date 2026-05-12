import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from PIL import Image

from flopsy.enhance_job_handler import EnhanceJobHandler
from flopsy.face_restore_job_handler import FaceRestoreJobHandler
from flopsy.gallery_service import GalleryService
from flopsy.generation_job_handler import GenerationJobHandler
from flopsy.job_queue import Job, JobStatus, JobType, QueueManager
from flopsy.upscale_job_handler import UpscaleJobHandler


class _Store:
    def __init__(self) -> None:
        self.saved = []

    def recover_crashed_jobs(self) -> None:
        pass

    def save_job(self, job) -> None:
        self.saved.append(job.to_dict())

    def load_recent(self, limit: int = 50):
        return []


@pytest.mark.asyncio
async def test_queue_dispatches_registered_handler(tmp_path) -> None:
    store = _Store()
    queue = QueueManager(engine=SimpleNamespace(gallery_dir=tmp_path), store=store)

    async def handler(job, loop: asyncio.AbstractEventLoop) -> None:
        job.result = {"handled": True}

    queue.register_handler(JobType.GENERATE, handler)
    await queue.start()
    try:
        job = await queue.submit(JobType.GENERATE, {})
        completed = await queue.wait_for_job(job.id, timeout=1)
    finally:
        await queue.shutdown()

    assert completed.status == JobStatus.COMPLETED
    assert completed.result == {"handled": True}


class _FakeEngine:
    def __init__(self, gallery_dir) -> None:
        self.gallery_dir = gallery_dir
        self.generate_request = None
        self.upscale_calls = []
        self.face_calls = []

    def generate(self, request, step_callback=None):
        self.generate_request = request
        if step_callback:
            step_callback(5, 5, Image.new("RGB", (8, 8), "blue"))
        return SimpleNamespace(
            gallery_id="generated",
            seed_used=123,
            time_seconds=1.25,
            iterations_per_second=2.5,
            peak_memory_mb=512,
            backend_name="fake",
        )

    def upscale_image(self, image, scale=4, model="realesrgan-x4plus"):
        self.upscale_calls.append({"size": image.size, "scale": scale, "model": model})
        output = image.resize((image.size[0] * scale, image.size[1] * scale))
        return SimpleNamespace(
            image=output,
            original_size=image.size,
            upscaled_size=output.size,
            scale_factor=scale,
            model_name=model,
            time_seconds=0.5,
        )

    def restore_faces(
        self,
        image,
        model="gfpgan-v1.4",
        only_center_face=False,
        weight=0.5,
        use_bg_upsampler=True,
    ):
        self.face_calls.append(
            {
                "size": image.size,
                "model": model,
                "only_center_face": only_center_face,
                "weight": weight,
                "use_bg_upsampler": use_bg_upsampler,
            }
        )
        return SimpleNamespace(
            image=image.copy(),
            original_size=image.size,
            output_size=image.size,
            num_faces_detected=2,
            num_faces_restored=1,
            model_name=model,
            time_seconds=0.3,
        )


def _source_gallery_image(tmp_path):
    gallery_dir = tmp_path / "gallery"
    gallery_dir.mkdir()
    image_path = gallery_dir / "source.png"
    Image.new("RGB", (10, 6), "red").save(image_path)
    (gallery_dir / "source.json").write_text(
        '{"prompt":"p","negative_prompt":"n","model_id":"m","steps":8,'
        '"guidance_scale":6,"seed":42}'
    )
    return gallery_dir


def _broadcast_recorder(broadcasts):
    async def broadcast(job, event):
        broadcasts.append((event, job.to_dict()))

    return broadcast


@pytest.mark.asyncio
async def test_generate_handler_sets_progress_and_result(tmp_path) -> None:
    engine = _FakeEngine(tmp_path)
    broadcasts = []
    executor = ThreadPoolExecutor(max_workers=1)
    handler = GenerationJobHandler(
        engine,
        executor,
        {},
        _broadcast_recorder(broadcasts),
    )
    queued = Job(type=JobType.GENERATE, params={"model_id": "m", "prompt": "p"})

    try:
        await handler.handle(queued, asyncio.get_running_loop())
        await asyncio.sleep(0)
    finally:
        executor.shutdown(wait=False)

    assert engine.generate_request.model_id == "m"
    assert queued.current_step == 5
    assert queued.total_steps == 5
    assert queued.preview_b64 is None
    assert queued.result == {
        "gallery_id": "generated",
        "image_url": "/api/gallery/generated/image",
        "seed_used": 123,
        "time_seconds": 1.25,
        "iterations_per_second": 2.5,
        "peak_memory_mb": 512,
        "backend_name": "fake",
    }
    assert [event for event, _ in broadcasts] == ["step"]


@pytest.mark.asyncio
async def test_upscale_handler_saves_output_and_metadata(tmp_path) -> None:
    gallery_dir = _source_gallery_image(tmp_path)
    engine = _FakeEngine(gallery_dir)
    executor = ThreadPoolExecutor(max_workers=1)
    handler = UpscaleJobHandler(engine, executor, GalleryService(gallery_dir))
    job = Job(
        type=JobType.UPSCALE,
        params={
            "gallery_id": "source",
            "scale": 2,
            "model": "fake-upscaler",
        },
    )

    try:
        await handler.handle(job, asyncio.get_running_loop())
    finally:
        executor.shutdown(wait=False)

    assert job.result["gallery_id"].startswith("source_upscaled_2x_")
    assert job.result["original_size"] == [10, 6]
    assert job.result["upscaled_size"] == [20, 12]
    assert job.result["model"] == "fake-upscaler"
    meta_path = gallery_dir / f"{job.result['gallery_id']}.json"
    assert meta_path.exists()
    assert '"source_id": "source"' in meta_path.read_text()


@pytest.mark.asyncio
async def test_face_restore_handler_saves_output_and_metadata(tmp_path) -> None:
    gallery_dir = _source_gallery_image(tmp_path)
    engine = _FakeEngine(gallery_dir)
    executor = ThreadPoolExecutor(max_workers=1)
    handler = FaceRestoreJobHandler(engine, executor, GalleryService(gallery_dir))
    job = Job(
        type=JobType.FACE_RESTORE,
        params={
            "gallery_id": "source",
            "model": "fake-face",
            "only_center_face": True,
            "weight": 0.7,
        },
    )

    try:
        await handler.handle(job, asyncio.get_running_loop())
    finally:
        executor.shutdown(wait=False)

    assert engine.face_calls[0]["model"] == "fake-face"
    assert engine.face_calls[0]["only_center_face"] is True
    assert engine.face_calls[0]["weight"] == 0.7
    assert job.result["gallery_id"].startswith("source_facefix_")
    assert job.result["original_size"] == [10, 6]
    assert job.result["output_size"] == [10, 6]
    assert job.result["num_faces_detected"] == 2
    assert job.result["num_faces_restored"] == 1
    meta_path = gallery_dir / f"{job.result['gallery_id']}.json"
    assert meta_path.exists()
    assert '"backend_name": "face-restore"' in meta_path.read_text()


@pytest.mark.asyncio
async def test_enhance_handler_runs_face_restore_then_upscale(tmp_path) -> None:
    gallery_dir = _source_gallery_image(tmp_path)
    engine = _FakeEngine(gallery_dir)
    executor = ThreadPoolExecutor(max_workers=1)
    handler = EnhanceJobHandler(engine, executor, GalleryService(gallery_dir))
    job = Job(
        type=JobType.ENHANCE,
        params={
            "gallery_id": "source",
            "face_model": "fake-face",
            "upscaler_model": "fake-upscaler",
            "scale": 2,
        },
    )

    try:
        await handler.handle(job, asyncio.get_running_loop())
    finally:
        executor.shutdown(wait=False)

    assert engine.face_calls[0]["model"] == "fake-face"
    assert engine.face_calls[0]["use_bg_upsampler"] is False
    assert engine.upscale_calls[0]["model"] == "fake-upscaler"
    assert job.result["gallery_id"].startswith("source_enhanced_")
    assert job.result["original_size"] == [10, 6]
    assert job.result["output_size"] == [20, 12]
    assert job.result["faces_restored"] == 1

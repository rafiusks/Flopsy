"""Chat and GGUF model routes."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path
from uuid import uuid4

import psutil
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from flopsy.api.deps import get_services
from flopsy.app_services import AppServices
from flopsy.llm_server import LLMServer, LLMServerError
from flopsy.sources import DownloadStatus, DownloadTask, ModelSource

logger = logging.getLogger("flopsy")
router = APIRouter()


class ChatLoadRequest(BaseModel):
    filename: str


class ChatLoadResponse(BaseModel):
    status: str
    model: str


class ChatStatusResponse(BaseModel):
    available: bool
    server_running: bool
    loaded_model: str | None
    health: str


class ChatModelEntry(BaseModel):
    filename: str
    size_bytes: int
    status: str


class GGUFFileResponse(BaseModel):
    filename: str
    size_bytes: int
    ram_estimate_mb: int
    status: str


class GGUFFilesResponse(BaseModel):
    files: list[GGUFFileResponse]


class ChatDiscoverModel(BaseModel):
    id: str
    author: str | None
    downloads: int | None
    likes: int | None
    tags: list[str]
    pipeline_tag: str | None
    last_modified: str | None


class SystemRAMResponse(BaseModel):
    total_ram_mb: int
    available_ram_mb: int


class ChatDownloadRequest(BaseModel):
    repo_id: str
    filename: str


@router.get("/api/chat/status", response_model=ChatStatusResponse)
async def chat_status(request: Request):
    """Chat subsystem status."""
    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if not llm or not getattr(request.app.state, "llm_available", False):
        return ChatStatusResponse(available=False, server_running=False, loaded_model=None, health="error")
    if not llm.is_running:
        return ChatStatusResponse(available=True, server_running=False, loaded_model=None, health="error")

    health = "error"
    loaded_model = None
    try:
        health_result, models_resp = await asyncio.gather(
            llm.check_health(),
            llm.get_models(),
            return_exceptions=True,
        )
        if isinstance(health_result, str):
            health = health_result
        if isinstance(models_resp, dict):
            for m in models_resp.get("data", []):
                status_val = m.get("status", {})
                if isinstance(status_val, dict):
                    status_val = status_val.get("value", "")
                if status_val == "loaded":
                    loaded_model = m.get("id", "") + ".gguf"
                    break
        if loaded_model is None:
            loaded_model = llm.loaded_model
    except Exception:
        loaded_model = llm.loaded_model
    return ChatStatusResponse(
        available=True,
        server_running=True,
        loaded_model=loaded_model,
        health=health,
    )


@router.post("/api/chat/models/load", response_model=ChatLoadResponse)
async def chat_load_model(body: ChatLoadRequest, request: Request):
    """Load a GGUF model into llama-server."""
    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if not llm:
        raise HTTPException(status_code=503, detail="Chat not available -- llama-server not found")
    try:
        if not llm.is_running:
            await llm.start()
        await llm.load_model(body.filename)
    except LLMServerError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return ChatLoadResponse(status="loading", model=body.filename)


@router.post("/api/chat/models/unload")
async def chat_unload_model(request: Request):
    """Unload current chat model."""
    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if not llm or not llm.is_running:
        return {"status": "ok"}
    await llm.unload_model()
    return {"status": "ok"}


@router.get("/api/chat/models", response_model=list[ChatModelEntry])
async def chat_models(request: Request):
    """List available GGUF models from filesystem, enriched with load status."""
    gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"
    if not gguf_dir.exists():
        return []

    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    loaded = llm.loaded_model if llm and llm.is_running else None

    result = []
    for f in sorted(gguf_dir.glob("*.gguf")):
        safe_name = f.name.replace("<", "").replace(">", "").replace("&", "")
        result.append(ChatModelEntry(
            filename=safe_name,
            size_bytes=f.stat().st_size,
            status="loaded" if safe_name == loaded else "unloaded",
        ))
    return result


@router.get("/api/chat/gguf-files", response_model=GGUFFilesResponse)
async def chat_gguf_files(model_id: str):
    """List GGUF files in a HuggingFace repo with RAM estimates and status."""
    from huggingface_hub import list_repo_tree

    gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"

    def _list():
        available_mb = psutil.virtual_memory().available // (1024 * 1024)

        raw_files = []
        for item in list_repo_tree(model_id):
            if hasattr(item, "rfilename") and item.rfilename.endswith(".gguf"):
                size = getattr(item, "size", 0) or 0
                raw_files.append({
                    "filename": item.rfilename,
                    "size_bytes": size,
                    "ram_estimate_mb": round(size * 1.2 / 1024 / 1024) if size else 0,
                })
        raw_files.sort(key=lambda f: f["size_bytes"])

        recommended_filename = None
        q4km = [f for f in raw_files if "Q4_K_M" in f["filename"]]
        if q4km:
            recommended_filename = q4km[0]["filename"]
        else:
            fallback = [f for f in raw_files if "Q4" in f["filename"] or "Q5" in f["filename"]]
            if fallback:
                recommended_filename = fallback[0]["filename"]

        recommended_file = next((f for f in raw_files if f["filename"] == recommended_filename), None)
        recommended_fits = (
            recommended_file is not None
            and recommended_file["ram_estimate_mb"] + 4096 <= available_mb
        )

        files = []
        for f in raw_files:
            fname = f["filename"]
            est_mb = f["ram_estimate_mb"]
            local_path = gguf_dir / Path(fname).name
            if local_path.exists():
                status = "downloaded"
            elif fname == recommended_filename and recommended_fits:
                status = "recommended"
            elif est_mb + 4096 <= available_mb:
                status = "fits"
            elif est_mb <= available_mb:
                status = "tight"
            else:
                status = "too_large"
            files.append({
                "filename": fname,
                "size_bytes": f["size_bytes"],
                "ram_estimate_mb": est_mb,
                "status": status,
            })

        return {"files": files}

    try:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _list)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Could not list files: {e}")


_gguf_semaphore = asyncio.Semaphore(3)


class DownloadCancelled(Exception):
    """Raised inside _GGUFProgressTqdm.update() when the download is cancelled."""


class _GGUFProgressTqdm:
    """Minimal tqdm-compatible class for tracking GGUF download progress."""

    def __init__(self, **kwargs):
        self.total: int | None = kwargs.get("total")
        self.downloaded: int = 0
        self.task: DownloadTask | None = None
        self._start_time: float = time.time()

    def update(self, n: int = 1) -> None:
        self.downloaded += n
        if self.task is not None:
            if self.task._cancel or self.task._pause:
                raise DownloadCancelled("paused" if self.task._pause else "cancelled")
            self.task.downloaded_mb = round(self.downloaded / (1024 * 1024), 1)
            if self.total and self.total > 0:
                self.task.total_mb = round(self.total / (1024 * 1024), 1)
                self.task.progress = min(self.downloaded / self.total, 1.0)
            elapsed = time.time() - self._start_time
            if elapsed > 0:
                self.task.speed_mbps = round(
                    self.downloaded / (1024 * 1024) / elapsed, 2
                )

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


async def _do_gguf_download(
    repo_id: str, filename: str, download_id: str, task: DownloadTask
) -> None:
    """Background task: acquire semaphore, run hf_hub_download, update task."""
    gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True, exist_ok=True)
    target = gguf_dir / filename

    try:
        async with _gguf_semaphore:
            task.status = DownloadStatus.DOWNLOADING
            task.started_at = time.time()

            start_time = time.time()

            def _make_bound_tqdm(task_ref, t0):
                class _BoundTqdm(_GGUFProgressTqdm):
                    def __init__(self, **kw):
                        super().__init__(**kw)
                        self.task = task_ref
                        self._start_time = t0
                return _BoundTqdm

            from huggingface_hub import hf_hub_download

            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                lambda: hf_hub_download(
                    repo_id,
                    filename,
                    local_dir=str(gguf_dir),
                    tqdm_class=_make_bound_tqdm(task, start_time),
                ),
            )

            task.status = DownloadStatus.COMPLETED
            task.progress = 1.0
            task.completed_at = time.time()
            logger.info("GGUF download complete: %s", filename)

    except DownloadCancelled:
        if task._pause:
            task.status = DownloadStatus.CANCELLED
            task.completed_at = time.time()
            logger.info("GGUF download paused: %s", filename)
        else:
            import shutil

            hf_download_dir = gguf_dir / ".huggingface" / "download"
            if hf_download_dir.exists():
                shutil.rmtree(hf_download_dir, ignore_errors=True)
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass
            task.status = DownloadStatus.CANCELLED
            task.completed_at = time.time()
            logger.info("GGUF download cancelled: %s", filename)

    except Exception as e:
        task.status = DownloadStatus.FAILED
        task.error = str(e)
        task.completed_at = time.time()
        logger.error("GGUF download failed: %s -- %s", filename, e)


@router.post("/api/chat/download")
async def chat_download_gguf(
    body: ChatDownloadRequest,
    services: AppServices = Depends(get_services),
):
    """Download a single GGUF file from HuggingFace with progress tracking."""
    download_id = str(uuid4())
    gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True, exist_ok=True)
    target = gguf_dir / body.filename

    if target.exists():
        return {"download_id": download_id, "status": "exists", "filename": body.filename}

    key = f"gguf:{body.filename}"

    if key in services.download_mgr.active_downloads:
        existing = services.download_mgr.active_downloads[key]
        if existing.status in (DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING):
            return {
                "download_id": existing.model_id,
                "status": existing.status.value,
                "filename": body.filename,
            }

    task = DownloadTask(
        model_id=download_id,
        model_name=body.filename,
        source=ModelSource.HUGGINGFACE,
        status=DownloadStatus.QUEUED,
        current_file=body.filename,
    )
    services.download_mgr.active_downloads[key] = task

    asyncio.create_task(_do_gguf_download(body.repo_id, body.filename, download_id, task))

    return {"download_id": download_id, "status": "queued", "filename": body.filename}


@router.delete("/api/chat/download/{download_id}")
async def cancel_gguf_download(
    download_id: str,
    pause: bool = False,
    services: AppServices = Depends(get_services),
):
    """Cancel or pause an in-progress GGUF download by download_id."""
    for key, task in services.download_mgr.active_downloads.items():
        if task.model_id == download_id and key.startswith("gguf:"):
            if pause:
                task._pause = True
            else:
                task._cancel = True
            return {"status": "pausing" if pause else "cancelling", "download_id": download_id}
    raise HTTPException(status_code=404, detail="No active GGUF download with this ID")


_trending_cache: dict[str, object] = {"data": None, "expires": 0}
_TRENDING_TTL_SECONDS = 60 * 10


@router.get("/api/chat/discover", response_model=list[ChatDiscoverModel])
async def chat_discover(q: str | None = None):
    """Discover GGUF models on HuggingFace. Empty q returns trending."""
    from huggingface_hub import HfApi

    is_trending = not q

    if is_trending and time.time() < _trending_cache["expires"]:
        return _trending_cache["data"]

    def _search():
        api = HfApi()
        kwargs: dict = {"filter": "gguf", "sort": "downloads", "limit": 20}
        if q:
            kwargs["search"] = q
        models = []
        for m in api.list_models(**kwargs):
            models.append(ChatDiscoverModel(
                id=m.id,
                author=m.author,
                downloads=m.downloads,
                likes=getattr(m, "likes", None),
                tags=list(m.tags) if m.tags else [],
                pipeline_tag=getattr(m, "pipeline_tag", None),
                last_modified=m.lastModified.isoformat() if getattr(m, "lastModified", None) else None,
            ))
        return models

    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, _search)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"HuggingFace API error: {e}")

    if is_trending:
        _trending_cache["data"] = result
        _trending_cache["expires"] = time.time() + _TRENDING_TTL_SECONDS

    return result


@router.get("/api/chat/system-ram", response_model=SystemRAMResponse)
async def chat_system_ram():
    """Return total and available system RAM in MB."""
    vm = psutil.virtual_memory()
    return SystemRAMResponse(
        total_ram_mb=vm.total // (1024 * 1024),
        available_ram_mb=vm.available // (1024 * 1024),
    )


@router.delete("/api/chat/models/{filename}")
async def chat_delete_model(filename: str, request: Request):
    """Delete a downloaded GGUF model file."""
    if not re.match(r"^[a-zA-Z0-9._-]+$", filename):
        raise HTTPException(status_code=400, detail="Invalid filename")

    gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"
    target = gguf_dir / filename
    if not target.exists():
        raise HTTPException(status_code=404, detail="Model not found")

    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if llm and llm.is_running and llm.loaded_model == filename:
        await llm.unload_model()

    target.unlink()
    return {"status": "deleted"}

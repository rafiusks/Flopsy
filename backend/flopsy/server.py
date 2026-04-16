"""
FastAPI server — the bridge between the Tauri frontend and the inference engine.

Runs as a sidecar process. The frontend talks to it over localhost HTTP.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uvicorn
import psutil
from typing import Literal
from uuid import uuid4
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
import aiohttp
from pydantic import BaseModel, Field

from pydantic import field_validator, model_validator

from flopsy.hardware import detect_hardware, SystemProfile, detect_available_backends
from flopsy.engine import InferenceEngine
from flopsy.sources import (
    HuggingFaceSource, CivitaiSource, DownloadManager,
    FEATURED_MODELS, RemoteModel, DownloadStatus, DownloadTask, ModelSource,
)
from flopsy.job_queue import QueueManager, JobType, JobStatus
from flopsy.utils import safe_model_name
from flopsy.job_store import JobStore
from flopsy.library import LibraryManager, LibraryFile, NotFoundError, NameCollisionError, SavedPromptSettings, atomic_write_json
from flopsy.log_stream import install_log_handler, register_client, unregister_client, get_backfill
from flopsy.llm_server import LLMServer, find_llama_server_binary, LLMServerError

logger = logging.getLogger("flopsy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")


# Strong refs for fire-and-forget asyncio tasks. Without this, tasks may be
# garbage collected mid-flight and exceptions surface only as
# "Task exception was never retrieved" at GC time. Pattern matches
# QueueManager._background_tasks.
_background_tasks: set[asyncio.Task] = set()


def _spawn_background(coro, *, name: str) -> asyncio.Task:
    """Track a background task and log any exception when it completes."""
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)

    def _on_done(t: asyncio.Task) -> None:
        _background_tasks.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.exception("Background task %s failed", name, exc_info=exc)

    task.add_done_callback(_on_done)
    return task


def get_library(request: Request) -> LibraryManager:
    """FastAPI dependency that returns the LibraryManager from app.state."""
    return request.app.state.library


# ── Global state ──────────────────────────────────────────────────

engine: InferenceEngine | None = None
hw_profile: SystemProfile | None = None
available_backends: list[str] = []
download_mgr: DownloadManager | None = None
hf_source: HuggingFaceSource | None = None
civitai_source: CivitaiSource | None = None
queue_mgr: QueueManager | None = None
job_store: JobStore | None = None

# In-memory cache for /api/sources/discover. Keyed by `()` because every
# filter and sort runs client-side. If you ever add backend-side filtering,
# you MUST include the filter args in the key or the cache will silently
# return wrong results.
_discover_cache: dict[tuple, tuple["DiscoverResponse", float]] = {}
_DISCOVER_TTL_SECONDS = 60 * 60  # 1 hour

# Module-level cache for /api/chat/discover trending results (empty query).
_trending_cache: dict[str, object] = {"data": None, "expires": 0}
_TRENDING_TTL_SECONDS = 60 * 10  # 10 minutes

# GGUF download concurrency limit + cancel exception
_gguf_semaphore = asyncio.Semaphore(3)


class DownloadCancelled(Exception):
    """Raised inside _GGUFProgressTqdm.update() when the download is cancelled."""
    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: detect hardware, initialize engine and job queue."""
    global engine, hw_profile, available_backends, download_mgr, hf_source, civitai_source
    global queue_mgr, job_store
    logger.info("Flopsy backend starting up...")
    install_log_handler(asyncio.get_running_loop())
    hw_profile = detect_hardware()
    available_backends = detect_available_backends()
    engine = InferenceEngine(profile=hw_profile)
    library = LibraryManager(Path.home() / ".flopsy" / "library.json")
    await library.load()
    app.state.library = library
    engine.set_library(library)
    download_mgr = DownloadManager()
    hf_source = HuggingFaceSource()
    civitai_source = CivitaiSource()

    # Initialize job queue
    job_store = JobStore()
    job_store.connect()
    job_store.delete_old_jobs(keep_days=30)
    queue_mgr = QueueManager(engine, job_store)
    await queue_mgr.start()

    # Initialize LLM chat subsystem
    llama_bin = find_llama_server_binary()
    app.state.llm_available = llama_bin is not None
    if llama_bin:
        gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"
        app.state.llm_server = LLMServer(models_dir=gguf_dir, binary_path=llama_bin)
        logger.info("llama-server binary found: %s", llama_bin)
    else:
        app.state.llm_server = None
        logger.info("llama-server not found — chat disabled")

    if app.state.llm_server:
        queue_mgr.set_llm_server(app.state.llm_server)

    logger.info(f"Platform: {hw_profile.os}/{hw_profile.arch}")
    logger.info(f"RAM: {hw_profile.ram_mb} MB")
    if hw_profile.has_gpu:
        for gpu in hw_profile.gpus:
            logger.info(f"GPU: {gpu.name} ({gpu.vram_mb} MB VRAM) [{gpu.accelerator.value}]")
    else:
        logger.info("No GPU detected — will use CPU (slower)")
    logger.info(f"Recommended accelerator: {hw_profile.recommended_accelerator.value}")
    yield
    if queue_mgr:
        await queue_mgr.shutdown()
    if job_store:
        job_store.close()
    if engine:
        engine.unload()
    if getattr(app.state, "llm_server", None) and app.state.llm_server.is_running:
        await app.state.llm_server.stop()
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
    available_backends: list[str]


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


class GenerateResponse(BaseModel):
    gallery_id: str
    image_url: str
    seed_used: int
    time_seconds: float
    model_id: str
    iterations_per_second: float = 0.0
    peak_memory_mb: int = 0
    backend_name: str = ""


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
        available_backends=available_backends,
    )


# ── Library: variables ────────────────────────────────────────────

class VariableResponse(BaseModel):
    id: str
    name: str
    values: list[str]
    created_at: int
    updated_at: int


class VariableListResponse(BaseModel):
    variables: list[VariableResponse]


class VariableCreateRequest(BaseModel):
    name: str
    values: list[str]

    @field_validator("values")
    @classmethod
    def values_not_empty(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("values must not be empty")
        return v


class VariableUpdateRequest(BaseModel):
    name: str | None = None
    values: list[str] | None = None


def _variable_to_response(v) -> VariableResponse:
    return VariableResponse.model_validate(v.model_dump())


@app.get("/api/library/variables", response_model=VariableListResponse)
async def list_variables(library: LibraryManager = Depends(get_library)):
    vars_ = await library.list_variables()
    return VariableListResponse(variables=[_variable_to_response(v) for v in vars_])


@app.post("/api/library/variables", response_model=VariableResponse, status_code=201)
async def create_variable(
    body: VariableCreateRequest,
    library: LibraryManager = Depends(get_library),
):
    try:
        v = await library.create_variable(name=body.name, values=body.values)
    except NameCollisionError as e:
        raise HTTPException(409, str(e))
    return _variable_to_response(v)


@app.patch("/api/library/variables/{var_id}", response_model=VariableResponse)
async def update_variable(
    var_id: str,
    body: VariableUpdateRequest,
    library: LibraryManager = Depends(get_library),
):
    patch = body.model_dump(exclude_unset=True)
    try:
        v = await library.update_variable(var_id, **patch)
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    except NameCollisionError as e:
        raise HTTPException(409, str(e))
    return _variable_to_response(v)


class VariableRenameRequest(BaseModel):
    new_name: str
    cascade: bool = True


class RenameResultResponse(BaseModel):
    variable_id: str
    old_name: str
    new_name: str
    updated_prompt_ids: list[str]


@app.post("/api/library/variables/{var_id}/rename", response_model=RenameResultResponse)
async def rename_variable(
    var_id: str,
    body: VariableRenameRequest,
    library: LibraryManager = Depends(get_library),
):
    target = await library.get_variable(var_id)
    if not target:
        raise HTTPException(404, f"Variable {var_id} not found")
    try:
        result = await library.rename_variable(
            target.name, body.new_name, cascade=body.cascade,
        )
    except NameCollisionError as e:
        raise HTTPException(409, str(e))
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return RenameResultResponse(
        variable_id=result.variable_id,
        old_name=result.old_name,
        new_name=result.new_name,
        updated_prompt_ids=result.updated_prompt_ids,
    )


@app.delete("/api/library/variables/{var_id}", status_code=204)
async def delete_variable(var_id: str, library: LibraryManager = Depends(get_library)):
    try:
        await library.delete_variable(var_id)
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    return Response(status_code=204)


# ── Library: saved prompts ────────────────────────────────────────

class SavedPromptResponse(BaseModel):
    id: str
    title: str
    prompt: str
    negative_prompt: str
    model_id: str
    settings: SavedPromptSettings
    created_at: int
    updated_at: int


class SavedPromptListResponse(BaseModel):
    prompts: list[SavedPromptResponse]


class SavedPromptCreateRequest(BaseModel):
    title: str
    prompt: str
    negative_prompt: str = ""
    model_id: str
    settings: SavedPromptSettings


class SavedPromptUpdateRequest(BaseModel):
    title: str | None = None
    prompt: str | None = None
    negative_prompt: str | None = None
    model_id: str | None = None
    settings: SavedPromptSettings | None = None


def _saved_prompt_to_response(sp) -> SavedPromptResponse:
    return SavedPromptResponse.model_validate(sp.model_dump())


@app.get("/api/library/prompts", response_model=SavedPromptListResponse)
async def list_saved_prompts(library: LibraryManager = Depends(get_library)):
    prompts = await library.list_saved_prompts()
    return SavedPromptListResponse(prompts=[_saved_prompt_to_response(sp) for sp in prompts])


@app.post("/api/library/prompts", response_model=SavedPromptResponse, status_code=201)
async def create_saved_prompt(
    body: SavedPromptCreateRequest,
    library: LibraryManager = Depends(get_library),
):
    sp = await library.create_saved_prompt(
        title=body.title,
        prompt=body.prompt,
        negative_prompt=body.negative_prompt,
        model_id=body.model_id,
        settings=body.settings,
    )
    return _saved_prompt_to_response(sp)


@app.patch("/api/library/prompts/{sp_id}", response_model=SavedPromptResponse)
async def update_saved_prompt(
    sp_id: str,
    body: SavedPromptUpdateRequest,
    library: LibraryManager = Depends(get_library),
):
    patch = body.model_dump(exclude_unset=True)
    if "settings" in patch and patch["settings"] is not None:
        patch["settings"] = SavedPromptSettings.model_validate(patch["settings"])
    try:
        sp = await library.update_saved_prompt(sp_id, **patch)
    except NotFoundError:
        raise HTTPException(404, f"Saved prompt {sp_id} not found")
    return _saved_prompt_to_response(sp)


@app.delete("/api/library/prompts/{sp_id}", status_code=204)
async def delete_saved_prompt(sp_id: str, library: LibraryManager = Depends(get_library)):
    try:
        await library.delete_saved_prompt(sp_id)
    except NotFoundError:
        raise HTTPException(404, f"Saved prompt {sp_id} not found")
    return Response(status_code=204)


# ── Library: import/export ─────────────────────────────────────


@app.get("/api/library/export")
async def export_library(library: LibraryManager = Depends(get_library)):
    return library.export_data()


class ImportRequest(BaseModel):
    mode: Literal["replace", "merge"]
    data: LibraryFile


class ImportConflict(BaseModel):
    kind: str
    original_name: str
    renamed_to: str
    reason: str


class ImportResultResponse(BaseModel):
    imported_variables: int
    imported_prompts: int
    conflicts: list[ImportConflict]


@app.post("/api/library/import", response_model=ImportResultResponse)
async def import_library(
    body: ImportRequest,
    library: LibraryManager = Depends(get_library),
):
    imported_vars, imported_prompts, conflicts = await library.import_library(
        mode=body.mode, data=body.data
    )
    return ImportResultResponse(
        imported_variables=imported_vars,
        imported_prompts=imported_prompts,
        conflicts=[ImportConflict(**c) for c in conflicts],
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
        logger.error(f"Generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws/generate")
async def ws_generate_legacy(websocket: WebSocket):
    """Legacy WebSocket generation endpoint.

    Internally submits a job to the queue and bridges the queue's
    broadcast events back to the legacy per-connection protocol.
    """
    await websocket.accept()

    try:
        data = await websocket.receive_json()
        if data.get("type") != "generate":
            await websocket.close(code=1008, reason="Expected generate request")
            return

        # Submit to queue
        params = {k: v for k, v in data.items() if k != "type"}
        try:
            job = await queue_mgr.submit(JobType.GENERATE, params)
        except ValueError as e:
            await websocket.send_json({"type": "error", "message": str(e)})
            return

        # Listen for cancel from client
        async def listener():
            try:
                while True:
                    msg = await websocket.receive_json()
                    if msg.get("type") == "cancel":
                        await queue_mgr.cancel(job.id)
                        break
            except (WebSocketDisconnect, Exception):
                await queue_mgr.cancel(job.id)

        listener_task = asyncio.create_task(listener())

        # Bridge: listen for queue broadcasts for this job and translate
        # to the legacy WebSocket protocol
        client_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        queue_mgr.register_ws_client(client_queue)

        try:
            while True:
                msg = await client_queue.get()
                if msg is None:
                    break

                # Only forward events for our job
                if msg["job"]["id"] != job.id:
                    continue

                event = msg["event"]
                job_data = msg["job"]

                if event == "started":
                    await websocket.send_json({"type": "generating"})
                elif event == "step":
                    step_msg = {
                        "type": "step",
                        "step": job_data["current_step"],
                        "total_steps": job_data["total_steps"],
                    }
                    if job_data.get("preview_b64"):
                        step_msg["preview"] = job_data["preview_b64"]
                    await websocket.send_json(step_msg)
                elif event == "completed":
                    result = job_data.get("result", {})
                    await websocket.send_json({
                        "type": "complete",
                        **result,
                    })
                    break
                elif event in ("failed", "cancelled"):
                    await websocket.send_json({
                        "type": "error" if event == "failed" else "cancelled",
                        "message": job_data.get("error", ""),
                    })
                    break
        finally:
            queue_mgr.unregister_ws_client(client_queue)
            listener_task.cancel()

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WebSocket error: {e}", exc_info=True)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


# ── Queue WebSocket ───────────────────────────────────────────────

@app.websocket("/ws/queue")
async def queue_ws(websocket: WebSocket):
    """Persistent WebSocket for job queue status updates.

    Client connects once, receives updates for all jobs.
    """
    await websocket.accept()

    client_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    queue_mgr.register_ws_client(client_queue)

    async def sender():
        try:
            while True:
                msg = await client_queue.get()
                if msg is None:
                    break
                await websocket.send_json(msg)
        except Exception:
            pass

    async def receiver():
        try:
            while True:
                data = await websocket.receive_json()
                msg_type = data.get("type")
                if msg_type == "cancel" and "job_id" in data:
                    await queue_mgr.cancel(data["job_id"])
                elif msg_type == "get_queue":
                    snapshot = queue_mgr.get_queue_snapshot()
                    await websocket.send_json({
                        "event": "queue_snapshot",
                        "jobs": snapshot,
                    })
        except Exception:
            pass

    sender_task = asyncio.create_task(sender())
    receiver_task = asyncio.create_task(receiver())

    try:
        # Send initial queue snapshot
        snapshot = queue_mgr.get_queue_snapshot()
        await websocket.send_json({
            "event": "queue_snapshot",
            "jobs": snapshot,
        })

        done, pending = await asyncio.wait(
            [sender_task, receiver_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
    finally:
        queue_mgr.unregister_ws_client(client_queue)
        try:
            client_queue.put_nowait(None)
        except asyncio.QueueFull:
            pass


# ── Log Stream WebSocket ─────────────────────────────────────────

@app.websocket("/ws/logs")
async def logs_ws(websocket: WebSocket):
    """Read-only WebSocket streaming backend log messages."""
    await websocket.accept()

    client_queue = register_client()

    try:
        # Send backfill of recent log history
        await websocket.send_json({"event": "backfill", "lines": get_backfill()})

        # Stream new log lines
        while True:
            line = await client_queue.get()
            if line is None:
                break
            await websocket.send_json({"event": "log", "line": line})
    except Exception:
        pass
    finally:
        unregister_client(client_queue)


# ── Chat WebSocket (SSE→WS proxy) ──────────────────────────────────

@app.websocket("/ws/chat")
async def chat_ws(websocket: WebSocket):
    """Streaming chat via WebSocket. Proxies to llama-server SSE."""
    await websocket.accept()

    llm: LLMServer | None = getattr(app.state, "llm_server", None)
    if not llm or not llm.is_running:
        await websocket.send_json({"event": "error", "message": "Chat server not running"})
        await websocket.close()
        return

    try:
        while True:
            # Wait for a chat request
            try:
                data = await websocket.receive_json()
            except Exception:
                break

            if data.get("event") == "cancel":
                continue

            messages = data.get("messages", [])
            if not messages:
                await websocket.send_json({"event": "error", "message": "No messages provided"})
                continue

            # Set up cancellation for this generation
            cancel_event = asyncio.Event()

            async def watch_cancel():
                try:
                    while True:
                        msg = await websocket.receive_json()
                        if msg.get("event") == "cancel":
                            cancel_event.set()
                            return
                except Exception:
                    cancel_event.set()

            cancel_task = asyncio.create_task(watch_cancel())

            # Build llama-server request
            payload = {
                "messages": messages,
                "stream": True,
            }
            if "temperature" in data:
                payload["temperature"] = data["temperature"]
            if "max_tokens" in data:
                payload["max_tokens"] = data["max_tokens"]
            if llm.loaded_model:
                payload["model"] = llm.loaded_model.removesuffix(".gguf")

            try:
                session = llm.get_session()
                async with session.post(
                    f"{llm.base_url}/v1/chat/completions",
                    json=payload,
                    headers=llm.auth_headers(),
                ) as resp:
                    if resp.status == 503:
                        await websocket.send_json({"event": "error", "message": "Model not loaded"})
                        continue
                    if resp.status != 200:
                        await websocket.send_json({"event": "error", "message": f"llama-server error: {resp.status}"})
                        continue

                    async for line_bytes in resp.content:
                        if cancel_event.is_set():
                            break
                        line = line_bytes.decode("utf-8", errors="replace").strip()
                        if not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices", [])
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta", {})
                        content = delta.get("content")
                        finish_reason = choice.get("finish_reason")
                        if content:
                            await websocket.send_json({"event": "token", "content": content})
                        if finish_reason:
                            usage = chunk.get("usage", {})
                            timings = chunk.get("timings", {})
                            tps = timings.get("predicted_per_second", 0)
                            await websocket.send_json({
                                "event": "done",
                                "usage": {
                                    "prompt_tokens": usage.get("prompt_tokens", 0),
                                    "completion_tokens": usage.get("completion_tokens", 0),
                                },
                                "timings": {"tokens_per_second": round(tps, 1)},
                            })
                            break

            except aiohttp.ClientError as e:
                await websocket.send_json({"event": "error", "message": f"Connection error: {e}"})

            finally:
                cancel_task.cancel()

            if cancel_event.is_set():
                await websocket.send_json({"event": "done", "usage": {}, "timings": {"tokens_per_second": 0}})

    except Exception:
        pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


# ── Queue REST endpoints ──────────────────────────────────────────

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


REQUIRED_PARAMS = {
    "generate": ["model_id", "prompt"],
    "upscale": ["gallery_id"],
    "face_restore": ["gallery_id"],
    "enhance": ["gallery_id"],
}


@app.post("/api/queue/submit", response_model=SubmitJobResponse)
async def submit_job(req: SubmitJobRequest):
    """Submit a job to the queue. Returns immediately with job ID."""
    # Validate required params per job type
    required = REQUIRED_PARAMS.get(req.type, [])
    missing = [k for k in required if k not in req.params]
    if missing:
        raise HTTPException(400, f"Missing required params for {req.type}: {missing}")

    job_type = JobType(req.type)
    try:
        job = await queue_mgr.submit(job_type, req.params, priority=req.priority)
    except ValueError as e:
        raise HTTPException(status_code=503, detail=str(e))

    snapshot = queue_mgr.get_queue_snapshot()
    position = next(
        (i for i, j in enumerate(snapshot) if j["id"] == job.id),
        len(snapshot) - 1,
    )

    return SubmitJobResponse(
        job_id=job.id,
        status=job.status.value,
        position=position,
    )


@app.get("/api/queue")
async def get_queue():
    """Get all active jobs (queued + running)."""
    return {"jobs": queue_mgr.get_queue_snapshot()}


@app.get("/api/queue/history")
async def get_queue_history(limit: int = 50):
    """Get recent completed/failed/cancelled jobs."""
    return {"jobs": queue_mgr.get_history(limit=limit)}


@app.get("/api/queue/{job_id}")
async def get_job(job_id: str):
    """Get a specific job by ID."""
    job = queue_mgr.get_job(job_id)
    if not job:
        raise HTTPException(404, f"Job not found: {job_id}")
    return {"job": job.to_dict()}


@app.post("/api/queue/{job_id}/cancel")
async def cancel_job(job_id: str):
    """Cancel a queued or running job."""
    success = await queue_mgr.cancel(job_id)
    if not success:
        raise HTTPException(400, f"Cannot cancel job {job_id}")
    return {"status": "cancelled", "job_id": job_id}


# ── Model management ─────────────────────────────────────────────

@app.post("/api/model/load")
async def load_model(model_id: str):
    """Pre-load a model so generation is faster."""
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            queue_mgr._gpu_executor, engine.load_model, model_id,
        )
        # Touch happens at the route layer, NOT inside engine.load_model,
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


@app.post("/api/model/unload")
async def unload_model():
    """Unload current model and free memory."""
    engine.unload()
    return {"status": "unloaded"}


@app.post("/api/benchmark/run")
async def run_benchmark_endpoint(model_id: str, runs: int = 3, resolution: str = "512x512", steps: int = 20):
    """Run a quick benchmark on a model. Returns timing results."""
    from flopsy.benchmark import run_benchmark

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


@app.post("/api/model/lcm")
async def enable_lcm_mode():
    """Enable LCM-LoRA on the currently loaded model."""
    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            queue_mgr._gpu_executor, engine.enable_lcm,
        )
        return result
    except Exception as e:
        raise HTTPException(400, str(e))


@app.delete("/api/model/lcm")
async def disable_lcm_mode():
    """Disable LCM-LoRA and restore normal generation."""
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        queue_mgr._gpu_executor, engine.disable_lcm,
    )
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

    _spawn_background(_run_coreml_optimization(model_id), name=f"coreml-optimize:{model_id}")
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
    # Metadata for Model Card
    license: str | None = None
    trigger_words: list[str] = Field(default_factory=list)
    model_type: str = "checkpoint"
    format: str | None = None
    base_model: str | None = None


class DiscoverResponse(BaseModel):
    models: list[RemoteModelResponse]
    sources_status: dict[str, str]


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


class LocalModelInfo(BaseModel):
    id: str
    path: str
    size_mb: int
    arch: str
    model_type: str
    format: str | None
    is_loaded: bool
    last_used_at: float | None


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
        license=m.license,
        trigger_words=list(m.trigger_words),
        model_type=m.model_type,
        format=m.format,
        base_model=m.base_model,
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
    from flopsy.sources import RegionBlockedError
    try:
        results = await civitai_source.search(q, limit=limit)
    except RegionBlockedError as e:
        raise HTTPException(451, str(e))
    return [_model_to_response(m) for m in results]


@app.get("/api/sources/discover", response_model=DiscoverResponse)
async def get_discover_models():
    """Merged Featured + popular HF + popular Civitai, deduped + cached 1h."""
    cache_key: tuple = ()
    cached = _discover_cache.get(cache_key)
    if cached and (time.time() - cached[1] < _DISCOVER_TTL_SECONDS):
        return cached[0]

    sources_status: dict[str, str] = {}

    # HF and Civitai are independent — fetch them concurrently. HF is sync so
    # it goes through the default executor; Civitai is async-native.
    loop = asyncio.get_running_loop()
    hf_result, civ_result = await asyncio.gather(
        loop.run_in_executor(None, hf_source.list_popular, 30),
        civitai_source.list_popular(limit=30),
        return_exceptions=True,
    )

    hf_models: list = []
    if isinstance(hf_result, BaseException):
        logger.warning("HF list_popular failed: %s", hf_result)
        sources_status["huggingface"] = f"error: {hf_result}"
    else:
        hf_models = hf_result
        sources_status["huggingface"] = "ok"

    civ_models: list = []
    if isinstance(civ_result, BaseException):
        logger.warning("Civitai list_popular failed: %s", civ_result)
        sources_status["civitai"] = f"error: {civ_result}"
    else:
        civ_models = civ_result
        sources_status["civitai"] = "ok"

    # Deprecation suppression: featured entries can self-hide when a fresher
    # competitor is trending. The featured registry entry may carry an optional
    # `deprecated_if_trending: list[str]` attribute.
    trending_ids = {m.id for m in hf_models} | {m.id for m in civ_models}
    featured_filtered = []
    for f in FEATURED_MODELS:
        deprecated_by = getattr(f, "deprecated_if_trending", None) or []
        if any(d in trending_ids for d in deprecated_by):
            continue
        featured_filtered.append(f)

    # Merge order: Featured first, then Civitai (closer to actual gen-user
    # demand), then HF. Dedupe by id.
    merged: list = []
    seen: set[str] = set()
    for m in featured_filtered + civ_models + hf_models:
        if m.id in seen:
            continue
        seen.add(m.id)
        merged.append(m)

    response = DiscoverResponse(
        models=[_model_to_response(m) for m in merged],
        sources_status=sources_status,
    )
    _discover_cache[cache_key] = (response, time.time())
    return response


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
        _spawn_background(
            download_mgr.download_civitai_model(model_id, download_url, model_name),
            name=f"download-civitai:{model_id}",
        )
    else:
        _spawn_background(
            download_mgr.download_hf_model(model_id, model_name, variant),
            name=f"download-hf:{model_id}",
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


@app.get("/api/models/local", response_model=list[LocalModelInfo])
async def list_local_models():
    """List all locally downloaded models with rich metadata."""
    current = engine.current_model_id if engine else None
    if current:
        # engine stores the original HF id ("Lykon/dreamshaper-8") but
        # DownloadManager rows use safe_model_name ("Lykon--dreamshaper-8"). Normalize
        # so the is_loaded flag actually matches.
        current = safe_model_name(current)
    return download_mgr.get_local_models(current_loaded_id=current)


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
README_CACHE_DIR = Path.home() / ".flopsy" / "cache" / "readmes"
README_CACHE_DIR.mkdir(parents=True, exist_ok=True)
README_CACHE_TTL_SECONDS = 7 * 86400

EXAMPLES_CACHE_DIR = Path.home() / ".flopsy" / "cache" / "example_urls"
EXAMPLES_CACHE_DIR.mkdir(parents=True, exist_ok=True)
EXAMPLES_CACHE_TTL_SECONDS = 7 * 86400
EXAMPLES_LIMIT = 6
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")


class ReadmeResponse(BaseModel):
    readme: str | None
    source: str
    cached: bool


class ExampleImage(BaseModel):
    url: str
    thumbnail_url: str | None = None


class ExamplesResponse(BaseModel):
    images: list[ExampleImage]


_featured_by_id = {m.id: m for m in FEATURED_MODELS}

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

    # Check disk cache first — stat the two known extensions instead of
    # globbing the whole cache dir on every request (discover grid fan-out).
    safe = safe_model_name(model_id)
    for ext in ("jpg", "png"):
        cached = PREVIEW_CACHE_DIR / f"{safe}.{ext}"
        if cached.exists():
            return FileResponse(cached, media_type="image/jpeg")

    # Find preview_url from featured models (dict lookup)
    fm = _featured_by_id.get(model_id)
    preview_url = fm.preview_url if fm else ""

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
                    cache_path = PREVIEW_CACHE_DIR / f"{safe}{ext}"
                    cache_path.write_bytes(data)

                    return Response(content=data, media_type=content_type)
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Preview fetch error for {model_id}: {e}")
        raise HTTPException(502, "Failed to fetch preview")


# ── Model README routes ─────────────────────────────────────────
#
# README and example caches share the preview routes' filesystem encoding
# (safe_model_name → "org--repo") so a single model never has two cache-key
# encodings sitting in different directories. The cache filename also includes
# the source ("huggingface"/"civitai") so the same id under different sources
# never collides.

_README_HTTP_MAX_BYTES = 1 * 1024 * 1024  # 1 MB — README only
_README_HTTP_TIMEOUT = aiohttp.ClientTimeout(total=10)
_readme_http_semaphore = asyncio.Semaphore(3)


def _readme_cache_paths(model_id: str, source: str) -> tuple[Path, Path]:
    safe = f"{safe_model_name(model_id)}__{source}"
    return README_CACHE_DIR / f"{safe}.md", README_CACHE_DIR / f"{safe}.meta.json"


def _read_cached_readme(model_id: str, source: str) -> tuple[str, dict] | None:
    md_path, meta_path = _readme_cache_paths(model_id, source)
    if not md_path.exists() or not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if (time.time() - float(meta.get("fetched_at", 0))) > README_CACHE_TTL_SECONDS:
        return None
    try:
        return md_path.read_text(), meta
    except OSError:
        return None


def _write_readme_cache(model_id: str, readme: str, source: str) -> None:
    md_path, meta_path = _readme_cache_paths(model_id, source)
    try:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(readme)
        atomic_write_json(meta_path, {"source": source, "fetched_at": time.time()})
    except OSError as e:
        logger.warning("Failed to write readme cache for %s: %s", model_id, e)


async def _fetch_text_capped(url: str) -> str | None:
    """Fetch a text body with timeout, semaphore, and size cap."""
    async with _readme_http_semaphore:
        async with aiohttp.ClientSession(timeout=_README_HTTP_TIMEOUT) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                content_length = resp.content_length or 0
                if content_length > _README_HTTP_MAX_BYTES:
                    return None
                data = await resp.content.read(_README_HTTP_MAX_BYTES + 1)
                if len(data) > _README_HTTP_MAX_BYTES:
                    return None
                return data.decode("utf-8", errors="replace")


@app.get("/api/models/readme", response_model=ReadmeResponse)
async def get_model_readme(model_id: str, source: str):
    """Fetch and cache the README for a model from HF or Civitai."""
    loop = asyncio.get_running_loop()
    cached = await loop.run_in_executor(None, _read_cached_readme, model_id, source)
    if cached is not None:
        return ReadmeResponse(readme=cached[0], source=cached[1].get("source", source), cached=True)

    readme: str | None = None
    if source == "huggingface":
        # The HF model_info card_data fallback was always weaker than the raw
        # README.md and added a second round-trip on cache miss. Skip it.
        try:
            readme = await _fetch_text_capped(
                f"https://huggingface.co/{model_id}/raw/main/README.md"
            )
        except Exception as e:
            logger.debug("HF raw README fetch failed for %s: %s", model_id, e)
    elif source == "civitai":
        try:
            text = await _fetch_text_capped(
                f"https://civitai.com/api/v1/models/{model_id}"
            )
            if text:
                data = json.loads(text)
                readme = data.get("description")
        except Exception as e:
            logger.debug("Civitai readme fetch failed for %s: %s", model_id, e)

    if readme:
        await loop.run_in_executor(None, _write_readme_cache, model_id, readme, source)
    return ReadmeResponse(readme=readme, source=source, cached=False)


# ── Model example images routes ─────────────────────────────────


def _examples_cache_path(model_id: str, source: str) -> Path:
    safe = f"{safe_model_name(model_id)}__{source}"
    return EXAMPLES_CACHE_DIR / f"{safe}.json"


def _read_cached_examples(model_id: str, source: str) -> list[dict] | None:
    p = _examples_cache_path(model_id, source)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if (time.time() - float(data.get("fetched_at", 0))) > EXAMPLES_CACHE_TTL_SECONDS:
        return None
    return data.get("images") or []


def _write_examples_cache(model_id: str, images: list[dict], source: str) -> None:
    p = _examples_cache_path(model_id, source)
    try:
        atomic_write_json(p, {"images": images, "fetched_at": time.time()})
    except OSError as e:
        logger.warning("Failed to write examples cache for %s: %s", model_id, e)


@app.get("/api/models/examples", response_model=ExamplesResponse)
async def get_model_examples(model_id: str, source: str):
    """Return up to EXAMPLES_LIMIT example image URLs for a model."""
    cached = _read_cached_examples(model_id, source)
    if cached is not None:
        return ExamplesResponse(images=[ExampleImage(**img) for img in cached])

    images: list[dict] = []
    if source == "huggingface":
        try:
            loop = asyncio.get_running_loop()
            info = await loop.run_in_executor(None, hf_source.api.model_info, model_id)
            siblings = list(getattr(info, "siblings", []) or [])
            image_files = [
                s.rfilename for s in siblings
                if getattr(s, "rfilename", "").lower().endswith(_IMAGE_EXTS)
            ][:EXAMPLES_LIMIT]
            images = [
                {
                    "url": f"https://huggingface.co/{model_id}/resolve/main/{fname}",
                    "thumbnail_url": None,
                }
                for fname in image_files
            ]
        except Exception as e:
            logger.debug("HF examples fetch failed for %s: %s", model_id, e)
    elif source == "civitai":
        try:
            text = await _fetch_text_capped(
                f"https://civitai.com/api/v1/models/{model_id}"
            )
            if text:
                data = json.loads(text)
                versions = data.get("modelVersions") or []
                primary = versions[0] if versions else {}
                for img in (primary.get("images") or [])[:EXAMPLES_LIMIT]:
                    url = img.get("url")
                    if url:
                        images.append({"url": url, "thumbnail_url": None})
        except Exception as e:
            logger.debug("Civitai examples fetch failed for %s: %s", model_id, e)

    if images:
        _write_examples_cache(model_id, images, source)
    return ExamplesResponse(images=[ExampleImage(**img) for img in images])


# ── Upscale / Face-Restore / Enhance routes ─────────────────────

GALLERY_DIR = Path.home() / ".flopsy" / "gallery"
_GALLERY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def _resolve_gallery_image(gallery_id: str) -> Path:
    """Validate gallery_id and return image path. Raises HTTPException on failure."""
    if not _GALLERY_ID_RE.match(gallery_id):
        raise HTTPException(400, "Invalid gallery ID")
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    if not img_path.exists():
        raise HTTPException(404, f"Gallery image not found: {gallery_id}")
    return img_path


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


@app.post("/api/upscale", response_model=UpscaleResponse)
async def upscale_image(req: UpscaleRequest):
    """Upscale a gallery image via the job queue."""
    _resolve_gallery_image(req.gallery_id)  # validate exists

    job = await queue_mgr.submit(JobType.UPSCALE, {
        "gallery_id": req.gallery_id,
        "scale": req.scale,
        "model": req.model,
    })
    try:
        job = await queue_mgr.wait_for_job(job.id, timeout=300)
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
    """Restore faces in a gallery image via the job queue."""
    _resolve_gallery_image(req.gallery_id)  # validate exists

    job = await queue_mgr.submit(JobType.FACE_RESTORE, {
        "gallery_id": req.gallery_id,
        "model": req.model,
        "only_center_face": req.only_center_face,
        "weight": req.weight,
    })
    try:
        job = await queue_mgr.wait_for_job(job.id, timeout=300)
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


@app.post("/api/enhance", response_model=EnhanceResponse)
async def enhance_image(req: EnhanceRequest):
    """One-click enhance via the job queue."""
    _resolve_gallery_image(req.gallery_id)  # validate exists

    job = await queue_mgr.submit(JobType.ENHANCE, {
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
        job = await queue_mgr.wait_for_job(job.id, timeout=600)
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


# ── Gallery routes ───────────────────────────────────────────────


def _validate_gallery_id(gallery_id: str) -> None:
    if not _GALLERY_ID_RE.match(gallery_id):
        raise HTTPException(400, "Invalid gallery ID")


def _list_gallery_sync() -> list[dict]:
    """Synchronous gallery scan — runs in executor to avoid blocking the loop."""
    if not GALLERY_DIR.exists():
        return []
    entries: list[dict] = []
    for meta_file in sorted(GALLERY_DIR.glob("*.json"), reverse=True):
        try:
            meta = json.loads(meta_file.read_text())
            meta["has_image"] = (GALLERY_DIR / f"{meta['id']}.png").exists()
            entries.append(meta)
        except Exception:
            continue
    return entries


@app.get("/api/gallery")
async def list_gallery():
    """List all gallery entries, newest first."""
    return await asyncio.get_running_loop().run_in_executor(None, _list_gallery_sync)


@app.get("/api/gallery/{gallery_id}/image")
async def get_gallery_image(gallery_id: str):
    """Serve a gallery image as PNG."""
    _validate_gallery_id(gallery_id)
    img_path = GALLERY_DIR / f"{gallery_id}.png"
    if not img_path.exists():
        raise HTTPException(404, "Image not found")
    # Gallery images are immutable — cache aggressively
    return FileResponse(
        img_path, media_type="image/png",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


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


# ── Chat routes ─────────────────────────────────────────────────

@app.get("/api/chat/status", response_model=ChatStatusResponse)
async def chat_status(request: Request):
    """Chat subsystem status."""
    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if not llm or not getattr(request.app.state, "llm_available", False):
        return ChatStatusResponse(available=False, server_running=False, loaded_model=None, health="error")
    if not llm.is_running:
        return ChatStatusResponse(available=True, server_running=False, loaded_model=None, health="error")
    # Parallel health + models check
    health = "error"
    loaded_model = None
    try:
        health_coro = llm.check_health()
        models_coro = llm.get_models()
        health_result, models_resp = await asyncio.gather(
            health_coro, models_coro, return_exceptions=True,
        )
        if isinstance(health_result, str):
            health = health_result
        if isinstance(models_resp, dict):
            for m in models_resp.get("data", []):
                # llama-server returns status as either a string or {value: str}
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


@app.post("/api/chat/models/load", response_model=ChatLoadResponse)
async def chat_load_model(body: ChatLoadRequest, request: Request):
    """Load a GGUF model into llama-server."""
    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if not llm:
        raise HTTPException(status_code=503, detail="Chat not available — llama-server not found")
    try:
        if not llm.is_running:
            await llm.start()
        await llm.load_model(body.filename)
    except LLMServerError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return ChatLoadResponse(status="loading", model=body.filename)


@app.post("/api/chat/models/unload")
async def chat_unload_model(request: Request):
    """Unload current chat model."""
    llm: LLMServer | None = getattr(request.app.state, "llm_server", None)
    if not llm or not llm.is_running:
        return {"status": "ok"}
    await llm.unload_model()
    return {"status": "ok"}


@app.get("/api/chat/models")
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


@app.get("/api/chat/gguf-files")
async def chat_gguf_files(model_id: str):
    """List GGUF files in a HuggingFace repo with sizes, RAM estimates, and status."""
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

        # Find recommended file: Q4_K_M preferred, then Q4 or Q5 fallback
        recommended_filename = None
        q4km = [f for f in raw_files if "Q4_K_M" in f["filename"]]
        if q4km:
            recommended_filename = q4km[0]["filename"]
        else:
            fallback = [f for f in raw_files if "Q4" in f["filename"] or "Q5" in f["filename"]]
            if fallback:
                recommended_filename = fallback[0]["filename"]

        # Check if recommended fits with 4GB headroom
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


class ChatDownloadRequest(BaseModel):
    repo_id: str
    filename: str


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
            # Pause: keep partial files so resume works
            task.status = DownloadStatus.CANCELLED
            task.completed_at = time.time()
            logger.info("GGUF download paused: %s", filename)
        else:
            # Cancel: clean up partial files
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
        logger.error("GGUF download failed: %s — %s", filename, e)


@app.post("/api/chat/download")
async def chat_download_gguf(body: ChatDownloadRequest):
    """Download a single GGUF file from HuggingFace with progress tracking."""
    download_id = str(uuid4())
    gguf_dir = Path.home() / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True, exist_ok=True)
    target = gguf_dir / body.filename

    if target.exists():
        return {"download_id": download_id, "status": "exists", "filename": body.filename}

    key = f"gguf:{body.filename}"

    # If already downloading, return the existing task info
    if key in download_mgr.active_downloads:
        existing = download_mgr.active_downloads[key]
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
    download_mgr.active_downloads[key] = task

    asyncio.create_task(_do_gguf_download(body.repo_id, body.filename, download_id, task))

    return {"download_id": download_id, "status": "queued", "filename": body.filename}


@app.delete("/api/chat/download/{download_id}")
async def cancel_gguf_download(download_id: str, pause: bool = False):
    """Cancel or pause an in-progress GGUF download by download_id."""
    for key, task in download_mgr.active_downloads.items():
        if task.model_id == download_id and key.startswith("gguf:"):
            if pause:
                task._pause = True
            else:
                task._cancel = True
            return {"status": "pausing" if pause else "cancelling", "download_id": download_id}
    raise HTTPException(status_code=404, detail="No active GGUF download with this ID")


@app.get("/api/chat/discover", response_model=list[ChatDiscoverModel])
async def chat_discover(q: str | None = None):
    """Discover GGUF models on HuggingFace. Empty q returns trending (cached 10 min)."""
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


@app.get("/api/chat/system-ram", response_model=SystemRAMResponse)
async def chat_system_ram():
    """Return total and available system RAM in MB."""
    vm = psutil.virtual_memory()
    return SystemRAMResponse(
        total_ram_mb=vm.total // (1024 * 1024),
        available_ram_mb=vm.available // (1024 * 1024),
    )


@app.delete("/api/chat/models/{filename}")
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


def main():
    """Entry point when run as sidecar or standalone."""
    uvicorn.run(app, host="127.0.0.1", port=18423, log_level="info")


if __name__ == "__main__":
    main()

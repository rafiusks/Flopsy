"""
FastAPI server — the bridge between the Tauri frontend and the inference engine.

Runs as a sidecar process. The frontend talks to it over localhost HTTP.
"""

from __future__ import annotations

import asyncio
import logging
import uvicorn
from contextlib import asynccontextmanager
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from flopsy.api import chat_routes as chat_routes_module
from flopsy.api import model_control_routes as model_control_routes_module
from flopsy.api import model_routes as model_routes_module
from flopsy.api.chat_routes import router as chat_router
from flopsy.api.deps import get_library as get_library
from flopsy.api.gallery_routes import router as gallery_router
from flopsy.api.generation_routes import router as generation_router
from flopsy.api.model_control_routes import router as model_control_router
from flopsy.api.library_routes import router as library_router
from flopsy.api.model_routes import model_to_response, router as model_router
from flopsy.api.postprocess_routes import router as postprocess_router
from flopsy.api.queue_routes import router as queue_router
from flopsy.api.realtime_routes import router as realtime_router
from flopsy.api.system_routes import router as system_router
from flopsy.app_services import AppServices
from flopsy.config import AppConfig
from flopsy.hardware import SystemProfile
from flopsy.engine import InferenceEngine
from flopsy.sources import (
    HuggingFaceSource, CivitaiSource, DownloadManager,
    RemoteModel,
)
from flopsy.job_queue import QueueManager
from flopsy.job_store import JobStore
from flopsy.log_stream import install_log_handler

logger = logging.getLogger("flopsy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")


api_router = APIRouter()
api_router.include_router(chat_router)
api_router.include_router(gallery_router)
api_router.include_router(generation_router)
api_router.include_router(library_router)
api_router.include_router(model_router)
api_router.include_router(model_control_router)
api_router.include_router(postprocess_router)
api_router.include_router(queue_router)
api_router.include_router(realtime_router)
api_router.include_router(system_router)


# ── Global state ──────────────────────────────────────────────────

engine: InferenceEngine | None = None
hw_profile: SystemProfile | None = None
available_backends: list[str] = []
download_mgr: DownloadManager | None = None
hf_source: HuggingFaceSource | None = None
civitai_source: CivitaiSource | None = None
queue_mgr: QueueManager | None = None
job_store: JobStore | None = None


def _publish_services(services: AppServices) -> None:
    """Keep legacy module globals in sync while routes move to app services."""
    global engine, hw_profile, available_backends, download_mgr, hf_source, civitai_source
    global queue_mgr, job_store
    engine = services.engine
    hw_profile = services.hw_profile
    available_backends = services.available_backends or []
    download_mgr = services.download_mgr
    hf_source = services.hf_source
    civitai_source = services.civitai_source
    queue_mgr = services.queue_mgr
    job_store = services.job_store


def _model_to_response(m: RemoteModel):
    """Compatibility wrapper for tests and older internal imports."""
    return model_to_response(m, download_mgr=download_mgr, hw_profile=hw_profile)


_discover_cache = model_routes_module._discover_cache
PREVIEW_CACHE_DIR = model_routes_module.PREVIEW_CACHE_DIR
README_CACHE_DIR = model_routes_module.README_CACHE_DIR
EXAMPLES_CACHE_DIR = model_routes_module.EXAMPLES_CACHE_DIR
_trending_cache = chat_routes_module._trending_cache
_coreml_conversion_status = model_control_routes_module._coreml_conversion_status


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: detect hardware, initialize engine and job queue."""
    logger.info("Flopsy backend starting up...")
    install_log_handler(asyncio.get_running_loop())
    config: AppConfig = app.state.config
    services = AppServices(config)
    try:
        await services.start()
        app.state.services = services
        app.state.library = services.library
        app.state.llm_available = services.llm_available
        app.state.llm_server = services.llm_server
        _publish_services(services)

        profile = services.hw_profile
        logger.info(f"Platform: {profile.os}/{profile.arch}")
        logger.info(f"RAM: {profile.ram_mb} MB")
        if profile.has_gpu:
            for gpu in profile.gpus:
                logger.info(f"GPU: {gpu.name} ({gpu.vram_mb} MB VRAM) [{gpu.accelerator.value}]")
        else:
            logger.info("No GPU detected — will use CPU (slower)")
        logger.info(f"Recommended accelerator: {profile.recommended_accelerator.value}")
        yield
    finally:
        await services.shutdown()
        logger.info("Flopsy backend shut down.")


@asynccontextmanager
async def noop_lifespan(app: FastAPI):
    yield


def create_app(config: AppConfig | None = None, *, enable_lifespan: bool = True) -> FastAPI:
    """Create a FastAPI app instance with Flopsy routes registered."""
    app = FastAPI(
        title="Flopsy",
        version="0.1.0",
        lifespan=lifespan if enable_lifespan else noop_lifespan,
    )
    app.state.config = config or AppConfig()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Tauri serves from localhost
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()


def main():
    """Entry point when run as sidecar or standalone."""
    config: AppConfig = app.state.config
    uvicorn.run(app, host=config.host, port=config.port, log_level="info")


if __name__ == "__main__":
    main()

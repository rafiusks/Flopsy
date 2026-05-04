"""Application service container and lifecycle wiring."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from flopsy.config import AppConfig
from flopsy.engine import InferenceEngine
from flopsy.hardware import SystemProfile, detect_available_backends, detect_hardware
from flopsy.job_queue import QueueManager
from flopsy.job_store import JobStore
from flopsy.library import LibraryManager
from flopsy.llm_server import LLMServer, find_llama_server_binary
from flopsy.sources import CivitaiSource, DownloadManager, HuggingFaceSource

logger = logging.getLogger("flopsy")


@dataclass
class AppServices:
    """Owns long-lived backend services for a FastAPI app instance."""

    config: AppConfig
    engine: InferenceEngine | None = None
    hw_profile: SystemProfile | None = None
    available_backends: list[str] | None = None
    download_mgr: DownloadManager | None = None
    hf_source: HuggingFaceSource | None = None
    civitai_source: CivitaiSource | None = None
    queue_mgr: QueueManager | None = None
    job_store: JobStore | None = None
    library: LibraryManager | None = None
    llm_server: LLMServer | None = None
    llm_available: bool = False

    async def start(self) -> None:
        """Initialize runtime services in dependency order."""
        self.hw_profile = detect_hardware()
        self.available_backends = detect_available_backends()
        self.engine = InferenceEngine(
            profile=self.hw_profile,
            models_dir=str(self.config.models_dir),
            gallery_dir=str(self.config.gallery_dir),
        )

        self.library = LibraryManager(self.config.library_path)
        await self.library.load()
        self.engine.set_library(self.library)

        self.download_mgr = DownloadManager(self.config.models_dir)
        self.hf_source = HuggingFaceSource()
        self.civitai_source = CivitaiSource()

        self.job_store = JobStore(self.config.queue_db_path)
        self.job_store.connect()
        self.job_store.delete_old_jobs(keep_days=30)

        self.queue_mgr = QueueManager(self.engine, self.job_store)
        await self.queue_mgr.start()

        llama_bin = find_llama_server_binary()
        self.llm_available = llama_bin is not None
        if llama_bin:
            self.llm_server = LLMServer(
                models_dir=self.config.gguf_dir,
                binary_path=llama_bin,
            )
            logger.info("llama-server binary found: %s", llama_bin)
            self.queue_mgr.set_llm_server(self.llm_server)
        else:
            self.llm_server = None
            logger.info("llama-server not found — chat disabled")

    async def shutdown(self) -> None:
        """Release long-lived runtime services."""
        if self.queue_mgr:
            await self.queue_mgr.shutdown()
        if self.job_store:
            self.job_store.close()
        if self.engine:
            self.engine.unload()
        if self.llm_server and self.llm_server.is_running:
            await self.llm_server.stop()

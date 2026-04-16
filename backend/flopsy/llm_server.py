"""LLMServer — manages a llama-server subprocess in router mode.

Spawns llama-server once, loads/unloads GGUF models dynamically via its HTTP
API.  Logs stdout/stderr through the flopsy logging system so output appears
in the Backend Console.
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import shutil
import time
from pathlib import Path

import aiohttp

logger = logging.getLogger("flopsy.llm_server")

_HOMEBREW_PATH = Path("/opt/homebrew/bin/llama-server")


class LLMServerError(Exception):
    """Raised when llama-server operations fail."""


# ---------------------------------------------------------------------------
# Binary discovery
# ---------------------------------------------------------------------------

def find_llama_server_binary() -> Path | None:
    """Locate the llama-server binary.

    Resolution order:
    1. ``FLOPSY_LLAMA_SERVER`` env var (if set and file exists)
    2. ``shutil.which("llama-server")`` (PATH lookup)
    3. Homebrew fallback at ``/opt/homebrew/bin/llama-server``

    Returns None if nothing is found.
    """
    env = os.environ.get("FLOPSY_LLAMA_SERVER")
    if env:
        p = Path(env)
        return p if p.is_file() else None

    which = shutil.which("llama-server")
    if which:
        return Path(which)

    if _HOMEBREW_PATH.is_file():
        return _HOMEBREW_PATH

    return None


# ---------------------------------------------------------------------------
# LLMServer
# ---------------------------------------------------------------------------

class LLMServer:
    """Manages a single llama-server process in router mode.

    Parameters
    ----------
    models_dir : Path
        Directory where GGUF model files are stored (``~/.flopsy/models/gguf/``).
    binary_path : str | Path | None
        Explicit path to the llama-server binary.  If *None*, ``start()``
        will call :func:`find_llama_server_binary` at launch time.
    host : str
        Listen address for llama-server.
    port : int
        Listen port (default 18424 — one above the Python backend).
    ctx_size : int
        Context window size (``-c`` flag).
    gpu_layers : int
        Number of layers to offload to GPU (``-ngl`` flag).
    """

    def __init__(
        self,
        models_dir: Path,
        binary_path: str | Path | None = None,
        host: str = "127.0.0.1",
        port: int = 18424,
        ctx_size: int = 4096,
        gpu_layers: int = 99,
    ) -> None:
        self.models_dir = Path(models_dir)
        self.binary_path = Path(binary_path) if binary_path else None
        self.host = host
        self.port = port
        self.ctx_size = ctx_size
        self.gpu_layers = gpu_layers
        self.api_key: str = secrets.token_urlsafe(32)

        self._process: asyncio.subprocess.Process | None = None
        self._loaded_model: str | None = None
        self._session: aiohttp.ClientSession | None = None
        self._stdout_task: asyncio.Task | None = None
        self._stderr_task: asyncio.Task | None = None
        self._exit_task: asyncio.Task | None = None

    # -- Properties ----------------------------------------------------------

    @property
    def is_running(self) -> bool:
        """True when the subprocess is alive."""
        return self._process is not None and self._process.returncode is None

    @property
    def base_url(self) -> str:
        """HTTP base URL for the llama-server API."""
        return f"http://{self.host}:{self.port}"

    @property
    def loaded_model(self) -> str | None:
        """Filename of the currently loaded GGUF model, or None."""
        return self._loaded_model

    # -- Lifecycle -----------------------------------------------------------

    async def start(self) -> None:
        """Spawn the llama-server process and wait until it's healthy."""
        binary = self.binary_path or find_llama_server_binary()
        if binary is None:
            raise LLMServerError(
                "llama-server binary not found. Install it or set FLOPSY_LLAMA_SERVER."
            )

        self.models_dir.mkdir(parents=True, exist_ok=True)
        await self._kill_stale_process()

        cmd = [
            str(binary),
            "--host", self.host,
            "--port", str(self.port),
            "--parallel", "1",
            "-ngl", str(self.gpu_layers),
            "-c", str(self.ctx_size),
            "--api-key", self.api_key,
            "--models-dir", str(self.models_dir),
            "--models-max", "1",
            "--no-models-autoload",
        ]

        logger.info("Starting llama-server: %s", " ".join(cmd))

        self._process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        self._stdout_task = asyncio.create_task(
            self._stream_output(self._process.stdout, "stdout")
        )
        self._stderr_task = asyncio.create_task(
            self._stream_output(self._process.stderr, "stderr")
        )
        self._exit_task = asyncio.create_task(self._monitor_exit())
        self._session = aiohttp.ClientSession()

        await self._wait_for_healthy()

        logger.info("llama-server is healthy on %s", self.base_url)

    async def stop(self) -> None:
        """Terminate the llama-server process gracefully, kill if needed."""
        if self._process is None:
            return

        proc = self._process

        if proc.returncode is None:
            logger.info("Stopping llama-server (pid %s)...", proc.pid)
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                logger.warning("llama-server didn't exit after terminate, killing")
                proc.kill()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass

        # Cancel background tasks
        for task in (self._stdout_task, self._stderr_task, self._exit_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

        if self._session:
            await self._session.close()
        self._process = None
        self._loaded_model = None
        self._session = None
        self._stdout_task = None
        self._stderr_task = None
        self._exit_task = None

        logger.info("llama-server stopped")

    # -- HTTP API methods ----------------------------------------------------

    def _get_session(self) -> aiohttp.ClientSession:
        """Return shared HTTP session, creating one if needed (pre-start calls)."""
        if self._session is None:
            self._session = aiohttp.ClientSession()
        return self._session

    def get_session(self) -> aiohttp.ClientSession:
        """Shared aiohttp session for external callers (e.g. /ws/chat) so
        llama-server sees a single connection pool."""
        return self._get_session()

    async def check_health(self) -> str:
        """GET /health — returns status string ("ok", "loading", "error")."""
        async with self._get_session().get(f"{self.base_url}/health") as resp:
            data = await resp.json()
            return data.get("status", "error")

    async def load_model(self, filename: str) -> dict:
        """POST /models/load — load a GGUF model by filename.

        llama-server router mode identifies models by ID (filename sans
        extension), not by filepath.
        """
        model_id = filename.removesuffix(".gguf")
        async with self._get_session().post(
            f"{self.base_url}/models/load",
            headers=self.auth_headers(),
            json={"model": model_id},
        ) as resp:
            resp.raise_for_status()
            self._loaded_model = filename
            return await resp.json()

    async def unload_model(self) -> dict:
        """POST /models/unload — unload the current model."""
        model_id = (self._loaded_model or "").removesuffix(".gguf")
        async with self._get_session().post(
            f"{self.base_url}/models/unload",
            headers=self.auth_headers(),
            json={"model": model_id} if model_id else None,
        ) as resp:
            resp.raise_for_status()
            self._loaded_model = None
            return await resp.json()

    async def get_models(self) -> dict:
        """GET /models — list available models."""
        async with self._get_session().get(
            f"{self.base_url}/models",
            headers=self.auth_headers(),
        ) as resp:
            return await resp.json()

    # -- Internal ------------------------------------------------------------

    async def _kill_stale_process(self) -> None:
        """Kill any orphaned process listening on our port."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "lsof", "-ti", f":{self.port}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await proc.communicate()
            pids = stdout.decode().strip().split()
            for pid in pids:
                if pid.isdigit():
                    logger.warning("Killing stale process on port %d (pid %s)", self.port, pid)
                    os.kill(int(pid), 9)
            if pids:
                await asyncio.sleep(0.5)
        except Exception:
            pass

    async def _wait_for_healthy(
        self, timeout: float = 30.0, poll_interval: float = 0.5
    ) -> None:
        """Poll /health until the server responds 200, or raise on timeout."""

        deadline = time.monotonic() + timeout
        last_err: Exception | None = None

        while time.monotonic() < deadline:
            # Bail early if the process died
            if self._process and self._process.returncode is not None:
                raise LLMServerError(
                    f"llama-server exited during startup (code {self._process.returncode})"
                )
            try:
                status = await self.check_health()
                if status == "ok":
                    return
            except Exception as exc:
                last_err = exc
            await asyncio.sleep(poll_interval)

        msg = f"llama-server did not become healthy within {timeout}s"
        if last_err:
            msg += f" (last error: {last_err})"
        raise LLMServerError(msg)

    async def _stream_output(
        self, stream: asyncio.StreamReader, name: str
    ) -> None:
        """Read lines from a subprocess stream and log them."""
        while True:
            line = await stream.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                logger.info("[%s] %s", name, text)

    async def _monitor_exit(self) -> None:
        """Wait for the process to exit and log if it was unexpected."""
        if self._process is None:
            return
        code = await self._process.wait()
        self._loaded_model = None
        if code != 0:
            logger.error("llama-server exited with code %d", code)
        else:
            logger.info("llama-server exited normally")

    def auth_headers(self) -> dict[str, str]:
        """Return Bearer auth headers for llama-server API calls."""
        return {"Authorization": f"Bearer {self.api_key}"}

"""WebSocket log stream — captures Python log records and broadcasts to connected clients."""

import asyncio
import logging
from collections import deque
from datetime import datetime
from typing import Any

_clients: set[asyncio.Queue] = set()
_buffer: deque[dict[str, str]] = deque(maxlen=200)
_loop: asyncio.AbstractEventLoop | None = None


def format_module_name(name: str) -> str:
    """Convert logger name to short display name.

    'flopsy.backend_diffusers' -> 'diffusers'
    'flopsy.engine' -> 'engine'
    'flopsy' -> 'server'
    """
    if name == "flopsy":
        return "server"
    if name.startswith("flopsy."):
        name = name[len("flopsy."):]
    if name.startswith("backend_"):
        name = name[len("backend_"):]
    return name


class WebSocketLogHandler(logging.Handler):
    """Logging handler that captures records to a ring buffer and broadcasts to WebSocket clients."""

    def __init__(self, buffer_size: int = 200):
        super().__init__()
        self.buffer_size = buffer_size
        # Use the shared module-level buffer when using the default size;
        # otherwise create a private deque (useful in tests with small sizes).
        if buffer_size == 200:
            self.buffer = _buffer
        else:
            self.buffer = deque(maxlen=buffer_size)

    def format_line(self, record: logging.LogRecord) -> dict[str, str]:
        """Format a LogRecord into a JSON-serializable dict."""
        return {
            "timestamp": datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:12],
            "level": record.levelname,
            "module": format_module_name(record.name),
            "message": record.getMessage(),
        }

    def emit(self, record: logging.LogRecord) -> None:
        """Called by the logging system — may be from any thread."""
        line = self.format_line(record)
        self.buffer.append(line)

        if not _clients or _loop is None:
            return

        # Thread-safe: schedule the broadcast on the event loop
        try:
            _loop.call_soon_threadsafe(_broadcast_sync, line)
        except RuntimeError:
            pass  # Loop closed during shutdown


def _broadcast_sync(line: dict[str, str]) -> None:
    """Push a log line to all client queues (runs on the event loop thread)."""
    dead: list[asyncio.Queue] = []
    for q in _clients:
        try:
            q.put_nowait(line)
        except asyncio.QueueFull:
            # Drop oldest for slow consumers
            try:
                q.get_nowait()
                q.put_nowait(line)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                dead.append(q)
    for q in dead:
        _clients.discard(q)


def register_client() -> asyncio.Queue:
    """Register a new WebSocket client. Returns its message queue."""
    q: asyncio.Queue = asyncio.Queue(maxsize=100)
    _clients.add(q)
    return q


def unregister_client(q: asyncio.Queue) -> None:
    """Remove a WebSocket client queue."""
    _clients.discard(q)


def get_backfill() -> list[dict[str, str]]:
    """Return the current ring buffer contents for backfill on connect."""
    return list(_buffer)


def install_log_handler(loop: asyncio.AbstractEventLoop) -> None:
    """Install the WebSocket log handler on the flopsy root logger.

    Must be called after the event loop is running (e.g., from lifespan startup).
    """
    global _loop
    _loop = loop

    flopsy_logger = logging.getLogger("flopsy")

    # Guard against double-install (e.g., test reloads)
    if any(isinstance(h, WebSocketLogHandler) for h in flopsy_logger.handlers):
        return

    handler = WebSocketLogHandler()
    handler.setLevel(logging.INFO)
    flopsy_logger.addHandler(handler)

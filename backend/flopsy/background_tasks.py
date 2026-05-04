"""Shared helpers for tracked fire-and-forget asyncio tasks."""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("flopsy")

_background_tasks: set[asyncio.Task] = set()


def spawn_background(coro, *, name: str) -> asyncio.Task:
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

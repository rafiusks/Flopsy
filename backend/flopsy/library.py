"""Library storage: variables and saved prompts.

Backing store is a single JSON file at ~/.flopsy/library.json. Loaded once at
backend startup into a LibraryManager living on app.state.library, injected
into routes via the get_library dependency.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

NAME_PATTERN = r"^[a-z][a-z0-9_]*$"
NAME_MAX_LEN = 32
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ENTRIES_PER_LIST = 10_000


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON to path atomically with crash-safe fsync semantics.

    Writes to path.tmp in the same directory, fsyncs the file descriptor,
    os.replaces onto the target, then fsyncs the parent directory so the
    rename is durable across crash/power-cut. Without the directory fsync,
    macOS and several Linux filesystems can lose the rename.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    serialized = json.dumps(data, indent=2, ensure_ascii=False)

    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        os.write(fd, serialized.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)

    try:
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    dir_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


class Variable(BaseModel):
    id: str
    name: str = Field(pattern=NAME_PATTERN, max_length=NAME_MAX_LEN)
    values: list[str] = Field(min_length=1)
    created_at: int
    updated_at: int


class SavedPromptSettings(BaseModel):
    width: int
    height: int
    steps: int
    guidance_scale: float
    seed: int | None = None


class SavedPrompt(BaseModel):
    id: str
    title: str
    prompt: str
    negative_prompt: str = ""
    model_id: str
    settings: SavedPromptSettings
    created_at: int
    updated_at: int


class LibraryFile(BaseModel):
    schema_version: int = 1
    variables: list[Variable] = Field(default_factory=list)
    saved_prompts: list[SavedPrompt] = Field(default_factory=list)

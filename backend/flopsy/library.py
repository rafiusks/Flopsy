"""Library storage: variables and saved prompts.

Backing store is a single JSON file at ~/.flopsy/library.json. Loaded once at
backend startup into a LibraryManager living on app.state.library, injected
into routes via the get_library dependency.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from ulid import ULID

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


class LibraryFormatError(Exception):
    """Raised when library.json is unloadable (corrupt, oversized, unknown schema)."""


class NotFoundError(Exception):
    """Raised when update/delete targets an unknown id."""


class NameCollisionError(Exception):
    """Raised when create/rename would produce a duplicate variable name."""


@dataclass
class RenameResult:
    variable_id: str
    old_name: str
    new_name: str
    updated_prompt_ids: list[str] = field(default_factory=list)


class LibraryManager:
    """Manages the library.json backing store with an asyncio lock.

    Not a singleton by construction — the instance lives on app.state.library,
    created in the FastAPI lifespan and injected into routes via get_library.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = asyncio.Lock()
        self._data = LibraryFile()

    async def load(self) -> None:
        """Load the library file into memory. On any failure, rename the
        broken file and start with an empty library."""
        async with self._lock:
            if not self._path.exists():
                self._data = LibraryFile()
                return

            try:
                size = self._path.stat().st_size
                if size > MAX_FILE_SIZE_BYTES:
                    raise LibraryFormatError(f"File exceeds {MAX_FILE_SIZE_BYTES} bytes")

                raw = self._path.read_text(encoding="utf-8")
                parsed = LibraryFile.model_validate_json(raw)

                if parsed.schema_version != 1:
                    raise LibraryFormatError(f"Unknown schema_version {parsed.schema_version}")
                if len(parsed.variables) > MAX_ENTRIES_PER_LIST:
                    raise LibraryFormatError("Too many variables")
                if len(parsed.saved_prompts) > MAX_ENTRIES_PER_LIST:
                    raise LibraryFormatError("Too many saved prompts")

                self._data = parsed
            except Exception as e:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                broken = self._path.with_name(f"{self._path.name}.broken-{stamp}")
                self._path.rename(broken)
                logger.warning(
                    "Library file unloadable (%s); renamed to %s and starting empty",
                    e, broken,
                )
                self._data = LibraryFile()

    def snapshot(self) -> dict[str, list[str]]:
        """Return {name: values} for variable expansion. Lock-free read."""
        return {v.name: list(v.values) for v in self._data.variables}

    async def save(self) -> None:
        """Serialize current state to disk atomically. Caller must hold the lock."""
        atomic_write_json(self._path, self._data.model_dump(mode="json"))

    async def list_variables(self) -> list[Variable]:
        return list(self._data.variables)

    async def get_variable(self, var_id: str) -> Variable | None:
        """Look up a variable by ID. Lock-free read."""
        return next((v for v in self._data.variables if v.id == var_id), None)

    async def create_variable(self, *, name: str, values: list[str]) -> Variable:
        async with self._lock:
            if any(v.name == name for v in self._data.variables):
                raise NameCollisionError(f"Variable {name!r} already exists")
            now = int(time.time())
            v = Variable(
                id=f"var_{ULID()}",
                name=name,
                values=values,
                created_at=now,
                updated_at=now,
            )
            self._data.variables.append(v)
            await self.save()
            return v

    async def update_variable(
        self,
        var_id: str,
        *,
        name: str | None = None,
        values: list[str] | None = None,
    ) -> Variable:
        async with self._lock:
            for i, v in enumerate(self._data.variables):
                if v.id == var_id:
                    if name is not None and name != v.name:
                        if any(other.name == name for other in self._data.variables if other.id != var_id):
                            raise NameCollisionError(f"Variable {name!r} already exists")
                    updated = Variable(
                        id=v.id,
                        name=name if name is not None else v.name,
                        values=values if values is not None else v.values,
                        created_at=v.created_at,
                        updated_at=int(time.time()),
                    )
                    self._data.variables[i] = updated
                    await self.save()
                    return updated
            raise NotFoundError(f"Variable {var_id!r} not found")

    async def delete_variable(self, var_id: str) -> None:
        async with self._lock:
            before = len(self._data.variables)
            self._data.variables = [v for v in self._data.variables if v.id != var_id]
            if len(self._data.variables) == before:
                raise NotFoundError(f"Variable {var_id!r} not found")
            await self.save()

    # ── Saved prompts ─────────────────────────────────────────────

    async def list_saved_prompts(self) -> list[SavedPrompt]:
        return list(self._data.saved_prompts)

    async def create_saved_prompt(
        self,
        *,
        title: str,
        prompt: str,
        negative_prompt: str,
        model_id: str,
        settings: SavedPromptSettings,
    ) -> SavedPrompt:
        async with self._lock:
            now = int(time.time())
            sp = SavedPrompt(
                id=f"sp_{ULID()}",
                title=title,
                prompt=prompt,
                negative_prompt=negative_prompt,
                model_id=model_id,
                settings=settings,
                created_at=now,
                updated_at=now,
            )
            self._data.saved_prompts.append(sp)
            await self.save()
            return sp

    async def update_saved_prompt(self, sp_id: str, **patch: Any) -> SavedPrompt:
        async with self._lock:
            for i, sp in enumerate(self._data.saved_prompts):
                if sp.id == sp_id:
                    patch["updated_at"] = int(time.time())
                    updated = sp.model_copy(update=patch)
                    self._data.saved_prompts[i] = updated
                    await self.save()
                    return updated
            raise NotFoundError(f"Saved prompt {sp_id!r} not found")

    async def delete_saved_prompt(self, sp_id: str) -> None:
        async with self._lock:
            before = len(self._data.saved_prompts)
            self._data.saved_prompts = [
                sp for sp in self._data.saved_prompts if sp.id != sp_id
            ]
            if len(self._data.saved_prompts) == before:
                raise NotFoundError(f"Saved prompt {sp_id!r} not found")
            await self.save()

    def export_data(self) -> dict:
        """Return the full library as a JSON-serializable dict. Lock-free read."""
        return self._data.model_dump(mode="json")

    async def import_library(
        self, *, mode: Literal["replace", "merge"], data: LibraryFile
    ) -> tuple[int, int, list[dict]]:
        """Import a library file. mode='replace' overwrites; mode='merge' appends with collision rename."""
        async with self._lock:
            conflicts: list[dict] = []
            if mode == "replace":
                self._data = data
                await self.save()
                return len(data.variables), len(data.saved_prompts), conflicts

            # merge — deduplicate by name (variables) and id (prompts)
            existing_names = {v.name for v in self._data.variables}
            for v in data.variables:
                name = v.name
                if name in existing_names:
                    for i in range(2, 1000):
                        candidate = f"{v.name}_{i}"
                        if candidate not in existing_names:
                            conflicts.append({
                                "kind": "variable",
                                "original_name": v.name,
                                "renamed_to": candidate,
                                "reason": "name_collision",
                            })
                            name = candidate
                            break
                    else:
                        raise ValueError(f"Cannot resolve merge for {v.name}")
                new_var = v.model_copy(update={"name": name})
                self._data.variables.append(new_var)
                existing_names.add(name)

            existing_prompt_ids = {sp.id for sp in self._data.saved_prompts}
            for sp in data.saved_prompts:
                if sp.id not in existing_prompt_ids:
                    self._data.saved_prompts.append(sp)
                    existing_prompt_ids.add(sp.id)

            await self.save()
            return len(data.variables), len(data.saved_prompts), conflicts

    # ── Variable rename with cascade ──────────────────────────────

    async def rename_variable(
        self, old_name: str, new_name: str, *, cascade: bool
    ) -> RenameResult:
        if not re.match(NAME_PATTERN, new_name) or len(new_name) > NAME_MAX_LEN:
            raise ValueError(f"Invalid variable name: {new_name!r}")

        pattern = re.compile(r"\$" + re.escape(old_name) + r"(?![a-z0-9_])")

        async with self._lock:
            if any(v.name == new_name for v in self._data.variables):
                raise NameCollisionError(f"Variable {new_name!r} already exists")

            target = None
            for i, v in enumerate(self._data.variables):
                if v.name == old_name:
                    target = v
                    break
            if target is None:
                raise NotFoundError(f"Variable {old_name!r} not found")

            now = int(time.time())
            self._data.variables[i] = target.model_copy(
                update={"name": new_name, "updated_at": now}
            )

            updated_prompt_ids: list[str] = []
            if cascade:
                replacement = f"${new_name}"
                for j, sp in enumerate(self._data.saved_prompts):
                    new_prompt = pattern.sub(replacement, sp.prompt)
                    new_neg = pattern.sub(replacement, sp.negative_prompt)
                    if new_prompt != sp.prompt or new_neg != sp.negative_prompt:
                        self._data.saved_prompts[j] = sp.model_copy(
                            update={
                                "prompt": new_prompt,
                                "negative_prompt": new_neg,
                                "updated_at": now,
                            }
                        )
                        updated_prompt_ids.append(sp.id)

            await self.save()
            return RenameResult(
                variable_id=target.id,
                old_name=old_name,
                new_name=new_name,
                updated_prompt_ids=updated_prompt_ids,
            )

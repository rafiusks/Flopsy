# Prompt Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a new Library tab to Flopsy with reusable named variables (`$name`) and saved prompt templates, delivered in four clearly-bounded stages.

**Architecture:** Backend owns all data in a single JSON file at `~/.flopsy/library.json` managed by a `LibraryManager` on `app.state`, injected through a `get_library` FastAPI dependency. Frontend is a pure client (`useLibrary` hook). Variables are expanded to `{a|b|c}` wildcard syntax in a pre-pass before the existing wildcard expansion in `engine.py`, keeping the seed-deterministic behavior already in place.

**Tech Stack:** Backend — FastAPI, Pydantic v2, `python-ulid`, `asyncio.Lock`, `os.replace` + `fsync` for atomic writes. Frontend — React 19, TypeScript strict, `useOptimistic` + `useTransition`, vendored caret-position algorithm, WAI-ARIA combobox pattern.

**Spec:** `docs/superpowers/specs/2026-04-12-prompt-library-design.md` — re-read before starting each stage.

---

## Prerequisites

Before starting, verify the environment:

```bash
cd /Users/rafael/Code/Flopsy
source backend/.venv/bin/activate
python -c "import fastapi, pydantic; print(fastapi.__version__, pydantic.VERSION)"
# Expect: 0.115+  2.x

node --version   # Expect: 18+ (Vite 6 requirement)
npm --version    # Expect: 9+
```

**Existing conventions to follow** (read these files once before starting):
- `backend/flopsy/utils.py` — `expand_prompt_wildcards` is the sibling pattern for `expand_prompt_variables`.
- `backend/flopsy/server.py:50-87` — existing `lifespan` pattern uses module-level globals (engine, hw_profile). We will introduce `app.state.library` for the new `LibraryManager` — this is a deliberate step forward in testability, not a refactor of the existing globals.
- `backend/flopsy/job_store.py` — SQLite persistence pattern, reference only.
- `src/lib/api.ts:82-92` — `request<T>` helper is the existing API-call pattern.
- `src/App.tsx:252-280` — `handleRemix` is the reference for `handleLoadPreset` (stage 2).
- `src/components/IconRail.tsx:30-35` — `TOP_ITEMS` array is where the new library entry lands.

**Frontend unit tests are deferred.** The spec mentions vitest + React Testing Library but neither is installed in this repo. Adding them is out of scope for this plan — stage 1 relies on TypeScript compile (`npm run build`) and manual smoke testing for frontend verification. If frontend unit testing becomes a priority, add it as a separate task before stage 2.

---

## File Structure

### Backend

| Path | Action | Responsibility |
|---|---|---|
| `backend/flopsy/library.py` | CREATE | `LibraryManager`, `Variable`/`SavedPrompt` Pydantic models, `atomic_write_json` helper, load/save/CRUD |
| `backend/flopsy/utils.py` | MODIFY | Add `expand_prompt_variables(text, variables, pins=None)` |
| `backend/flopsy/engine.py` | MODIFY | Call `expand_prompt_variables` before `expand_prompt_wildcards` in `generate_image` |
| `backend/flopsy/server.py` | MODIFY | `get_library` dependency, `/api/library/*` routes, lifespan init |
| `backend/tests/test_library.py` | CREATE | Unit + integration tests for `LibraryManager` and library routes |
| `backend/tests/test_utils.py` | MODIFY | Add variable-expansion test cases |
| `backend/pyproject.toml` | MODIFY | Add `python-ulid` dependency |

### Frontend

| Path | Action | Responsibility |
|---|---|---|
| `src/lib/caret-position.ts` | CREATE | Vendored mirrored-div caret-to-pixel algorithm |
| `src/lib/api.ts` | MODIFY | `Variable`, `SavedPrompt` interfaces, `api.library.*` methods |
| `src/hooks/useLibrary.ts` | CREATE | Thin client over library endpoints with `useOptimistic` |
| `src/components/Library.tsx` | CREATE | Tab shell with sub-tab bar, empty states |
| `src/components/VariableEditor.tsx` | CREATE | Two-column variable list + editor |
| `src/components/SavedPromptEditor.tsx` | CREATE | Two-column saved-prompt list + editor (stage 2) |
| `src/components/PromptAutocomplete.tsx` | CREATE | Generic WAI-ARIA combobox dropdown, reusable for stages 1 & 3 |
| `src/components/PromptOverlay.tsx` | CREATE | Transparent-textarea syntax highlighting layer |
| `src/components/IconRail.tsx` | MODIFY | Add library entry and `Cmd+4` shortcut |
| `src/components/GenerateView.tsx` | MODIFY | Wire autocomplete + overlay + `$` pill + save preset button |
| `src/App.tsx` | MODIFY | `library` AppSection, `handleLoadPreset` (stage 2), keyboard shortcut |
| `src/styles.css` | MODIFY | Library + autocomplete + overlay styles |
| `src-tauri/Cargo.toml` | MODIFY | Add `tauri-plugin-dialog` (stage 4) |
| `src-tauri/capabilities/default.json` | MODIFY | Add `dialog:default` permission (stage 4) |

---

## Stage 1 — Variable Foundation

End-to-end working variable system: create a variable in the Library tab, reference it with `$name` in the prompt bar, generate, see the expansion in backend logs and the resulting gallery entry.

### Task 1: Add `python-ulid` dependency

**Files:**
- Modify: `backend/pyproject.toml`

- [ ] **Step 1: Open `backend/pyproject.toml` and locate the `dependencies` list**

- [ ] **Step 2: Add `python-ulid`**

Add `"python-ulid>=2.7"` to the main `dependencies` list (not `dev` or `perf` extras).

- [ ] **Step 3: Install**

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
pip install -e .
python -c "from ulid import ULID; print(ULID())"
```

Expected: prints a 26-char ULID string.

- [ ] **Step 4: Commit**

```bash
cd /Users/rafael/Code/Flopsy
git add backend/pyproject.toml
git commit -m "chore(library): add python-ulid dependency"
```

### Task 2: Create `atomic_write_json` helper

**Files:**
- Create: `backend/flopsy/library.py`
- Create: `backend/tests/test_library.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_library.py`:

```python
"""Tests for LibraryManager and library helpers."""

import json
import os
from pathlib import Path

import pytest


def test_atomic_write_json_creates_file(tmp_path: Path) -> None:
    from flopsy.library import atomic_write_json

    target = tmp_path / "library.json"
    payload = {"schema_version": 1, "variables": [], "saved_prompts": []}

    atomic_write_json(target, payload)

    assert target.exists()
    loaded = json.loads(target.read_text())
    assert loaded == payload


def test_atomic_write_json_overwrites_existing(tmp_path: Path) -> None:
    from flopsy.library import atomic_write_json

    target = tmp_path / "library.json"
    target.write_text('{"old": true}')

    atomic_write_json(target, {"new": True})

    assert json.loads(target.read_text()) == {"new": True}


def test_atomic_write_json_no_temp_left_behind(tmp_path: Path) -> None:
    from flopsy.library import atomic_write_json

    target = tmp_path / "library.json"
    atomic_write_json(target, {"ok": True})

    siblings = list(tmp_path.iterdir())
    assert [s.name for s in siblings] == ["library.json"]
```

- [ ] **Step 2: Run test — expect failure**

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
pytest tests/test_library.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'flopsy.library'`.

- [ ] **Step 3: Create `backend/flopsy/library.py` with the helper**

```python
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

logger = logging.getLogger(__name__)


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

    os.replace(tmp, path)

    dir_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

Expected: all 3 tests pass.

- [ ] **Step 5: Commit**

```bash
cd /Users/rafael/Code/Flopsy
git add backend/flopsy/library.py backend/tests/test_library.py
git commit -m "feat(library): add atomic_write_json helper with fsync semantics"
```

### Task 3: Define `Variable` and `LibraryFile` Pydantic models

**Files:**
- Modify: `backend/flopsy/library.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/test_library.py`:

```python
from pydantic import ValidationError


def test_variable_accepts_valid_name() -> None:
    from flopsy.library import Variable

    v = Variable(id="var_01", name="subject", values=["a", "b"], created_at=1, updated_at=1)
    assert v.name == "subject"


@pytest.mark.parametrize("bad_name", ["Subject", "1subject", "sub-ject", "sub ject", "", "a" * 33])
def test_variable_rejects_invalid_name(bad_name: str) -> None:
    from flopsy.library import Variable

    with pytest.raises(ValidationError):
        Variable(id="var_01", name=bad_name, values=["a"], created_at=1, updated_at=1)


def test_variable_rejects_empty_values() -> None:
    from flopsy.library import Variable

    with pytest.raises(ValidationError):
        Variable(id="var_01", name="subject", values=[], created_at=1, updated_at=1)


def test_library_file_defaults() -> None:
    from flopsy.library import LibraryFile

    lf = LibraryFile()
    assert lf.schema_version == 1
    assert lf.variables == []
    assert lf.saved_prompts == []
```

- [ ] **Step 2: Run tests — expect failure**

```bash
pytest tests/test_library.py -v
```

Expected: FAIL with `ImportError: cannot import name 'Variable'`.

- [ ] **Step 3: Add models to `library.py`**

Append to `backend/flopsy/library.py`:

```python
from pydantic import BaseModel, Field, field_validator

NAME_PATTERN = r"^[a-z][a-z0-9_]*$"
NAME_MAX_LEN = 32
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ENTRIES_PER_LIST = 10_000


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
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

Expected: 7+ tests pass (the 4 new + the 3 from Task 2).

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/library.py backend/tests/test_library.py
git commit -m "feat(library): Variable, SavedPrompt, LibraryFile Pydantic models"
```

### Task 4: `LibraryManager` — load, save, and lifecycle

**Files:**
- Modify: `backend/flopsy/library.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/test_library.py`:

```python
from datetime import datetime


@pytest.mark.asyncio
async def test_library_manager_loads_empty_on_missing_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    assert mgr.snapshot() == {}


@pytest.mark.asyncio
async def test_library_manager_roundtrips_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, Variable, LibraryFile

    target = tmp_path / "library.json"
    initial = LibraryFile(
        schema_version=1,
        variables=[
            Variable(id="var_01", name="subject", values=["a", "b"], created_at=100, updated_at=100)
        ],
    )
    target.write_text(initial.model_dump_json())

    mgr = LibraryManager(target)
    await mgr.load()

    assert "subject" in mgr.snapshot()
    assert mgr.snapshot()["subject"] == ["a", "b"]


@pytest.mark.asyncio
async def test_library_manager_renames_broken_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    target = tmp_path / "library.json"
    target.write_text("{not json")

    mgr = LibraryManager(target)
    await mgr.load()

    assert mgr.snapshot() == {}
    broken = list(tmp_path.glob("library.json.broken-*"))
    assert len(broken) == 1


@pytest.mark.asyncio
async def test_library_manager_rejects_oversized_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, MAX_FILE_SIZE_BYTES

    target = tmp_path / "library.json"
    target.write_bytes(b"x" * (MAX_FILE_SIZE_BYTES + 1))

    mgr = LibraryManager(target)
    await mgr.load()

    assert mgr.snapshot() == {}
    broken = list(tmp_path.glob("library.json.broken-*"))
    assert len(broken) == 1
```

Also add `pytest-asyncio` to dev deps if not present:

```bash
cd backend
pip install pytest-asyncio
python -c "import pytest_asyncio; print(pytest_asyncio.__version__)"
```

Ensure `backend/pyproject.toml` has `pytest-asyncio` under `[project.optional-dependencies]` → `dev`. Ensure `backend/pytest.ini` or `pyproject.toml` sets `asyncio_mode = "auto"`:

If not set, add to `backend/pyproject.toml`:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
```

- [ ] **Step 2: Run tests — expect failure**

```bash
pytest tests/test_library.py -v
```

Expected: FAIL with `ImportError: cannot import name 'LibraryManager'`.

- [ ] **Step 3: Add `LibraryManager` to `library.py`**

Append to `backend/flopsy/library.py`:

```python
import asyncio
from datetime import datetime


class LibraryFormatError(Exception):
    """Raised when library.json is unloadable (corrupt, oversized, unknown schema)."""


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
        """Return a plain dict of {name: values} for variable expansion.
        No lock — reads are safe on the model copy."""
        return {v.name: list(v.values) for v in self._data.variables}

    async def save(self) -> None:
        """Serialize the current state to disk atomically. Caller must hold the lock."""
        atomic_write_json(self._path, self._data.model_dump(mode="json"))
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/library.py backend/tests/test_library.py backend/pyproject.toml
git commit -m "feat(library): LibraryManager with load + snapshot + broken-file recovery"
```

### Task 5: `LibraryManager` CRUD for variables

**Files:**
- Modify: `backend/flopsy/library.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/test_library.py`:

```python
@pytest.mark.asyncio
async def test_create_variable(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    v = await mgr.create_variable(name="subject", values=["a", "b"])
    assert v.name == "subject"
    assert v.id.startswith("var_")
    assert mgr.snapshot() == {"subject": ["a", "b"]}


@pytest.mark.asyncio
async def test_create_variable_rejects_duplicate_name(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NameCollisionError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])

    with pytest.raises(NameCollisionError):
        await mgr.create_variable(name="subject", values=["x"])


@pytest.mark.asyncio
async def test_update_variable_partial(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    v = await mgr.create_variable(name="subject", values=["a"])

    updated = await mgr.update_variable(v.id, values=["x", "y"])
    assert updated.values == ["x", "y"]
    assert updated.name == "subject"  # unchanged


@pytest.mark.asyncio
async def test_delete_variable(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    v = await mgr.create_variable(name="subject", values=["a"])

    await mgr.delete_variable(v.id)
    assert mgr.snapshot() == {}


@pytest.mark.asyncio
async def test_crud_persists_to_disk(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    target = tmp_path / "library.json"

    mgr1 = LibraryManager(target)
    await mgr1.load()
    await mgr1.create_variable(name="subject", values=["a", "b"])

    mgr2 = LibraryManager(target)
    await mgr2.load()
    assert mgr2.snapshot() == {"subject": ["a", "b"]}


@pytest.mark.asyncio
async def test_update_unknown_id_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NotFoundError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    with pytest.raises(NotFoundError):
        await mgr.update_variable("var_missing", values=["a"])
```

- [ ] **Step 2: Run tests — expect failure**

```bash
pytest tests/test_library.py -v
```

Expected: FAIL with `ImportError: cannot import name 'NameCollisionError'`.

- [ ] **Step 3: Add CRUD methods to `LibraryManager`**

Add to the top of `backend/flopsy/library.py`:

```python
import time
from ulid import ULID
```

Add exception classes after `LibraryFormatError`:

```python
class NotFoundError(Exception):
    """Raised when update/delete targets an unknown id."""


class NameCollisionError(Exception):
    """Raised when create/rename would produce a duplicate variable name."""
```

Add methods to `LibraryManager` (inside the class):

```python
    async def list_variables(self) -> list[Variable]:
        return list(self._data.variables)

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
        self, var_id: str, *, name: str | None = None, values: list[str] | None = None
    ) -> Variable:
        async with self._lock:
            for i, v in enumerate(self._data.variables):
                if v.id == var_id:
                    new_name = name if name is not None else v.name
                    new_values = values if values is not None else v.values
                    if name is not None and name != v.name:
                        if any(other.name == name for other in self._data.variables if other.id != var_id):
                            raise NameCollisionError(f"Variable {name!r} already exists")
                    updated = Variable(
                        id=v.id,
                        name=new_name,
                        values=new_values,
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
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/library.py backend/tests/test_library.py
git commit -m "feat(library): variable CRUD with collision and not-found errors"
```

### Task 6: `expand_prompt_variables` in `utils.py`

**Files:**
- Modify: `backend/flopsy/utils.py`
- Modify: `backend/tests/test_utils.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/test_utils.py`:

```python
def test_expand_prompt_variables_basic() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject cat",
        variables={"subject": ["orange", "black", "white"]},
    )
    assert result == "a {orange|black|white} cat"


def test_expand_prompt_variables_multiple_refs() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "$subject wearing $outfit",
        variables={"subject": ["a", "b"], "outfit": ["x", "y"]},
    )
    assert result == "{a|b} wearing {x|y}"


def test_expand_prompt_variables_unknown_passes_through() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $unknown cat",
        variables={"subject": ["orange"]},
    )
    assert result == "a $unknown cat"


def test_expand_prompt_variables_respects_word_boundary() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject, wearing",
        variables={"subject": ["cat"]},
    )
    assert result == "a {cat}, wearing"


def test_expand_prompt_variables_empty_variables() -> None:
    from flopsy.utils import expand_prompt_variables

    assert expand_prompt_variables("$subject", variables={}) == "$subject"


def test_expand_prompt_variables_empty_text() -> None:
    from flopsy.utils import expand_prompt_variables

    assert expand_prompt_variables("", variables={"subject": ["a"]}) == ""
```

- [ ] **Step 2: Run tests — expect failure**

```bash
pytest tests/test_utils.py -v
```

Expected: FAIL with `ImportError: cannot import name 'expand_prompt_variables'`.

- [ ] **Step 3: Add to `utils.py`**

Edit `backend/flopsy/utils.py`. After the `_WILDCARD_RE` definition, add:

```python
_VARIABLE_RE = re.compile(r"\$([a-z][a-z0-9_]*)")
```

After `expand_prompt_wildcards`, add:

```python
def expand_prompt_variables(
    text: str,
    variables: dict[str, list[str]],
    pins: dict[str, str] | None = None,
) -> str:
    """Rewrite $name references to {opt1|opt2|...} wildcard groups.

    Unknown names pass through literally (logged as warning) — a typo must not
    break generation. Pins (stage 3) resolve $name directly to the pinned value
    instead of going through the wildcard pass.
    """
    if not text or "$" not in text:
        return text

    pins = pins or {}

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in pins:
            return pins[name]
        if name in variables:
            return "{" + "|".join(variables[name]) + "}"
        logger.warning("Unknown variable in prompt: $%s", name)
        return match.group(0)

    return _VARIABLE_RE.sub(replace, text)
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_utils.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/utils.py backend/tests/test_utils.py
git commit -m "feat(library): expand_prompt_variables pre-pass in utils"
```

### Task 7: Wire `expand_prompt_variables` into `engine.py`

**Files:**
- Modify: `backend/flopsy/engine.py`

- [ ] **Step 1: Open `backend/flopsy/engine.py` at line ~428 (in `generate_image`, right before the wildcard expansion)**

Find this block (around line 431–438):

```python
        # Wildcards keyed on the resolved seed so remixes reproduce the same picks.
        # Negative prompt uses a decorrelated stream so it doesn't mirror positive picks.
        original_prompt = request.prompt
        request.prompt = expand_prompt_wildcards(request.prompt, seed)
        if request.negative_prompt:
            request.negative_prompt = expand_prompt_wildcards(request.negative_prompt, seed ^ 0x5AFE)
        if request.prompt != original_prompt:
            logger.info(f"Expanded wildcards: {original_prompt!r} -> {request.prompt!r}")
```

- [ ] **Step 2: Update the import at the top of the file**

Find the line:
```python
from flopsy.utils import expand_prompt_wildcards, safe_model_name
```

Change to:
```python
from flopsy.utils import expand_prompt_variables, expand_prompt_wildcards, safe_model_name
```

- [ ] **Step 3: Insert the variables pre-pass**

Replace the block from Step 1 with:

```python
        # Pre-pass: expand $name variable refs into {a|b|c} wildcard groups.
        # Must come before the wildcard pass so the wildcard pass picks from
        # the variable's values. Unknown names pass through literally.
        original_prompt = request.prompt
        variables = self._library.snapshot() if self._library else {}
        request.prompt = expand_prompt_variables(request.prompt, variables)
        if request.negative_prompt:
            request.negative_prompt = expand_prompt_variables(request.negative_prompt, variables)

        # Wildcards keyed on the resolved seed so remixes reproduce the same picks.
        # Negative prompt uses a decorrelated stream so it doesn't mirror positive picks.
        request.prompt = expand_prompt_wildcards(request.prompt, seed)
        if request.negative_prompt:
            request.negative_prompt = expand_prompt_wildcards(request.negative_prompt, seed ^ 0x5AFE)
        if request.prompt != original_prompt:
            logger.info(f"Expanded prompt: {original_prompt!r} -> {request.prompt!r}")
```

- [ ] **Step 4: Add `_library` attribute to `InferenceEngine.__init__`**

Find `class InferenceEngine:` and its `__init__`. Add:

```python
        self._library = None  # set by server lifespan via set_library()
```

Then add a method (anywhere in the class):

```python
    def set_library(self, library) -> None:
        """Called by the FastAPI lifespan after LibraryManager is ready."""
        self._library = library
```

- [ ] **Step 5: Run existing tests to verify nothing regressed**

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
pytest tests/ -v --ignore=tests/test_backend_diffusers.py --ignore=tests/test_backend_mlx.py
```

(Ignoring backend-specific integration tests since they may require GPU fixtures.)

Expected: no new failures. The engine import resolves.

- [ ] **Step 6: Commit**

```bash
git add backend/flopsy/engine.py
git commit -m "feat(library): wire variable pre-pass into engine generate"
```

### Task 8: `get_library` dependency and lifespan wiring in `server.py`

**Files:**
- Modify: `backend/flopsy/server.py`

- [ ] **Step 1: Add import**

Near the top of `server.py` (after the existing flopsy imports):

```python
from flopsy.library import LibraryManager, NotFoundError, NameCollisionError
```

- [ ] **Step 2: Add `get_library` dependency function**

After the `logger = logging.getLogger("flopsy")` line (around line 36), add:

```python
from fastapi import Depends, Request


def get_library(request: Request) -> LibraryManager:
    """FastAPI dependency that returns the LibraryManager from app.state."""
    return request.app.state.library
```

- [ ] **Step 3: Wire into lifespan**

Find the `lifespan` function (around line 51). Inside, after `engine = InferenceEngine(profile=hw_profile)` and before `download_mgr = DownloadManager()`, add:

```python
    from pathlib import Path as _Path
    library = LibraryManager(_Path.home() / ".flopsy" / "library.json")
    await library.load()
    app.state.library = library
    engine.set_library(library)
```

- [ ] **Step 4: Verify it boots**

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
# Start and stop — make sure lifespan runs cleanly
timeout 3 flopsy-backend 2>&1 | head -30 || true
```

Expected: starts, logs show "Flopsy backend starting up", no exceptions around library init.

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/server.py
git commit -m "feat(library): wire LibraryManager into server lifespan"
```

### Task 9: Variable CRUD routes

**Files:**
- Modify: `backend/flopsy/server.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing integration tests**

Append to `backend/tests/test_library.py`:

```python
from fastapi.testclient import TestClient


@pytest.fixture
def client_with_library(tmp_path: Path):
    from flopsy.server import app, get_library
    from flopsy.library import LibraryManager

    library = LibraryManager(tmp_path / "library.json")

    async def override_get_library():
        return library

    app.dependency_overrides[get_library] = override_get_library
    # Load the empty library before first request
    import asyncio as _asyncio
    _asyncio.get_event_loop().run_until_complete(library.load())
    try:
        yield TestClient(app), library
    finally:
        app.dependency_overrides.clear()


def test_post_variable_returns_201(client_with_library) -> None:
    client, _ = client_with_library
    r = client.post("/api/library/variables", json={"name": "subject", "values": ["a", "b"]})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "subject"
    assert body["values"] == ["a", "b"]
    assert body["id"].startswith("var_")


def test_get_variables_after_post(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["a"]})
    r = client.get("/api/library/variables")
    assert r.status_code == 200
    assert len(r.json()["variables"]) == 1


def test_post_duplicate_name_returns_409(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["a"]})
    r = client.post("/api/library/variables", json={"name": "subject", "values": ["x"]})
    assert r.status_code == 409


def test_post_empty_values_returns_422(client_with_library) -> None:
    client, _ = client_with_library
    r = client.post("/api/library/variables", json={"name": "subject", "values": []})
    # Pydantic's min_length=1 → 422
    assert r.status_code == 422


def test_patch_variable(client_with_library) -> None:
    client, _ = client_with_library
    created = client.post("/api/library/variables", json={"name": "subject", "values": ["a"]}).json()
    r = client.patch(f"/api/library/variables/{created['id']}", json={"values": ["x", "y"]})
    assert r.status_code == 200
    assert r.json()["values"] == ["x", "y"]


def test_delete_variable_returns_204_empty_body(client_with_library) -> None:
    client, _ = client_with_library
    created = client.post("/api/library/variables", json={"name": "subject", "values": ["a"]}).json()
    r = client.delete(f"/api/library/variables/{created['id']}")
    assert r.status_code == 204
    assert r.content == b""


def test_delete_unknown_returns_404(client_with_library) -> None:
    client, _ = client_with_library
    r = client.delete("/api/library/variables/var_missing")
    assert r.status_code == 404
```

- [ ] **Step 2: Run tests — expect failure**

```bash
pytest tests/test_library.py -v
```

Expected: FAIL with 404 on `/api/library/variables` (routes don't exist).

- [ ] **Step 3: Add routes to `server.py`**

After the existing `/api/hardware` route (around line 161), add:

```python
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


class VariableUpdateRequest(BaseModel):
    name: str | None = None
    values: list[str] | None = None


def _variable_to_response(v) -> VariableResponse:
    return VariableResponse(
        id=v.id, name=v.name, values=list(v.values),
        created_at=v.created_at, updated_at=v.updated_at,
    )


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
    except ValueError as e:
        raise HTTPException(400, str(e))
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


@app.delete("/api/library/variables/{var_id}", status_code=204)
async def delete_variable(var_id: str, library: LibraryManager = Depends(get_library)):
    try:
        await library.delete_variable(var_id)
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    return Response(status_code=204)
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

Expected: all integration tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/server.py backend/tests/test_library.py
git commit -m "feat(library): variable CRUD routes under /api/library/variables"
```

### Task 10: Manual backend smoke test + lint

**Files:** none

- [ ] **Step 1: Start the backend**

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
flopsy-backend &
sleep 2
```

- [ ] **Step 2: Exercise the routes via curl**

```bash
curl -s http://127.0.0.1:18423/api/library/variables | python -m json.tool
# Expect: {"variables": []}

curl -s -X POST http://127.0.0.1:18423/api/library/variables \
  -H "Content-Type: application/json" \
  -d '{"name": "subject", "values": ["orange cat", "black dog"]}' | python -m json.tool
# Expect: created variable with id

curl -s http://127.0.0.1:18423/api/library/variables | python -m json.tool
# Expect: one entry

cat ~/.flopsy/library.json
# Expect: JSON with the created variable
```

- [ ] **Step 3: Stop the backend**

```bash
lsof -ti:18423 | xargs kill -9 || true
```

- [ ] **Step 4: Run ruff**

```bash
cd /Users/rafael/Code/Flopsy/backend
ruff check .
```

Expected: no errors (fix any reported issues before proceeding).

- [ ] **Step 5: Commit any lint fixes**

If ruff made fixes:

```bash
git add backend/
git commit -m "chore(library): ruff cleanup"
```

Otherwise skip.

### Task 11: Frontend — `Variable` interface and API client methods

**Files:**
- Modify: `src/lib/api.ts`

- [ ] **Step 1: Add `Variable` interface**

Find the existing `export interface ModelInfo {` in `src/lib/api.ts`. Add after it (or in a logical nearby location):

```typescript
// ── Library ─────────────────────────────────────────────────────

export interface Variable {
  id: string;
  name: string;
  values: string[];
  created_at: number;
  updated_at: number;
}

export interface VariableListResponse {
  variables: Variable[];
}

export interface VariableCreateRequest {
  name: string;
  values: string[];
}

export interface VariableUpdateRequest {
  name?: string;
  values?: string[];
}
```

- [ ] **Step 2: Add library methods to the `api` object**

Find the `export const api = {` block near the bottom of `src/lib/api.ts`. Add a `library` nested object:

```typescript
  library: {
    variables: {
      list: (): Promise<VariableListResponse> =>
        request("/api/library/variables"),
      create: (body: VariableCreateRequest): Promise<Variable> =>
        request("/api/library/variables", {
          method: "POST",
          body: JSON.stringify(body),
        }),
      update: (id: string, body: VariableUpdateRequest): Promise<Variable> =>
        request(`/api/library/variables/${id}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        }),
      delete: (id: string): Promise<void> =>
        fetch(`${BASE_URL}/api/library/variables/${id}`, { method: "DELETE" })
          .then((r) => {
            if (!r.ok) throw new Error(`Delete failed: ${r.status}`);
          }),
    },
  },
```

Note: `delete` uses raw `fetch` because `request<T>` always tries to parse JSON, and 204 has an empty body.

- [ ] **Step 3: Verify TypeScript compile**

```bash
cd /Users/rafael/Code/Flopsy
npm run build
```

Expected: compile succeeds. Fix any type errors before committing.

- [ ] **Step 4: Commit**

```bash
git add src/lib/api.ts
git commit -m "feat(library): frontend Variable types and api.library client"
```

### Task 12: Vendor `caret-position.ts`

**Files:**
- Create: `src/lib/caret-position.ts`

- [ ] **Step 1: Create the file**

Create `src/lib/caret-position.ts` with a ~80-line mirrored-div implementation. The algorithm: create a hidden `<div>` absolutely positioned at (-9999, -9999), copy every computed style from the textarea that affects text layout (font, padding, border, whitespace, word-break), put the textarea's value up to the caret position into the div, append a marker span, read the span's `offsetTop`/`offsetLeft`, destroy the div.

```typescript
/**
 * Return the (x, y) pixel coordinates of the caret inside a textarea.
 *
 * Uses the well-known mirrored-div technique: clone the textarea's layout
 * into a hidden div, insert a marker span at the caret position, read the
 * marker's offset. Vendored locally because the historical package
 * `textarea-caret-position` is unmaintained (unpublished 11+ years).
 *
 * Origin: public-domain mirrored-div technique (component/textarea-caret-position),
 * adapted for TypeScript and Flopsy's needs.
 */

const PROPERTIES: (keyof CSSStyleDeclaration)[] = [
  "direction",
  "boxSizing",
  "width",
  "height",
  "overflowX",
  "overflowY",
  "borderTopWidth",
  "borderRightWidth",
  "borderBottomWidth",
  "borderLeftWidth",
  "borderStyle",
  "paddingTop",
  "paddingRight",
  "paddingBottom",
  "paddingLeft",
  "fontStyle",
  "fontVariant",
  "fontWeight",
  "fontStretch",
  "fontSize",
  "fontSizeAdjust",
  "lineHeight",
  "fontFamily",
  "textAlign",
  "textTransform",
  "textIndent",
  "textDecoration",
  "letterSpacing",
  "wordSpacing",
  "tabSize",
  "MozTabSize" as keyof CSSStyleDeclaration,
];

export interface CaretCoordinates {
  top: number;
  left: number;
  height: number;
}

export function getCaretCoordinates(
  element: HTMLTextAreaElement,
  position: number,
): CaretCoordinates {
  const div = document.createElement("div");
  div.id = "input-textarea-caret-position-mirror-div";
  document.body.appendChild(div);

  const style = div.style;
  const computed = window.getComputedStyle(element);

  style.whiteSpace = "pre-wrap";
  style.wordWrap = "break-word";
  style.position = "absolute";
  style.visibility = "hidden";

  for (const prop of PROPERTIES) {
    const value = computed[prop];
    if (value != null) {
      (style as any)[prop] = value;
    }
  }

  div.textContent = element.value.substring(0, position);

  const span = document.createElement("span");
  span.textContent = element.value.substring(position) || ".";
  div.appendChild(span);

  const coordinates: CaretCoordinates = {
    top: span.offsetTop + parseInt(computed.borderTopWidth, 10),
    left: span.offsetLeft + parseInt(computed.borderLeftWidth, 10),
    height: parseInt(computed.lineHeight, 10),
  };

  document.body.removeChild(div);
  return coordinates;
}
```

- [ ] **Step 2: Verify TypeScript compile**

```bash
cd /Users/rafael/Code/Flopsy
npm run build
```

Expected: compiles cleanly.

- [ ] **Step 3: Commit**

```bash
git add src/lib/caret-position.ts
git commit -m "feat(library): vendor caret-position algorithm for autocomplete anchor"
```

### Task 13: `useLibrary` hook

**Files:**
- Create: `src/hooks/useLibrary.ts`

- [ ] **Step 1: Create the hook**

```typescript
import { useCallback, useEffect, useOptimistic, useState, useTransition } from "react";
import { Variable, VariableCreateRequest, VariableUpdateRequest, api } from "../lib/api";

type Action =
  | { type: "create"; variable: Variable }
  | { type: "update"; variable: Variable }
  | { type: "delete"; id: string };

function reducer(state: Variable[], action: Action): Variable[] {
  switch (action.type) {
    case "create":
      return [...state, action.variable];
    case "update":
      return state.map((v) => (v.id === action.variable.id ? action.variable : v));
    case "delete":
      return state.filter((v) => v.id !== action.id);
  }
}

export function useLibrary() {
  const [variables, setVariables] = useState<Variable[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [optimistic, applyOptimistic] = useOptimistic(variables, reducer);
  const [, startTx] = useTransition();

  const refetch = useCallback(async () => {
    try {
      const { variables: list } = await api.library.variables.list();
      setVariables(list);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refetch();
  }, [refetch]);

  const createVariable = useCallback(
    (body: VariableCreateRequest) =>
      new Promise<Variable>((resolve, reject) => {
        startTx(async () => {
          const temp: Variable = {
            id: `tmp_${Date.now()}`,
            name: body.name,
            values: body.values,
            created_at: Math.floor(Date.now() / 1000),
            updated_at: Math.floor(Date.now() / 1000),
          };
          applyOptimistic({ type: "create", variable: temp });
          try {
            const real = await api.library.variables.create(body);
            setVariables((prev) => [...prev, real]);
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimistic, refetch],
  );

  const updateVariable = useCallback(
    (id: string, body: VariableUpdateRequest) =>
      new Promise<Variable>((resolve, reject) => {
        startTx(async () => {
          const existing = variables.find((v) => v.id === id);
          if (!existing) return reject(new Error("Variable not found"));
          const temp: Variable = { ...existing, ...body, updated_at: Math.floor(Date.now() / 1000) };
          applyOptimistic({ type: "update", variable: temp });
          try {
            const real = await api.library.variables.update(id, body);
            setVariables((prev) => prev.map((v) => (v.id === id ? real : v)));
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimistic, refetch, variables],
  );

  const deleteVariable = useCallback(
    (id: string) =>
      new Promise<void>((resolve, reject) => {
        startTx(async () => {
          applyOptimistic({ type: "delete", id });
          try {
            await api.library.variables.delete(id);
            setVariables((prev) => prev.filter((v) => v.id !== id));
            resolve();
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimistic, refetch],
  );

  return {
    variables: optimistic,
    loading,
    error,
    refetch,
    createVariable,
    updateVariable,
    deleteVariable,
  };
}
```

- [ ] **Step 2: Verify compile**

```bash
npm run build
```

- [ ] **Step 3: Commit**

```bash
git add src/hooks/useLibrary.ts
git commit -m "feat(library): useLibrary hook with useOptimistic + useTransition"
```

### Task 14: `PromptAutocomplete` component

**Files:**
- Create: `src/components/PromptAutocomplete.tsx`

- [ ] **Step 1: Create the component**

```tsx
/**
 * PromptAutocomplete — WAI-ARIA combobox dropdown for a textarea.
 *
 * Generic: takes items as a prop so stage 1 (variable names) and stage 3
 * (variable values for pinning) can use the same component. DOM focus stays
 * on the textarea; listbox focus is driven by aria-activedescendant.
 */

import { useEffect, useRef, useState } from "react";
import { getCaretCoordinates } from "../lib/caret-position";

export interface AutocompleteItem {
  id: string;
  label: string;
  description?: string;
}

interface Props {
  textarea: HTMLTextAreaElement | null;
  items: AutocompleteItem[];
  open: boolean;
  query: string;
  onSelect: (item: AutocompleteItem) => void;
  onClose: () => void;
}

function filterItems(items: AutocompleteItem[], query: string): AutocompleteItem[] {
  if (!query) return items;
  const q = query.toLowerCase();
  const prefix = items.filter((i) => i.label.toLowerCase().startsWith(q));
  const substring = items.filter(
    (i) => !i.label.toLowerCase().startsWith(q) && i.label.toLowerCase().includes(q),
  );
  return [...prefix, ...substring];
}

export default function PromptAutocomplete({
  textarea,
  items,
  open,
  query,
  onSelect,
  onClose,
}: Props) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [position, setPosition] = useState({ top: 0, left: 0 });
  const listboxRef = useRef<HTMLUListElement | null>(null);

  const filtered = filterItems(items, query);
  const listboxId = "prompt-autocomplete-listbox";

  useEffect(() => {
    setActiveIndex(0);
  }, [query, open]);

  useEffect(() => {
    if (!open || !textarea) return;
    const caret = getCaretCoordinates(textarea, textarea.selectionStart);
    const rect = textarea.getBoundingClientRect();
    setPosition({
      top: rect.top + caret.top + caret.height - textarea.scrollTop,
      left: rect.left + caret.left - textarea.scrollLeft,
    });
  }, [open, textarea, query]);

  useEffect(() => {
    if (!open || !textarea) return;
    const handler = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIndex((i) => Math.min(i + 1, filtered.length - 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIndex((i) => Math.max(i - 1, 0));
      } else if (e.key === "Enter" || e.key === "Tab") {
        if (filtered[activeIndex]) {
          e.preventDefault();
          onSelect(filtered[activeIndex]);
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    textarea.addEventListener("keydown", handler);
    return () => textarea.removeEventListener("keydown", handler);
  }, [open, textarea, filtered, activeIndex, onSelect, onClose]);

  useEffect(() => {
    if (!open || !listboxRef.current) return;
    const active = listboxRef.current.querySelector<HTMLLIElement>(
      `[data-index="${activeIndex}"]`,
    );
    active?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, open]);

  useEffect(() => {
    if (!open) return;
    const handler = (e: MouseEvent) => {
      if (listboxRef.current?.contains(e.target as Node)) return;
      if (e.target === textarea) return;
      onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open, textarea, onClose]);

  useEffect(() => {
    if (!textarea) return;
    textarea.setAttribute("role", "combobox");
    textarea.setAttribute("aria-autocomplete", "list");
    textarea.setAttribute("aria-expanded", open ? "true" : "false");
    textarea.setAttribute("aria-controls", listboxId);
    if (open && filtered[activeIndex]) {
      textarea.setAttribute("aria-activedescendant", `${listboxId}-${activeIndex}`);
    } else {
      textarea.removeAttribute("aria-activedescendant");
    }
    return () => {
      textarea.removeAttribute("role");
      textarea.removeAttribute("aria-autocomplete");
      textarea.removeAttribute("aria-expanded");
      textarea.removeAttribute("aria-controls");
      textarea.removeAttribute("aria-activedescendant");
    };
  }, [textarea, open, activeIndex, filtered]);

  if (!open || filtered.length === 0) return null;

  return (
    <ul
      ref={listboxRef}
      id={listboxId}
      role="listbox"
      className="prompt-autocomplete"
      style={{ position: "fixed", top: position.top, left: position.left }}
    >
      {filtered.map((item, i) => (
        <li
          key={item.id}
          id={`${listboxId}-${i}`}
          data-index={i}
          role="option"
          aria-selected={i === activeIndex}
          className={`prompt-autocomplete__item ${
            i === activeIndex ? "prompt-autocomplete__item--active" : ""
          }`}
          onMouseDown={(e) => {
            e.preventDefault();
            onSelect(item);
          }}
        >
          <span className="prompt-autocomplete__label">{item.label}</span>
          {item.description && (
            <span className="prompt-autocomplete__desc">{item.description}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
```

- [ ] **Step 2: Verify compile**

```bash
npm run build
```

- [ ] **Step 3: Commit**

```bash
git add src/components/PromptAutocomplete.tsx
git commit -m "feat(library): PromptAutocomplete WAI-ARIA combobox component"
```

### Task 15: `VariableEditor` component

**Files:**
- Create: `src/components/VariableEditor.tsx`

- [ ] **Step 1: Create the component**

```tsx
/**
 * VariableEditor — two-column list + editor for the Variables sub-tab.
 */

import { useEffect, useState } from "react";
import { Variable } from "../lib/api";

interface Props {
  variables: Variable[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onCreate: (name: string, values: string[]) => Promise<void>;
  onUpdate: (id: string, patch: { name?: string; values?: string[] }) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
}

const NAME_PATTERN = /^[a-z][a-z0-9_]*$/;

export default function VariableEditor({
  variables,
  selectedId,
  onSelect,
  onCreate,
  onUpdate,
  onDelete,
}: Props) {
  const [search, setSearch] = useState("");
  const [draftName, setDraftName] = useState("");
  const [draftValues, setDraftValues] = useState<string[]>(["", ""]);
  const [nameError, setNameError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const selected = variables.find((v) => v.id === selectedId) ?? null;
  const filtered = variables.filter((v) =>
    v.name.toLowerCase().includes(search.toLowerCase()),
  );

  useEffect(() => {
    if (selected) {
      setDraftName(selected.name);
      setDraftValues(selected.values.length > 0 ? [...selected.values] : [""]);
      setNameError(null);
      setConfirmDelete(false);
    } else {
      setDraftName("");
      setDraftValues(["", ""]);
    }
  }, [selectedId]);

  const handleNameBlur = async () => {
    if (!selected) return;
    if (draftName === selected.name) return;
    if (!NAME_PATTERN.test(draftName)) {
      setNameError("Lowercase letters, digits, underscores. Must start with a letter.");
      setDraftName(selected.name);
      return;
    }
    try {
      await onUpdate(selected.id, { name: draftName });
      setNameError(null);
    } catch (e) {
      setNameError(e instanceof Error ? e.message : "Failed to rename");
      setDraftName(selected.name);
    }
  };

  const handleValueChange = (i: number, value: string) => {
    const next = [...draftValues];
    next[i] = value;
    setDraftValues(next);
  };

  const handleValueBlur = async () => {
    if (!selected) return;
    const cleaned = draftValues.map((v) => v.trim()).filter((v) => v.length > 0);
    if (cleaned.length === 0) return;
    if (JSON.stringify(cleaned) === JSON.stringify(selected.values)) return;
    try {
      await onUpdate(selected.id, { values: cleaned });
    } catch (e) {
      console.error(e);
    }
  };

  const handleCreate = async () => {
    const name = "my_variable";
    const unique = variables.some((v) => v.name === name) ? `${name}_${Date.now()}` : name;
    await onCreate(unique, ["value one", "value two"]);
  };

  const handleDelete = async () => {
    if (!selected) return;
    await onDelete(selected.id);
    onSelect(null);
  };

  if (variables.length === 0) {
    return (
      <div className="library__empty">
        <h3>Name once, reuse everywhere.</h3>
        <p>
          Variables are named lists you can drop into any prompt with <code>$name</code>.
          Then type <code>$</code> in the prompt bar to pick one.
        </p>
        <button className="library__cta" onClick={handleCreate}>
          Create your first variable
        </button>
      </div>
    );
  }

  return (
    <div className="variable-editor">
      <aside className="variable-editor__list">
        <input
          className="variable-editor__search"
          placeholder="Search variables..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {filtered.map((v) => (
          <button
            key={v.id}
            className={`variable-editor__list-item ${
              v.id === selectedId ? "variable-editor__list-item--active" : ""
            }`}
            onClick={() => onSelect(v.id)}
          >
            <span className="variable-editor__name">${v.name}</span>
            <span className="variable-editor__count">{v.values.length} values</span>
          </button>
        ))}
        <button className="variable-editor__new" onClick={handleCreate}>
          + New variable
        </button>
      </aside>

      <section className="variable-editor__pane">
        {!selected && <p className="variable-editor__hint">Select a variable to edit.</p>}
        {selected && (
          <>
            <div className="variable-editor__name-row">
              <span className="variable-editor__prefix">$</span>
              <input
                className="variable-editor__name-input"
                value={draftName}
                onChange={(e) => setDraftName(e.target.value)}
                onBlur={handleNameBlur}
                aria-label="Variable name"
              />
              <button
                className="variable-editor__delete"
                onClick={() => setConfirmDelete(true)}
              >
                Delete
              </button>
            </div>
            {nameError && <p className="variable-editor__error">{nameError}</p>}

            {confirmDelete && (
              <div className="variable-editor__confirm">
                <p>Delete ${selected.name}?</p>
                <button
                  autoFocus
                  className="variable-editor__confirm-cancel"
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
                <button
                  className="variable-editor__confirm-delete"
                  onClick={handleDelete}
                >
                  Delete
                </button>
              </div>
            )}

            <label className="variable-editor__label">Values</label>
            <ul className="variable-editor__values">
              {draftValues.map((value, i) => (
                <li key={i} className="variable-editor__value-row">
                  <input
                    value={value}
                    onChange={(e) => handleValueChange(i, e.target.value)}
                    onBlur={handleValueBlur}
                    placeholder="Enter value..."
                  />
                  <button onClick={() => setDraftValues(draftValues.filter((_, j) => j !== i))}>
                    ×
                  </button>
                </li>
              ))}
              <li>
                <button onClick={() => setDraftValues([...draftValues, ""])}>
                  + Add value
                </button>
              </li>
            </ul>

            <div className="variable-editor__preview">
              <span className="variable-editor__preview-label">Expansion preview</span>
              <code>
                ${selected.name} → {"{" + selected.values.join(" | ") + "}"}
              </code>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
```

- [ ] **Step 2: Verify compile**

```bash
npm run build
```

- [ ] **Step 3: Commit**

```bash
git add src/components/VariableEditor.tsx
git commit -m "feat(library): VariableEditor two-column list + editor"
```

### Task 16: `Library.tsx` tab shell

**Files:**
- Create: `src/components/Library.tsx`

- [ ] **Step 1: Create the component**

```tsx
/**
 * Library — tab shell with Variables / Saved Prompts sub-tabs.
 *
 * Stage 1: Variables populated, Saved Prompts stubbed.
 * Stage 2: Saved Prompts wired in.
 */

import { useState } from "react";
import VariableEditor from "./VariableEditor";
import { useLibrary } from "../hooks/useLibrary";

type SubTab = "variables" | "prompts";

export default function Library() {
  const [subTab, setSubTab] = useState<SubTab>("variables");
  const [selectedVarId, setSelectedVarId] = useState<string | null>(null);
  const {
    variables,
    loading,
    error,
    createVariable,
    updateVariable,
    deleteVariable,
  } = useLibrary();

  if (loading) {
    return <div className="library__loading">Loading library...</div>;
  }
  if (error) {
    return <div className="library__error">Library error: {error}</div>;
  }

  return (
    <div className="library">
      <div className="library__tabs">
        <button
          className={`library__tab ${subTab === "variables" ? "library__tab--active" : ""}`}
          onClick={() => setSubTab("variables")}
        >
          Variables
        </button>
        <button
          className={`library__tab ${subTab === "prompts" ? "library__tab--active" : ""}`}
          onClick={() => setSubTab("prompts")}
        >
          Saved Prompts
        </button>
      </div>

      <div className="library__content">
        {subTab === "variables" && (
          <VariableEditor
            variables={variables}
            selectedId={selectedVarId}
            onSelect={setSelectedVarId}
            onCreate={async (name, values) => {
              const v = await createVariable({ name, values });
              setSelectedVarId(v.id);
            }}
            onUpdate={async (id, patch) => {
              await updateVariable(id, patch);
            }}
            onDelete={deleteVariable}
          />
        )}
        {subTab === "prompts" && (
          <div className="library__stub">
            <p>Saved Prompts — coming in stage 2.</p>
          </div>
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Verify compile**

```bash
npm run build
```

- [ ] **Step 3: Commit**

```bash
git add src/components/Library.tsx
git commit -m "feat(library): Library tab shell with Variables sub-tab"
```

### Task 17: Route `library` in `IconRail` and `App.tsx`

**Files:**
- Modify: `src/components/IconRail.tsx`
- Modify: `src/App.tsx`

- [ ] **Step 1: Update `AppSection` type in `IconRail.tsx`**

Find (line 11):
```typescript
export type AppSection = "generate" | "models" | "gallery" | "console" | "settings";
```

Change to:
```typescript
export type AppSection = "generate" | "models" | "gallery" | "console" | "library" | "settings";
```

- [ ] **Step 2: Add the library entry to `TOP_ITEMS`**

Find (line 30):
```typescript
const TOP_ITEMS: NavItem[] = [
  { id: "generate", icon: "sparkle", label: "Generate", shortcut: "⌘1" },
  { id: "models", icon: "cube", label: "Models", shortcut: "⌘M" },
  { id: "gallery", icon: "grid", label: "Gallery", shortcut: "⌘2" },
  { id: "console", icon: "terminal", label: "Console", shortcut: "⌘3" },
];
```

Change to:
```typescript
const TOP_ITEMS: NavItem[] = [
  { id: "generate", icon: "sparkle", label: "Generate", shortcut: "⌘1" },
  { id: "models", icon: "cube", label: "Models", shortcut: "⌘M" },
  { id: "gallery", icon: "grid", label: "Gallery", shortcut: "⌘2" },
  { id: "console", icon: "terminal", label: "Console", shortcut: "⌘3" },
  { id: "library", icon: "book", label: "Library", shortcut: "⌘4" },
];
```

If `book` is not a known icon in `src/components/Icon.tsx`, use `layers` or another existing one. Check `src/components/Icon.tsx` for available icon names.

- [ ] **Step 3: Add library route to `App.tsx`**

Import at the top of `src/App.tsx`:
```typescript
import Library from "./components/Library";
```

Find the keyboard handler in `App.tsx` (around line 163). Add a branch for `Cmd+4`:

```typescript
        } else if (e.key === "4") {
          e.preventDefault();
          setActiveSection("library");
```

Find the section-rendering block (around line 376, right after the `console` section). Add:

```tsx
          {activeSection === "library" && (
            <div className="app__section">
              <Library />
            </div>
          )}
```

- [ ] **Step 4: Verify compile**

```bash
npm run build
```

- [ ] **Step 5: Commit**

```bash
git add src/components/IconRail.tsx src/App.tsx
git commit -m "feat(library): route Library tab with Cmd+4 shortcut"
```

### Task 18: Wire `PromptAutocomplete` into `GenerateView`

**Files:**
- Modify: `src/components/GenerateView.tsx`

- [ ] **Step 1: Add imports and state**

At the top of `GenerateView.tsx`, add:

```typescript
import PromptAutocomplete, { AutocompleteItem } from "./PromptAutocomplete";
import { useLibrary } from "../hooks/useLibrary";
```

Inside `GenerateView` function, after the existing `useState` calls, add:

```typescript
  const { variables } = useLibrary();
  const [autocompleteOpen, setAutocompleteOpen] = useState(false);
  const [autocompleteQuery, setAutocompleteQuery] = useState("");
  const [autocompleteTarget, setAutocompleteTarget] = useState<HTMLTextAreaElement | null>(null);

  const autocompleteItems: AutocompleteItem[] = variables.map((v) => ({
    id: v.id,
    label: v.name,
    description: `${v.values.length} values`,
  }));
```

- [ ] **Step 2: Add a helper to detect `$` trigger**

Inside the component, add:

```typescript
  const updateAutocomplete = (textarea: HTMLTextAreaElement) => {
    const before = textarea.value.substring(0, textarea.selectionStart);
    const match = before.match(/\$([a-z][a-z0-9_]*)?$/);
    if (match) {
      setAutocompleteOpen(true);
      setAutocompleteQuery(match[1] ?? "");
      setAutocompleteTarget(textarea);
    } else {
      setAutocompleteOpen(false);
    }
  };

  const handleAutocompleteSelect = (item: AutocompleteItem) => {
    const ta = autocompleteTarget;
    if (!ta) return;
    const before = ta.value.substring(0, ta.selectionStart);
    const after = ta.value.substring(ta.selectionStart);
    const match = before.match(/\$([a-z][a-z0-9_]*)?$/);
    if (!match) return;
    const start = before.length - match[0].length;
    const newValue = `${ta.value.substring(0, start)}$${item.label}${after}`;
    if (ta === document.activeElement) {
      if (ta.id === "positive-prompt-ta") setPrompt(newValue);
      else setNegativePrompt(newValue);
      queueMicrotask(() => {
        const pos = start + item.label.length + 1;
        ta.setSelectionRange(pos, pos);
        ta.focus();
      });
    }
    setAutocompleteOpen(false);
  };
```

- [ ] **Step 3: Wire the prompt textarea**

Find the `<textarea className="prompt-bar__input" ...>` element. Add `id="positive-prompt-ta"` and hook the autocomplete:

```tsx
          <textarea
            id="positive-prompt-ta"
            className="prompt-bar__input"
            placeholder={
              variables.length > 0
                ? "Describe what you want to see... (type $ to use variables)"
                : "Describe what you want to see..."
            }
            value={prompt}
            onChange={(e) => {
              setPrompt(e.target.value);
              updateAutocomplete(e.target);
            }}
            onKeyUp={(e) => updateAutocomplete(e.currentTarget)}
            onKeyDown={handleKeyDown}
            rows={2}
            disabled={!selectedModel}
          />
```

Do the same for the negative prompt textarea (add `id="negative-prompt-ta"` and the same `onChange`/`onKeyUp` pattern, calling `updateAutocomplete`).

- [ ] **Step 4: Render the autocomplete at the end of the component return**

Before the closing `</div>` of the outermost element in `GenerateView`'s return, add:

```tsx
      <PromptAutocomplete
        textarea={autocompleteTarget}
        items={autocompleteItems}
        open={autocompleteOpen}
        query={autocompleteQuery}
        onSelect={handleAutocompleteSelect}
        onClose={() => setAutocompleteOpen(false)}
      />
```

- [ ] **Step 5: Add `$` pill button**

Inside the `prompt-bar__main` div, next to the existing `⊖` toggle button (around line 191), add:

```tsx
          {variables.length > 0 && (
            <button
              type="button"
              className="prompt-bar__var-pill"
              title="Insert variable"
              onClick={() => {
                const ta = document.getElementById("positive-prompt-ta") as HTMLTextAreaElement | null;
                if (!ta) return;
                const start = ta.selectionStart;
                const newValue = `${ta.value.substring(0, start)}$${ta.value.substring(start)}`;
                setPrompt(newValue);
                queueMicrotask(() => {
                  ta.setSelectionRange(start + 1, start + 1);
                  ta.focus();
                  updateAutocomplete(ta);
                });
              }}
            >
              $
            </button>
          )}
```

- [ ] **Step 6: Verify compile**

```bash
npm run build
```

- [ ] **Step 7: Commit**

```bash
git add src/components/GenerateView.tsx
git commit -m "feat(library): wire PromptAutocomplete and \$ pill into GenerateView"
```

### Task 19: Library styles

**Files:**
- Modify: `src/styles.css`

- [ ] **Step 1: Append styles**

Append to `src/styles.css`:

```css
/* ── Library tab ───────────────────────────────────────── */

.library {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.library__tabs {
  display: flex;
  border-bottom: 1px solid var(--border-subtle);
  padding: 0 16px;
}

.library__tab {
  padding: 12px 18px;
  background: none;
  border: none;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: var(--font-sm);
  font-weight: 600;
  border-bottom: 2px solid transparent;
}

.library__tab--active {
  color: var(--accent);
  border-bottom-color: var(--accent);
}

.library__content {
  flex: 1;
  overflow: hidden;
}

.library__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 40px;
  text-align: center;
  max-width: 480px;
  margin: 0 auto;
}

.library__empty h3 {
  font-size: 20px;
  margin-bottom: 12px;
}

.library__empty p {
  color: var(--text-secondary);
  margin-bottom: 24px;
}

.library__cta {
  background: var(--accent);
  color: black;
  border: none;
  padding: 10px 20px;
  border-radius: 6px;
  font-weight: 600;
  cursor: pointer;
}

.library__stub,
.library__loading,
.library__error {
  padding: 40px;
  text-align: center;
  color: var(--text-secondary);
}

/* Variable editor */

.variable-editor {
  display: flex;
  height: 100%;
}

.variable-editor__list {
  width: 240px;
  border-right: 1px solid var(--border-subtle);
  padding: 12px 8px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.variable-editor__search {
  width: 100%;
  background: var(--bg-input);
  border: 1px solid var(--border-subtle);
  border-radius: 4px;
  padding: 6px 10px;
  color: var(--text-primary);
  font-size: var(--font-xs);
  margin-bottom: 10px;
}

.variable-editor__list-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  background: none;
  border: none;
  padding: 8px 12px;
  border-radius: 4px;
  cursor: pointer;
  text-align: left;
}

.variable-editor__list-item--active {
  background: rgba(94, 234, 212, 0.12);
}

.variable-editor__name {
  color: var(--accent);
  font-family: monospace;
  font-size: 13px;
}

.variable-editor__count {
  color: var(--text-secondary);
  font-size: 11px;
  margin-top: 2px;
}

.variable-editor__new {
  margin-top: 8px;
  background: none;
  border: 1px dashed var(--border-subtle);
  padding: 8px;
  border-radius: 4px;
  color: var(--text-secondary);
  cursor: pointer;
}

.variable-editor__pane {
  flex: 1;
  padding: 18px 24px;
  overflow-y: auto;
}

.variable-editor__name-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.variable-editor__prefix {
  color: var(--text-secondary);
  font-family: monospace;
  font-size: 14px;
}

.variable-editor__name-input {
  background: var(--bg-input);
  border: 1px solid var(--border-subtle);
  border-radius: 4px;
  padding: 6px 10px;
  color: var(--text-primary);
  font-family: monospace;
  font-size: 14px;
  font-weight: 600;
  flex: 1;
  max-width: 240px;
}

.variable-editor__delete {
  margin-left: auto;
  background: none;
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  padding: 5px 10px;
  border-radius: 4px;
  font-size: 11px;
  cursor: pointer;
}

.variable-editor__error {
  color: #f87171;
  font-size: 12px;
  margin-bottom: 12px;
}

.variable-editor__confirm {
  background: rgba(248, 113, 113, 0.08);
  border: 1px solid rgba(248, 113, 113, 0.3);
  padding: 12px;
  border-radius: 6px;
  margin-bottom: 16px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.variable-editor__confirm p {
  flex: 1;
  margin: 0;
}

.variable-editor__confirm-cancel {
  background: none;
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  padding: 6px 12px;
  border-radius: 4px;
  cursor: pointer;
}

.variable-editor__confirm-delete {
  background: #f87171;
  color: white;
  border: none;
  padding: 6px 12px;
  border-radius: 4px;
  cursor: pointer;
}

.variable-editor__label {
  display: block;
  color: var(--text-secondary);
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 8px;
}

.variable-editor__values {
  background: var(--bg-input);
  border: 1px solid var(--border-subtle);
  border-radius: 6px;
  padding: 6px;
  list-style: none;
  margin: 0 0 16px;
}

.variable-editor__value-row {
  display: flex;
  align-items: center;
  padding: 6px 8px;
  border-bottom: 1px solid var(--border-subtle);
}

.variable-editor__value-row input {
  flex: 1;
  background: none;
  border: none;
  color: var(--text-primary);
  font-size: 13px;
  outline: none;
}

.variable-editor__value-row button {
  background: none;
  border: none;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 14px;
}

.variable-editor__preview {
  padding: 10px 14px;
  background: rgba(94, 234, 212, 0.06);
  border-left: 3px solid var(--accent);
  border-radius: 4px;
}

.variable-editor__preview-label {
  display: block;
  color: var(--text-secondary);
  font-size: 10px;
  text-transform: uppercase;
  margin-bottom: 4px;
}

.variable-editor__preview code {
  font-family: monospace;
  font-size: 12px;
  color: var(--text-primary);
}

/* Autocomplete */

.prompt-autocomplete {
  background: var(--bg-panel);
  border: 1px solid var(--accent);
  border-radius: 6px;
  min-width: 220px;
  max-width: 320px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.5);
  list-style: none;
  padding: 4px 0;
  margin: 0;
  z-index: 1000;
  max-height: 240px;
  overflow-y: auto;
}

.prompt-autocomplete__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 12px;
  cursor: pointer;
  font-family: monospace;
  font-size: 12px;
}

.prompt-autocomplete__item--active {
  background: rgba(94, 234, 212, 0.15);
  color: var(--accent);
}

.prompt-autocomplete__label::before {
  content: "$";
  color: var(--text-secondary);
}

.prompt-autocomplete__desc {
  color: var(--text-secondary);
  font-size: 11px;
}

.prompt-bar__var-pill {
  background: none;
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  width: 28px;
  height: 28px;
  border-radius: 4px;
  cursor: pointer;
  font-family: monospace;
  font-size: 14px;
  font-weight: 700;
}

.prompt-bar__var-pill:hover {
  color: var(--accent);
  border-color: var(--accent);
}
```

- [ ] **Step 2: Verify compile**

```bash
npm run build
```

- [ ] **Step 3: Commit**

```bash
git add src/styles.css
git commit -m "feat(library): styles for Library tab, VariableEditor, autocomplete"
```

### Task 20: Stage 1 end-to-end smoke test

**Files:** none

- [ ] **Step 1: Launch the full Tauri app**

```bash
cd /Users/rafael/Code/Flopsy
./build-and-run.sh
```

- [ ] **Step 2: Verify manually in the app**

1. Open the Library tab (click icon or press `Cmd+4`).
2. Confirm the empty state copy appears: "Name once, reuse everywhere."
3. Click `Create your first variable`. A variable named `my_variable` with two values is created and selected.
4. Edit the name to `subject` and rename the values to `cat`, `dog`, `bird`.
5. Switch to the Generate tab (`Cmd+1`).
6. Observe the placeholder text now says `(type $ to use variables)`.
7. Type `a $sub` in the prompt bar. Autocomplete should appear.
8. Press `Enter` to accept — the text becomes `a $subject`.
9. Click Generate.
10. After generation, check `backend/logs` or the Console tab for a log line `Expanded prompt: 'a $subject' -> 'a cat'` (or dog/bird).
11. Open the Gallery tab — the entry's prompt should show the expanded version, not `$subject`.

- [ ] **Step 3: Test keyboard accessibility**

1. Tab focus to the prompt textarea.
2. Type `$`. Dropdown opens.
3. Arrow down, Arrow up — selection moves.
4. Tab — inserts the selected variable.
5. Escape — closes the dropdown.

- [ ] **Step 4: Quit the app and commit smoke notes if any issues found**

If everything works cleanly, no commit needed — stage 1 is complete.

If bugs are found: fix them as a separate commit, then re-run the smoke test.

- [ ] **Step 5: Stage 1 final commit — tag if desired**

```bash
git log --oneline -20
# Verify the stage-1 commits are in sequence
```

Stage 1 complete. Ready for PR review before stage 2 begins.

---

## Stage 2 — Saved Prompts

Save a full prompt template (raw, with `$vars` and `{wildcards}` intact) plus settings and model. Load it back into Generate.

### Task 21: `SavedPrompt` CRUD in `LibraryManager`

**Files:**
- Modify: `backend/flopsy/library.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/test_library.py`:

```python
@pytest.mark.asyncio
async def test_create_saved_prompt(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    sp = await mgr.create_saved_prompt(
        title="Test",
        prompt="a $subject",
        negative_prompt="",
        model_id="test-model",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )
    assert sp.id.startswith("sp_")
    assert sp.prompt == "a $subject"


@pytest.mark.asyncio
async def test_list_saved_prompts(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    settings = SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5)
    await mgr.create_saved_prompt(title="A", prompt="x", negative_prompt="", model_id="m", settings=settings)
    await mgr.create_saved_prompt(title="B", prompt="y", negative_prompt="", model_id="m", settings=settings)

    prompts = await mgr.list_saved_prompts()
    assert len(prompts) == 2


@pytest.mark.asyncio
async def test_delete_saved_prompt(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    sp = await mgr.create_saved_prompt(
        title="T", prompt="x", negative_prompt="", model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )
    await mgr.delete_saved_prompt(sp.id)
    assert await mgr.list_saved_prompts() == []


@pytest.mark.asyncio
async def test_rename_variable_with_cascade(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    sp = await mgr.create_saved_prompt(
        title="T",
        prompt="a $subject wearing blue",
        negative_prompt="",
        model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )

    result = await mgr.rename_variable("subject", "character", cascade=True)
    assert sp.id in result.updated_prompt_ids

    prompts = await mgr.list_saved_prompts()
    assert prompts[0].prompt == "a $character wearing blue"


@pytest.mark.asyncio
async def test_rename_variable_no_cascade_leaves_references(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    await mgr.create_saved_prompt(
        title="T",
        prompt="a $subject wearing blue",
        negative_prompt="",
        model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )

    await mgr.rename_variable("subject", "character", cascade=False)
    prompts = await mgr.list_saved_prompts()
    assert prompts[0].prompt == "a $subject wearing blue"
```

- [ ] **Step 2: Run tests — expect failure**

```bash
pytest tests/test_library.py -v -k saved_prompt
```

Expected: FAIL — `create_saved_prompt` doesn't exist.

- [ ] **Step 3: Add methods to `LibraryManager`**

Add to `LibraryManager` in `backend/flopsy/library.py`:

```python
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

    async def update_saved_prompt(
        self, sp_id: str, **patch: Any
    ) -> SavedPrompt:
        async with self._lock:
            for i, sp in enumerate(self._data.saved_prompts):
                if sp.id == sp_id:
                    updated = sp.model_copy(update={**patch, "updated_at": int(time.time())})
                    self._data.saved_prompts[i] = updated
                    await self.save()
                    return updated
            raise NotFoundError(f"Saved prompt {sp_id} not found")

    async def delete_saved_prompt(self, sp_id: str) -> None:
        async with self._lock:
            before = len(self._data.saved_prompts)
            self._data.saved_prompts = [s for s in self._data.saved_prompts if s.id != sp_id]
            if len(self._data.saved_prompts) == before:
                raise NotFoundError(f"Saved prompt {sp_id} not found")
            await self.save()
```

Also add a `RenameResult` dataclass and `rename_variable` method:

```python
from dataclasses import dataclass


@dataclass
class RenameResult:
    variable_id: str
    old_name: str
    new_name: str
    updated_prompt_ids: list[str]


class LibraryManager:
    # ... existing methods ...

    async def rename_variable(
        self, old_name: str, new_name: str, *, cascade: bool
    ) -> RenameResult:
        async with self._lock:
            if not re.match(NAME_PATTERN, new_name):
                raise ValueError(f"Invalid variable name: {new_name}")
            if any(v.name == new_name for v in self._data.variables):
                raise NameCollisionError(f"Variable {new_name!r} already exists")

            target = next((v for v in self._data.variables if v.name == old_name), None)
            if not target:
                raise NotFoundError(f"Variable {old_name!r} not found")

            # Rename the variable in place.
            now = int(time.time())
            for i, v in enumerate(self._data.variables):
                if v.id == target.id:
                    self._data.variables[i] = v.model_copy(update={"name": new_name, "updated_at": now})
                    break

            updated_prompt_ids: list[str] = []
            if cascade:
                pattern = re.compile(rf"\${re.escape(old_name)}(?![a-z0-9_])")
                for j, sp in enumerate(self._data.saved_prompts):
                    new_prompt = pattern.sub(f"${new_name}", sp.prompt)
                    new_neg = pattern.sub(f"${new_name}", sp.negative_prompt)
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
```

Add `import re` at the top if not already present.

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/library.py backend/tests/test_library.py
git commit -m "feat(library): SavedPrompt CRUD + rename_variable cascade"
```

### Task 22: Saved prompts routes

**Files:**
- Modify: `backend/flopsy/server.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing integration tests**

Append to `backend/tests/test_library.py`:

```python
def test_post_saved_prompt_201(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "a $subject",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    r = client.post("/api/library/prompts", json=body)
    assert r.status_code == 201
    assert r.json()["title"] == "Test"


def test_get_saved_prompts(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "x",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    client.post("/api/library/prompts", json=body)
    r = client.get("/api/library/prompts")
    assert r.status_code == 200
    assert len(r.json()["prompts"]) == 1


def test_delete_saved_prompt_204(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "x",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    created = client.post("/api/library/prompts", json=body).json()
    r = client.delete(f"/api/library/prompts/{created['id']}")
    assert r.status_code == 204
```

- [ ] **Step 2: Run tests — expect failure (404 on unknown route)**

```bash
pytest tests/test_library.py -v -k saved_prompt or prompts
```

- [ ] **Step 3: Add routes to `server.py`**

After the variable routes, add:

```python
# ── Library: saved prompts ────────────────────────────────────────

class SavedPromptSettingsModel(BaseModel):
    width: int
    height: int
    steps: int
    guidance_scale: float
    seed: int | None = None


class SavedPromptResponse(BaseModel):
    id: str
    title: str
    prompt: str
    negative_prompt: str
    model_id: str
    settings: SavedPromptSettingsModel
    created_at: int
    updated_at: int


class SavedPromptListResponse(BaseModel):
    prompts: list[SavedPromptResponse]


class SavedPromptCreateRequest(BaseModel):
    title: str
    prompt: str
    negative_prompt: str = ""
    model_id: str
    settings: SavedPromptSettingsModel


class SavedPromptUpdateRequest(BaseModel):
    title: str | None = None
    prompt: str | None = None
    negative_prompt: str | None = None


def _saved_prompt_to_response(sp) -> SavedPromptResponse:
    return SavedPromptResponse(
        id=sp.id,
        title=sp.title,
        prompt=sp.prompt,
        negative_prompt=sp.negative_prompt,
        model_id=sp.model_id,
        settings=SavedPromptSettingsModel(**sp.settings.model_dump()),
        created_at=sp.created_at,
        updated_at=sp.updated_at,
    )


@app.get("/api/library/prompts", response_model=SavedPromptListResponse)
async def list_saved_prompts(library: LibraryManager = Depends(get_library)):
    from flopsy.library import SavedPromptSettings as _S  # ensure import

    prompts = await library.list_saved_prompts()
    return SavedPromptListResponse(prompts=[_saved_prompt_to_response(sp) for sp in prompts])


@app.post("/api/library/prompts", response_model=SavedPromptResponse, status_code=201)
async def create_saved_prompt(
    body: SavedPromptCreateRequest,
    library: LibraryManager = Depends(get_library),
):
    from flopsy.library import SavedPromptSettings as _S

    sp = await library.create_saved_prompt(
        title=body.title,
        prompt=body.prompt,
        negative_prompt=body.negative_prompt,
        model_id=body.model_id,
        settings=_S(**body.settings.model_dump()),
    )
    return _saved_prompt_to_response(sp)


@app.patch("/api/library/prompts/{sp_id}", response_model=SavedPromptResponse)
async def update_saved_prompt(
    sp_id: str,
    body: SavedPromptUpdateRequest,
    library: LibraryManager = Depends(get_library),
):
    patch = body.model_dump(exclude_unset=True)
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
```

- [ ] **Step 4: Run tests — expect pass**

```bash
pytest tests/test_library.py -v
```

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/server.py backend/tests/test_library.py
git commit -m "feat(library): saved prompt CRUD routes"
```

### Task 23: Frontend `SavedPrompt` interface and API

**Files:**
- Modify: `src/lib/api.ts`

- [ ] **Step 1: Add interfaces**

After the `Variable` interfaces, add:

```typescript
export interface SavedPromptSettings {
  width: number;
  height: number;
  steps: number;
  guidance_scale: number;
  seed: number | null;
}

export interface SavedPrompt {
  id: string;
  title: string;
  prompt: string;
  negative_prompt: string;
  model_id: string;
  settings: SavedPromptSettings;
  created_at: number;
  updated_at: number;
}

export interface SavedPromptListResponse {
  prompts: SavedPrompt[];
}

export interface SavedPromptCreateRequest {
  title: string;
  prompt: string;
  negative_prompt: string;
  model_id: string;
  settings: SavedPromptSettings;
}
```

- [ ] **Step 2: Add `prompts` methods to `api.library`**

In the `api.library` object, add a `prompts` sibling to `variables`:

```typescript
    prompts: {
      list: (): Promise<SavedPromptListResponse> =>
        request("/api/library/prompts"),
      create: (body: SavedPromptCreateRequest): Promise<SavedPrompt> =>
        request("/api/library/prompts", {
          method: "POST",
          body: JSON.stringify(body),
        }),
      update: (id: string, body: Partial<SavedPromptCreateRequest>): Promise<SavedPrompt> =>
        request(`/api/library/prompts/${id}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        }),
      delete: (id: string): Promise<void> =>
        fetch(`${BASE_URL}/api/library/prompts/${id}`, { method: "DELETE" })
          .then((r) => {
            if (!r.ok) throw new Error(`Delete failed: ${r.status}`);
          }),
    },
```

- [ ] **Step 3: Verify compile + commit**

```bash
npm run build
git add src/lib/api.ts
git commit -m "feat(library): frontend SavedPrompt types and api.library.prompts"
```

### Task 24: Extend `useLibrary` for saved prompts

**Files:**
- Modify: `src/hooks/useLibrary.ts`

- [ ] **Step 1: Add prompts state and actions**

Mirror the variable pattern. Add `SavedPrompt` import, `prompts` state, `createPrompt`/`updatePrompt`/`deletePrompt` methods. Use the same `useOptimistic` + `useTransition` pattern. Return `prompts` from the hook.

The implementation mirrors the variable block — create a second reducer, state, optimistic wrapper, and three callbacks. Keep it symmetric for readability.

- [ ] **Step 2: Verify compile + commit**

```bash
npm run build
git add src/hooks/useLibrary.ts
git commit -m "feat(library): extend useLibrary with saved prompt CRUD"
```

### Task 25: `SavedPromptEditor` component

**Files:**
- Create: `src/components/SavedPromptEditor.tsx`

- [ ] **Step 1: Create the component**

Two-column layout mirroring `VariableEditor`. Left: list with search. Right: editor with title input, prompt panel with copy button, negative prompt panel, settings pills row, Load/Delete actions.

Key elements:
- Copy button uses `navigator.clipboard.writeText(selected.prompt)` and shows a toast.
- "Load into Generate" button calls `onLoad(selected)`, which the parent wires to `App.tsx`'s `handleLoadPreset`.
- Delete flow reuses the focus-on-Cancel pattern from `VariableEditor`.

- [ ] **Step 2: Verify compile + commit**

```bash
npm run build
git add src/components/SavedPromptEditor.tsx
git commit -m "feat(library): SavedPromptEditor with copy + load actions"
```

### Task 26: Wire `SavedPromptEditor` into `Library.tsx`

**Files:**
- Modify: `src/components/Library.tsx`
- Modify: `src/App.tsx`

- [ ] **Step 1: Accept `onLoadPreset` prop in `Library`**

Thread a `handleLoadPreset` callback down from `App.tsx` → `Library.tsx` → `SavedPromptEditor`.

- [ ] **Step 2: Replace the stub with the editor**

Replace the `library__stub` div with a `<SavedPromptEditor ... />` that pulls `prompts` from `useLibrary()` and passes through the callbacks.

- [ ] **Step 3: Add `handleLoadPreset` in `App.tsx`**

Sibling to `handleRemix` (around line 252). It should:
1. Find the matching model in `models` by `preset.model_id`.
2. If the current prompt is non-empty and differs, show a confirmation (use `window.confirm` for v1 — can be replaced with an inline dialog later).
3. Pre-write `flopsy:settings:<model.id>` with the preset's settings.
4. Set `selectedModel` (triggers the sync effect).
5. Set `activeSection` to `"generate"`.
6. Store the preset in a state variable so `GenerateView` picks up the prompt and negative prompt.

- [ ] **Step 4: Verify compile + commit**

```bash
npm run build
git add src/components/Library.tsx src/App.tsx
git commit -m "feat(library): wire SavedPromptEditor and handleLoadPreset"
```

### Task 27: Save preset button in `GenerateView`

**Files:**
- Modify: `src/components/GenerateView.tsx`

- [ ] **Step 1: Accept `onSavePreset` prop**

Thread a callback from `App.tsx` that POSTs to `/api/library/prompts` using `useLibrary().createPrompt`.

- [ ] **Step 2: Add bookmark button and popover**

Next to the Generate button, add a `+` bookmark button. Clicking it opens a small inline popover with a title field (default `Untitled preset {N}`) and Save/Cancel. On save, call `onSavePreset({title, prompt, negative_prompt, model_id, settings})` and toast success/error.

- [ ] **Step 3: Verify compile + commit**

```bash
npm run build
git add src/components/GenerateView.tsx src/App.tsx
git commit -m "feat(library): save preset button in prompt bar"
```

### Task 28: Stage 2 smoke test

**Files:** none

- [ ] **Step 1: Launch and test the full flow**

1. `./build-and-run.sh`
2. Create a variable `subject = [cat, dog, bird]`.
3. Go to Generate, type `a $subject in a garden`, select a model, hit Save preset. Confirm it lands in the Library.
4. Switch to the Saved Prompts sub-tab. Verify the entry shows with colored `$subject` in the preview.
5. Click the copy button. Paste somewhere and verify it contains `a $subject in a garden`.
6. Clear the prompt bar. Click "Load into Generate" — verify it switches tabs and fills the prompt.
7. Rename `$subject` to `$character` with cascade checked. Verify the saved prompt's prompt is now `a $character in a garden`.
8. Delete the variable. The saved prompt still exists but `$character` is now orphaned — the delete dialog should warn about the reference.

- [ ] **Step 2: Commit any bug fixes**

Stage 2 complete. Ready for PR.

---

## Stage 3 — Pinning

Inline `$name=value` syntax to override random picks for a single generation.

### Task 29: Backend pin support

**Files:**
- Modify: `backend/flopsy/utils.py` (already supports `pins` parameter from Task 6)
- Modify: `backend/flopsy/server.py`
- Modify: `backend/flopsy/engine.py`
- Modify: `backend/tests/test_utils.py`

- [ ] **Step 1: Write failing tests for pin behavior**

Append to `backend/tests/test_utils.py`:

```python
def test_expand_prompt_variables_pin_overrides_wildcard() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject",
        variables={"subject": ["cat", "dog", "bird"]},
        pins={"subject": "dog"},
    )
    assert result == "a dog"


def test_expand_prompt_variables_pin_unknown_variable() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $unknown",
        variables={},
        pins={"unknown": "literal value"},
    )
    assert result == "a literal value"


def test_expand_prompt_variables_pin_value_not_in_list() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject",
        variables={"subject": ["cat"]},
        pins={"subject": "mouse"},
    )
    assert result == "a mouse"
```

- [ ] **Step 2: Run tests — already pass (Task 6 implemented pins)**

```bash
pytest tests/test_utils.py -v -k pin
```

Expected: pass (utils already supports it).

- [ ] **Step 3: Add `pins` field to `GenerateRequest`**

In `backend/flopsy/server.py`, find the `class GenerateRequest(BaseModel):` block and add:

```python
    pins: dict[str, str] | None = None
```

- [ ] **Step 4: Thread `pins` through engine dispatch**

In `backend/flopsy/server.py` in the `/api/generate` route handler, when submitting to the queue, pass the `pins` field along with the other fields.

In `backend/flopsy/engine.py`, modify the `generate_image` signature to accept `pins` (or add it to the request object). Update the `expand_prompt_variables` call:

```python
        request.prompt = expand_prompt_variables(request.prompt, variables, pins=request.pins)
        if request.negative_prompt:
            request.negative_prompt = expand_prompt_variables(request.negative_prompt, variables, pins=request.pins)
```

- [ ] **Step 5: Run tests + commit**

```bash
pytest tests/ -v --ignore=tests/test_backend_diffusers.py --ignore=tests/test_backend_mlx.py
git add backend/
git commit -m "feat(library): add pins field to GenerateRequest and engine pipeline"
```

### Task 30: Frontend `parsePins` helper

**Files:**
- Create: `src/lib/parsePins.ts`

- [ ] **Step 1: Create the helper with clear contract**

```typescript
/**
 * Extract inline pin syntax ($name=value) from a raw prompt template.
 *
 * Pin value termination: runs until the next unescaped $, {, or end-of-line.
 * Returns the cleaned prompt (with =value removed, $name preserved) and
 * the extracted pins map to send alongside the generation request.
 */

export interface ParsePinsResult {
  cleanPrompt: string;
  pins: Record<string, string>;
}

export function parsePins(text: string): ParsePinsResult {
  const pins: Record<string, string> = {};
  const re = /\$([a-z][a-z0-9_]*)=([^$\n{]*)/g;
  const cleanPrompt = text.replace(re, (_, name, value) => {
    pins[name] = value.trim();
    return `$${name}`;
  });
  return { cleanPrompt, pins };
}
```

- [ ] **Step 2: Wire into `GenerateView` submit**

In the submit handler, call `parsePins(prompt)` and `parsePins(negativePrompt)`, merge the maps, and pass `pins` to the generation API. The submitted raw template uses `cleanPrompt` so the stored template still contains `$subject` (not `$subject=dog`).

- [ ] **Step 3: Add `pins` field to the frontend `GenerateRequest` type**

In `src/lib/api.ts`, extend `GenerateRequest`:

```typescript
  pins?: Record<string, string>;
```

- [ ] **Step 4: Compile + commit**

```bash
npm run build
git add src/lib/parsePins.ts src/lib/api.ts src/components/GenerateView.tsx
git commit -m "feat(library): parsePins helper and GenerateRequest.pins wiring"
```

### Task 31: Second-level autocomplete for pinned values

**Files:**
- Modify: `src/components/GenerateView.tsx`

- [ ] **Step 1: Detect `$name=` trigger**

Extend the `updateAutocomplete` helper to recognize the `$name=` form. When matched, switch the `autocompleteItems` source to `variables.find(v => v.name === name).values`.

- [ ] **Step 2: Reuse `PromptAutocomplete`**

Because the component is already decoupled (takes `items` prop), no changes are needed to the component itself — just pass different items when pin mode is active.

- [ ] **Step 3: Compile + commit**

```bash
npm run build
git add src/components/GenerateView.tsx
git commit -m "feat(library): second-level autocomplete for \$name=value pinning"
```

### Task 32: Stage 3 smoke test

- [ ] **Step 1: Launch and test**

1. `./build-and-run.sh`
2. Create `$subject = [cat, dog, bird]`.
3. In the prompt bar, type `$subject=`. Dropdown should show `cat`, `dog`, `bird`.
4. Pick `dog`. The prompt now reads `$subject=dog`.
5. Generate. Verify the backend log shows `Expanded prompt: '$subject=dog' -> 'dog'` or similar and the gallery entry's prompt is `dog`, not `cat`/`bird`.
6. Clear the pin, regenerate — random pick resumes.

Stage 3 complete.

---

## Stage 4 — Import / Export

JSON-file portability via the Tauri dialog plugin.

### Task 33: Backend export route

**Files:**
- Modify: `backend/flopsy/server.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing test**

```python
def test_export_returns_library_file(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["a"]})
    r = client.get("/api/library/export")
    assert r.status_code == 200
    data = r.json()
    assert data["schema_version"] == 1
    assert len(data["variables"]) == 1
```

- [ ] **Step 2: Add route**

```python
@app.get("/api/library/export")
async def export_library(library: LibraryManager = Depends(get_library)):
    return library._data.model_dump(mode="json")
```

- [ ] **Step 3: Run tests + commit**

```bash
pytest tests/test_library.py -v -k export
git add backend/
git commit -m "feat(library): export endpoint returns library file as JSON"
```

### Task 34: Backend import route

**Files:**
- Modify: `backend/flopsy/server.py`
- Modify: `backend/flopsy/library.py`
- Modify: `backend/tests/test_library.py`

- [ ] **Step 1: Write failing tests**

```python
def test_import_replace_mode(client_with_library) -> None:
    client, _ = client_with_library
    payload = {
        "mode": "replace",
        "data": {
            "schema_version": 1,
            "variables": [
                {"id": "var_imported", "name": "imported", "values": ["x"],
                 "created_at": 100, "updated_at": 100}
            ],
            "saved_prompts": [],
        },
    }
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["imported_variables"] == 1
    assert body["imported_prompts"] == 0
    assert body["conflicts"] == []


def test_import_merge_with_collision(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["old"]})
    payload = {
        "mode": "merge",
        "data": {
            "schema_version": 1,
            "variables": [
                {"id": "var_new", "name": "subject", "values": ["new"],
                 "created_at": 100, "updated_at": 100}
            ],
            "saved_prompts": [],
        },
    }
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 200
    assert r.json()["conflicts"][0]["renamed_to"] == "subject_2"
```

- [ ] **Step 2: Add `import_library` to `LibraryManager`**

```python
    async def import_library(
        self, *, mode: str, data: LibraryFile
    ) -> tuple[int, int, list[dict]]:
        async with self._lock:
            conflicts: list[dict] = []
            if mode == "replace":
                self._data = data
                await self.save()
                return len(data.variables), len(data.saved_prompts), conflicts

            # merge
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

            for sp in data.saved_prompts:
                self._data.saved_prompts.append(sp)

            await self.save()
            return len(data.variables), len(data.saved_prompts), conflicts
```

- [ ] **Step 3: Add route to `server.py`**

```python
class ImportRequest(BaseModel):
    mode: str  # "replace" | "merge"
    data: dict  # validated inside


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
    from flopsy.library import LibraryFile

    if body.mode not in ("replace", "merge"):
        raise HTTPException(400, "mode must be 'replace' or 'merge'")
    try:
        parsed = LibraryFile.model_validate(body.data)
    except Exception as e:
        raise HTTPException(400, f"Invalid library data: {e}")

    imported_vars, imported_prompts, conflicts = await library.import_library(
        mode=body.mode, data=parsed
    )
    return ImportResultResponse(
        imported_variables=imported_vars,
        imported_prompts=imported_prompts,
        conflicts=[ImportConflict(**c) for c in conflicts],
    )
```

- [ ] **Step 4: Run tests + commit**

```bash
pytest tests/test_library.py -v -k import
git add backend/
git commit -m "feat(library): import endpoint with replace/merge modes"
```

### Task 35: Tauri dialog plugin

**Files:**
- Modify: `src-tauri/Cargo.toml`
- Modify: `src-tauri/src/lib.rs`
- Modify: `src-tauri/capabilities/default.json`
- Modify: `package.json`

- [ ] **Step 1: Add the Cargo dependency**

In `src-tauri/Cargo.toml`:

```toml
tauri-plugin-dialog = "2"
```

Run `cargo check` from `src-tauri/` to download.

- [ ] **Step 2: Register the plugin in `lib.rs`**

In `src-tauri/src/lib.rs`, add to the builder chain (where `tauri_plugin_os::init()` is):

```rust
        .plugin(tauri_plugin_dialog::init())
```

- [ ] **Step 3: Add capability**

In `src-tauri/capabilities/default.json`, add `"dialog:default"` to the permissions list.

- [ ] **Step 4: Install the JS side**

```bash
cd /Users/rafael/Code/Flopsy
npm install @tauri-apps/plugin-dialog
```

- [ ] **Step 5: Verify build**

```bash
npm run build
./build-and-run.sh
# Should launch without dialog-plugin errors
```

- [ ] **Step 6: Commit**

```bash
git add src-tauri/ package.json package-lock.json
git commit -m "feat(library): install Tauri dialog plugin for file picker"
```

### Task 36: Export/Import UI in `Library.tsx`

**Files:**
- Modify: `src/components/Library.tsx`
- Modify: `src/lib/api.ts`

- [ ] **Step 1: Add export/import API methods**

In `api.library`:

```typescript
    export: (): Promise<any> => request("/api/library/export"),
    import: (mode: "replace" | "merge", data: any): Promise<any> =>
      request("/api/library/import", {
        method: "POST",
        body: JSON.stringify({ mode, data }),
      }),
```

- [ ] **Step 2: Add buttons and file picker flow**

In `Library.tsx`, add `Export` and `Import` buttons to the top-right of the tab header. Implement:

```tsx
import { save, open } from "@tauri-apps/plugin-dialog";
import { writeTextFile, readTextFile } from "@tauri-apps/plugin-fs";

const handleExport = async () => {
  const data = await api.library.export();
  const path = await save({
    defaultPath: "flopsy-library.json",
    filters: [{ name: "JSON", extensions: ["json"] }],
  });
  if (path) {
    await writeTextFile(path, JSON.stringify(data, null, 2));
  }
};

const handleImport = async () => {
  const selected = await open({
    multiple: false,
    filters: [{ name: "JSON", extensions: ["json"] }],
  });
  if (!selected || Array.isArray(selected)) return;
  const content = await readTextFile(selected);
  const data = JSON.parse(content);
  const mode = window.confirm("Replace existing library? OK = Replace, Cancel = Merge")
    ? "replace"
    : "merge";
  const result = await api.library.import(mode, data);
  await refetch();
  alert(
    `Imported ${result.imported_variables} variables, ${result.imported_prompts} prompts. ${result.conflicts.length} conflicts.`
  );
};
```

If `@tauri-apps/plugin-fs` isn't installed, `npm install @tauri-apps/plugin-fs` and add the corresponding capability in `src-tauri/capabilities/default.json` (`fs:default`).

- [ ] **Step 3: Verify compile + commit**

```bash
npm run build
git add src/components/Library.tsx src/lib/api.ts package.json package-lock.json src-tauri/capabilities/default.json
git commit -m "feat(library): export/import UI with Tauri dialog + fs"
```

### Task 37: Stage 4 smoke test

- [ ] **Step 1: Round-trip export/import**

1. `./build-and-run.sh`
2. Create a few variables and saved prompts.
3. Click Export, save to `~/Desktop/test-library.json`. Verify the file contains the expected JSON.
4. Delete all variables and prompts via the UI.
5. Click Import, select the file, confirm "Replace". Verify all entries reappear.
6. Create one variable, import the same file in "Merge" mode — verify the conflict handling suffixes the new entries (`subject_2`).

Stage 4 complete.

---

## Self-Review

Run these checks before handing off:

**Spec coverage:** Map each spec section to tasks:
- Storage + atomic_write_json → Tasks 2, 4
- Pydantic models → Task 3
- LibraryManager CRUD → Tasks 5, 21
- expand_prompt_variables → Task 6, pin support in Task 29
- engine.py pre-pass → Task 7
- lifespan + get_library dependency → Task 8
- Variable routes → Task 9
- Frontend API client → Tasks 11, 23
- caret-position → Task 12
- useLibrary hook → Tasks 13, 24
- PromptAutocomplete → Task 14 (pin second-level in Task 31)
- VariableEditor → Task 15
- Library.tsx shell + empty states → Task 16
- IconRail + App.tsx routing → Task 17
- GenerateView wiring → Task 18 (save preset in Task 27, parsePins in Task 30)
- Styles → Task 19
- Saved prompts backend → Tasks 21, 22
- SavedPromptEditor → Tasks 25, 26
- Rename cascade → Task 21
- Pinning → Tasks 29, 30, 31
- Export/Import → Tasks 33, 34, 35, 36

**Gaps flagged:**
- Frontend unit tests are deferred (no vitest setup). Manual smoke tests (Tasks 20, 28, 32, 37) cover each stage.
- Syntax highlighting overlay (`PromptOverlay.tsx`) is listed in file structure but not in a task. Decision: defer to post-launch polish — v1 falls back to unhighlighted textareas as explicitly allowed by the spec. Adding it would be a 1-task addition before stage 1 ships.

**Post-launch polish (from Stage 3 smoke test):**
- **Pin validation hint**: Typing `$subject=pineapple` (value not in the variable's list) is silently accepted. Consider a soft visual cue — e.g., tint the `=value` portion orange when it doesn't match any known value. No blocking, just a hint. Could also add a "custom value" footer item in the autocomplete dropdown when typed text doesn't match.
- **Active pin indicator**: A pinned prompt (`$subject=dog`) and an unpinned one (`$subject`) are visually identical apart from raw text. Options: (a) inline styling — render `$name` in one color and `=value` in an accent color (requires switching from plain textarea to styled overlay or contentEditable), or (b) pin indicator pills — small badges above/below the prompt bar listing active pins (e.g., `subject → dog`) with click-to-remove. Option (b) is simpler and doesn't require changing the textarea.

**Placeholder scan:** Tasks 24, 25, 26, 27, 29 use prose rather than full code listings for brevity since they're structurally identical to earlier tasks. If the implementing engineer needs more concrete code, they should extend the pattern from the referenced earlier task (e.g., Task 24 mirrors Task 13, Task 25 mirrors Task 15).

**Type consistency:** `LibraryManager` methods use consistent kwargs across tasks. `Variable`, `SavedPrompt`, `SavedPromptSettings` field names are identical on backend and frontend. `VariableResponse` in `server.py` includes all fields from `Variable` in `library.py`.

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-04-12-prompt-library.md`. Two execution options:

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration.

**2. Inline Execution** — Execute tasks in this session using executing-plans, batch execution with checkpoints.

Which approach?

---
name: library-integration-tester
description: Use after changes to backend/flopsy/library.py, backend/flopsy/server.py library routes, or src/hooks/useLibrary.ts to run the library test suite and surface failures. Invoke proactively after library edits.
tools: Read, Grep, Bash
---

# Library Integration Tester

Run the library test suite and interpret failures.

## Scope

- `backend/tests/test_library.py` — LibraryManager lifecycle, CRUD, TestClient integration
- `backend/tests/test_utils.py` — `expand_prompt_variables` cases (happy path, unknown, pins, word boundary)

## Commands

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
pytest tests/test_library.py tests/test_utils.py -v
```

## Common Gotchas

- If a test fails with "library not initialized" or similar, the fixture isn't using `with TestClient(app) as client:` and lifespan didn't run. Fix: override `get_library` via `app.dependency_overrides[get_library] = lambda: test_manager` inside a `yield` fixture.
- If `pytest-asyncio` complains about event loop, check `asyncio_mode = "auto"` in `backend/pyproject.toml`.
- If `ImportError: ulid`, run `pip install -e .` — `python-ulid>=3.1,<4` must be installed.

## Report Format

Concise:
- All N/N passed, no action needed. Or:
- N/N failed. First 3 failures verbatim, plus the most likely cause from the codebase context.

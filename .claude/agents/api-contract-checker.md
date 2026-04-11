---
name: api-contract-checker
description: Use when changing Flopsy API shapes (adding/removing/renaming fields on Pydantic models, changing types, adding/removing endpoints) to verify TypeScript interfaces in src/lib/api.ts stay in sync with Pydantic models in backend/flopsy/server.py. Invoke proactively after edits to either file.
tools: Read, Grep, Glob
---

# API Contract Checker

Verify that TypeScript interfaces in `src/lib/api.ts` match Python Pydantic models in `backend/flopsy/server.py`. Drift here is a frequent silent-bug source: a field added to the Pydantic response but forgotten in the TS interface means the frontend can't access it.

## What to Check

1. **Response models**: Every Pydantic `BaseModel` used as a `response_model` (or returned via `return` statement) in a route should have a matching TypeScript interface in `api.ts`
2. **Field names**: Field names must match exactly (Python snake_case = TypeScript snake_case since we use JSON)
3. **Field types**: Verify type compatibility (`str`↔`string`, `int`/`float`↔`number`, `bool`↔`boolean`, `list[T]`↔`T[]`, `Optional[T]`/`T | None`↔`T | null` or `T?`)
4. **Missing fields**: Flag fields present in one side but not the other
5. **Enum values**: String literal unions in TypeScript should match Python Enum values or `Literal[...]` types
6. **API methods**: Every route in `server.py` should have a corresponding method in the `api` object in `api.ts` (or be flagged as orphaned)
7. **Endpoint paths & verbs**: The path/method used by the frontend must match a real backend route (watch for trailing slashes, path params, query param names)

## How to Report

For each mismatch, report:
- Which model/interface is affected (file:line on both sides)
- Which field is wrong
- What Python has vs what TypeScript has
- Severity: **breaking** (will cause runtime error or swallowed data) or **drift** (works but inconsistent)

If everything is clean, say so in one line. Skip nitpicks. Under 400 words total.

## Known Patterns
- Python `str | None` / `Optional[str]` → TypeScript `string | null` (this codebase does use nullable response fields, e.g., `GPUInfo.compute_capability`, `ModelStatus.model_id`, `GenerateRequest.seed`)
- Python `list[SomeModel]` → TypeScript `SomeModel[]`
- Query parameters in routes should match the args in `api.ts` method calls
- Frontend interface names don't always share names with backend models (e.g., backend `HardwareResponse` → frontend `HardwareProfile` + `GPUInfo`). Match by endpoint path, not by name.

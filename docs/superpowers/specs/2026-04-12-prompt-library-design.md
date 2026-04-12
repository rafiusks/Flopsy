# Prompt Library — Design Spec

**Date:** 2026-04-12
**Status:** Design approved, pending implementation plan
**Owner:** Rafael

## Problem

Wildcards (`{a|b|c}`) shipped last session. Predictably, prompts got longer — when you want to explore variations across subject, outfit, setting, lighting, film stock, and lens simultaneously, the prompt bar turns into a wall of braces. The same variation groups get retyped from scratch every new session, and there's no way to save a template you like for later.

Two needs, same root cause:
1. **Reusable named variables** — factor wildcard groups out of the prompt text and reference them by name.
2. **Saved prompts** — snapshot a prompt template (with variables and wildcards intact) plus its settings, recall later.

## Goals

- Name a list of values once (`$subject = [young woman, old man, small child]`), reference it in any prompt, random-picked at generation time, seed-deterministic so remixes reproduce the same pick.
- Save a full prompt template (raw, with `$vars` and `{wildcards}` intact) plus its generation settings and model, recall it later into the Generate view.
- Clean architectural separation: backend owns the data, frontend is a pure client. Frontend mustn't be the source of truth — one day Flopsy may serve a browser-based remote client.
- Ship in clearly defined stages so each is independently shippable, reviewable, and doesn't force rework of earlier stages.

## Non-Goals

- Folders, tags, categories, or other organizational structure (YAGNI — revisit if library grows).
- Thumbnails on saved prompts (text-only cards — decided deliberately, see below).
- Variable composition: nested `$refs` or wildcards *inside* variable values. Values are plain strings.
- Usage analytics, last-used timestamps, sort-by-popularity.
- Snapshot-from-gallery: the gallery stores the *expanded* prompt, not the template. Saving must happen from the prompt bar while the template is still raw.

## Architecture

Three layers, strict boundaries.

**Storage.** Single JSON file at `~/.flopsy/library.json` holds both variables and saved prompts. Loaded once at backend startup into a `LibraryManager` singleton (`backend/flopsy/library.py`). All mutations go through the manager; file writes are atomic (write temp + `os.replace`). Same persistence pattern as `job_store.py` but JSON-backed instead of SQLite — the shape is small, write frequency is low, and human-readability/shareability matters. SQLite would be overkill and a worse story for "copy this file to share your library with a friend."

**Expansion pipeline.** The existing `expand_prompt_wildcards(text, seed)` gains a sibling pre-pass: `expand_prompt_variables(text, variables, pins=None)`. Order is strict:

```
raw template  →  variable expansion (with pins)  →  wildcard expansion  →  final prompt
  $subject               {v1|v2|v3}                       v2                    v2
  {a|b}                  {a|b}                            a                     a
```

Variable expansion rewrites `$name` into `{opt1|opt2|...}` inline, then the existing wildcard pass picks one. When pins are present, `$name` resolves directly to the pinned string instead of going through wildcard expansion. Negative prompts get the same two-pass treatment with the decorrelated seed stream (`seed ^ 0x5AFE`) already in place.

**Frontend role.** `src/hooks/useLibrary.ts` is a thin client over the backend endpoints. Fetch on mount, mutate via API, optimistic updates with error rollback. No localStorage copy of the library, no sync loop. When the backend is down, the Library tab shows a "Backend disconnected" state consistent with other tabs.

## Data Model

### `library.json` shape

```json
{
  "schema_version": 1,
  "variables": [
    {
      "id": "var_01J...",
      "name": "subject",
      "values": [
        "young woman with freckles",
        "elderly man with a kind face",
        "small child holding a balloon"
      ],
      "created_at": 1775955684,
      "updated_at": 1775955684
    }
  ],
  "saved_prompts": [
    {
      "id": "sp_01J...",
      "title": "Cinematic portrait template",
      "prompt": "cinematic photograph of a $subject wearing $outfit, $lighting",
      "negative_prompt": "ugly, deformed, noisy",
      "model_id": "Lykon/dreamshaper-8",
      "settings": {
        "width": 1024,
        "height": 1024,
        "steps": 25,
        "guidance_scale": 7.5,
        "seed": null
      },
      "created_at": 1775955684,
      "updated_at": 1775955684
    }
  ]
}
```

### Variable

| Field | Type | Notes |
|---|---|---|
| `id` | string (ULID) | Server-assigned, stable across renames. |
| `name` | string | `^[a-z][a-z0-9_]*$`, max 32 chars, unique across variables. |
| `values` | `string[]` | Non-empty. Plain strings only — no nested `$refs`, no `{wildcards}` inside values. Empty list rejected. |
| `created_at` / `updated_at` | int (unix seconds) | Server-assigned. |

### SavedPrompt

| Field | Type | Notes |
|---|---|---|
| `id` | string (ULID) | Server-assigned. |
| `title` | string | User-editable. Default = first ~40 chars of `prompt` with vars/wildcards preserved. |
| `prompt` | string | **Raw template** — `$vars` and `{wildcards}` intact. |
| `negative_prompt` | string | Raw template, same treatment. |
| `model_id` | string | Model ID at save time. Restored on load if still downloaded; warning toast if missing. |
| `settings` | object | Snapshot of `GenerationSettings` minus UI-only fields (`selectedRatio`, `orientation`, `sizeMultiplier`, `iterations`). Those are recomputed from `width`/`height` on load. |
| `created_at` / `updated_at` | int | Server-assigned. |

### Deliberately not stored

- Thumbnails — text-only cards, simpler data model, no gallery coupling, no image paths to track.
- Folders / tags — can add later if the library gets unwieldy.
- Usage counts, last-used timestamps — YAGNI.

Pydantic models in `backend/flopsy/library.py` mirror the JSON exactly; TypeScript interfaces in `src/lib/api.ts` mirror the Pydantic. The `api-contract-checker` agent verifies both sides stay in sync after edits.

## Backend API

All endpoints under `/api/library/*`. JSON in, JSON out. Return 400 on validation failures, 404 on unknown id, 409 on name collision, 500 on I/O failure.

### Variables

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/library/variables` | — | `{variables: Variable[]}` |
| `POST` | `/api/library/variables` | `{name, values}` | `Variable` (201) |
| `PUT` | `/api/library/variables/{id}` | `{name?, values?}` | `Variable` |
| `DELETE` | `/api/library/variables/{id}` | — | `{deleted: true}` (204) |

### Saved prompts

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/library/prompts` | — | `{prompts: SavedPrompt[]}` |
| `POST` | `/api/library/prompts` | `{title, prompt, negative_prompt, model_id, settings}` | `SavedPrompt` (201) |
| `PUT` | `/api/library/prompts/{id}` | partial `SavedPrompt` | `SavedPrompt` |
| `DELETE` | `/api/library/prompts/{id}` | — | `{deleted: true}` (204) |

### Export / Import (stage 4)

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/library/export` | — | Full `library.json` (attachment header) |
| `POST` | `/api/library/import` | `{mode: "replace" \| "merge", data: LibraryFile}` | `{imported_variables, imported_prompts, conflicts}` |

`mode: "replace"` wipes and writes. `mode: "merge"` keeps existing entries; name conflicts get suffixed (`subject`, `subject_2`, `subject_3`). Import validates the entire payload before touching the file — all-or-nothing, no partial state.

### Generation contract

Stage 1: no new fields on `GenerateRequest`. Backend reads `LibraryManager` on every generation and resolves `$vars` against current state. Shape-compatible with the existing client.

Stage 3: one additive optional field on `GenerateRequest`:

```python
pins: dict[str, str] | None = None  # {"subject": "young woman with freckles"}
```

The frontend parses `$name=<value>` syntax out of the prompt bar at submit time, strips it back to `$name`, and sends the pin map separately. Keeps the raw template clean and makes pin intent explicit in the API.

### Concurrency

`LibraryManager` guards the in-memory dict with an `asyncio.Lock`. Mutations serialize. Reads are lock-free (copy-on-read). File writes are atomic. Low-traffic, single-user — no need for anything fancier.

## Frontend UX

### New Library tab

Fifth entry in `IconRail.tsx`, below Console. Keyboard shortcut: `Cmd/Ctrl+4`. Reuses the existing `IconRail` expansion mechanism.

The tab contains a sub-tab bar (Variables / Saved Prompts), with a two-column layout underneath: list on the left, editor on the right. Mockups live at `.superpowers/brainstorm/84862-1775955684/content/` (tab-layout.html, saved-prompts.html).

### Variables sub-tab

Left column: searchable list of variables, each showing `$name` and value count. Right column: editor with:
- Editable name field (validated as the user types — monospace, `$` prefix, red border on invalid/collision)
- "Used in N saved prompts" badge (computed client-side from the loaded prompts list)
- Values list: each row is an editable text field with a delete button, plus an "Add value" row at the bottom
- Live preview: `$subject → {v1 | v2 | v3 | ...}`
- Delete variable button (top-right of editor pane)

### Saved Prompts sub-tab

Left column: searchable list of saved prompts, each showing title, prompt preview (first ~40 chars, with colored `$vars`), and a `model · WxH` footer. Right column:
- Editable title field
- Prompt panel: monospace, `$vars` highlighted teal, `{wildcards}` styled distinctly, **copy-to-clipboard icon button** in the top-right of the prompt panel (writes raw template via `navigator.clipboard.writeText`, toast on success)
- Negative prompt panel: same treatment
- Settings pills row: model, size, steps, CFG
- Primary action: "Load into Generate" (teal button)
- Delete action

### Prompt-bar autocomplete (on `$`)

Typing `$` in either the positive or negative textarea opens a floating dropdown anchored to the caret. Matches variables by prefix first, then substring. Keyboard: `↑/↓` select, `Tab`/`Enter` insert, `Esc` close, `Space` or any non-identifier character closes and inserts literal `$name` so far. Click-outside closes. No network calls during typing — the `useLibrary` hook holds the variable list in memory after initial fetch.

Syntax highlighting of `$name` and `{wildcards}` inside the textarea uses a lightweight overlay (mirrored `<div>` with matching font metrics and scroll position behind the textarea). If this turns out to be fiddly in practice, v1 falls back to unhighlighted textareas — the feature works fine without it.

### Save preset flow

A bookmark `+` button sits next to the Generate button in the prompt bar. Clicking it opens a small inline popover with a title field (prefilled) and Save/Cancel. On save, `POST /api/library/prompts` with the current raw prompt, negative prompt, `selectedModel.id`, and current settings. Success/error toast.

### Load preset flow

Clicking "Load into Generate" on a saved prompt:
1. Switch `activeSection` to `"generate"`
2. If preset's `model_id` matches a downloaded model, set `selectedModel` to it
3. Write the preset's settings to `flopsy:settings:<model.id>` localStorage (the existing model-change sync effect picks them up — same trick as `handleRemix`)
4. Fill `prompt` and `negative_prompt` in `GenerateView`
5. If the model is missing, toast a warning and keep the currently-selected model

### Pinning UX (stage 3)

Typing `$subject=` after the variable name triggers a second-level autocomplete showing that variable's values. Picking one fills in `$subject=young woman with freckles` (truncated with hover tooltip if long). At submit time, `parsePins(rawPrompt)` extracts `$name=<value>` pairs, returns `{cleanPrompt, pins}`, sends both to the backend. Pin value termination rule: runs until the next unescaped `$`, `{`, or end-of-line.

### Import / Export UI (stage 4)

Two buttons at the top-right of the Library tab. Export calls `GET /api/library/export`, frontend saves via Tauri's dialog plugin. Import opens a file picker, reads the JSON, shows a merge-or-replace confirmation, POSTs to `/api/library/import`, then re-fetches both lists.

## Staging Plan

Four stages, each independently shippable. Later stages build on earlier ones without rework.

### Stage 1 — Variable foundation

**Backend**
- `backend/flopsy/library.py` — new. `LibraryManager` singleton, `Variable` Pydantic model, atomic JSON I/O, `asyncio.Lock`.
- `backend/flopsy/utils.py` — add `expand_prompt_variables(text, variables, pins=None)` (sibling of existing wildcard helper).
- `backend/flopsy/engine.py` — call `expand_prompt_variables` before `expand_prompt_wildcards` in `generate_image`. Order is strict.
- `backend/flopsy/server.py` — `/api/library/variables` CRUD endpoints, `LibraryManager` init in the FastAPI `lifespan`.
- `backend/tests/test_library.py` — new. Manager lifecycle, CRUD, concurrency, atomic write.
- `backend/tests/test_utils.py` — extend with variable-expansion cases.

**Frontend**
- `src/lib/api.ts` — `Variable` interface, `api.library.variables.*` methods.
- `src/hooks/useLibrary.ts` — new. Fetch on mount, mutate helpers, optimistic updates.
- `src/components/Library.tsx` — new. Tab shell with sub-tab bar (Variables populated, Saved Prompts stubbed as "Coming soon").
- `src/components/VariableEditor.tsx` — new. Two-column list + editor.
- `src/components/PromptAutocomplete.tsx` — new. Dropdown, keyboard nav, filter logic.
- `src/components/GenerateView.tsx` — wire autocomplete into positive and negative textareas.
- `src/components/IconRail.tsx` — 5th entry, `Cmd+4`.
- `src/App.tsx` — route the new section, add `library` to `AppSection`.
- `src/styles.css` — Library + autocomplete styling.

**Ships:** Fully working variable system end-to-end. Create a variable, reference it in the prompt bar with autocomplete, generate, expansion visible in backend logs, resulting gallery entry shows the expanded prompt.

**Boundary check:** No saved prompt code. No pinning. No import/export. `Library.tsx` has a stubbed second sub-tab slot ready for stage 2.

### Stage 2 — Saved Prompts

**Backend**
- `backend/flopsy/library.py` — extend `LibraryManager` with `SavedPrompt` CRUD, add Pydantic model.
- `backend/flopsy/server.py` — `/api/library/prompts` endpoints.
- `backend/tests/test_library.py` — extend.

**Frontend**
- `src/lib/api.ts` — `SavedPrompt` interface, `api.library.prompts.*`.
- `src/hooks/useLibrary.ts` — extend for prompts.
- `src/components/SavedPromptEditor.tsx` — new. Two-column layout, copy-to-clipboard icon, Load/Delete actions.
- `src/components/Library.tsx` — wire Saved Prompts sub-tab.
- `src/components/GenerateView.tsx` — "Save preset" bookmark button + inline popover in the prompt bar.
- `src/App.tsx` — `handleLoadPreset` sibling to `handleRemix` (reuses localStorage pre-write trick).

**Ships:** Both halves of the Library feature complete. Save a preset from the prompt bar, load it back from the Library, full round trip.

**Boundary check:** No pinning, no import/export. Uses the `Library.tsx` shell from stage 1 — no layout refactor.

### Stage 3 — Pinning

**Backend**
- `backend/flopsy/utils.py` — `expand_prompt_variables` accepts `pins: dict[str, str]`. Pinned names resolve directly instead of rewriting to wildcard groups.
- `backend/flopsy/server.py` — `GenerateRequest` gains optional `pins` field (additive).
- `backend/flopsy/engine.py` — pass `pins` through to the pre-pass.
- `backend/tests/test_utils.py` — pin precedence, pin-unknown-name behavior, pin-not-in-values tolerated.

**Frontend**
- `src/components/PromptAutocomplete.tsx` — second-level autocomplete: caret right after `$name=` offers that variable's values.
- `src/components/GenerateView.tsx` — `parsePins(rawPrompt)` at submit time returns `{cleanPrompt, pins}`. Tests cover escaping, termination rules, multi-pin.

**Ships:** Random-by-default with explicit escape hatch. Lives in the prompt bar, no new UI chrome.

**Boundary check:** No touches to the Library tab. No touches to storage. Pure expansion-pipeline + prompt-bar parsing.

### Stage 4 — Import / Export

**Backend**
- `backend/flopsy/server.py` — `/api/library/export`, `/api/library/import` (validate-then-commit, atomic).
- `backend/tests/test_library.py` — replace vs merge, name collision suffixing, malformed payload rejection, transaction semantics.

**Frontend**
- `src-tauri/capabilities/default.json` — add `dialog:default` permission for native file picker.
- `src/components/Library.tsx` — Export/Import buttons top-right, file-picker flow via `@tauri-apps/plugin-dialog`, merge-or-replace confirmation dialog.

**Ships:** Portability. Back up, share a prompt pack, seed a fresh install.

**Boundary check:** Pure additive. No changes to variables, prompts, expansion, or the generate flow.

### Staging rationale

- **Stage 1** is the heaviest — lays the foundation (storage, manager, pre-pass, autocomplete, new tab) and proves the architecture end-to-end with one noun. Everything after is incremental.
- **Stage 2** reuses the foundation. New Pydantic model, new endpoints, new sub-tab component. Zero refactors in stage 1 code.
- **Stage 3** is small and contained — expansion pipeline + prompt-bar parsing. Can slip without blocking anything.
- **Stage 4** is the smallest and purely additive.

Each stage is its own PR and its own commit series. Implementation plans can be per-stage or one document with stages as sections — planner's call.

## Testing Strategy

### Stage 1

Backend unit tests in `test_library.py`:
- `LibraryManager` lifecycle: empty-file init, existing-file load, crash-mid-write survives via atomic rename, concurrent mutations serialize under `asyncio.Lock`.
- Variable CRUD: happy paths, name validation (regex, length), duplicate name → 409, empty values → 400, unknown id on update/delete → 404.
- Round-trip: write → read from disk → parse → assert equality.

Extend `test_utils.py`:
- `expand_prompt_variables` happy path: `$subject` resolves to one of its values, deterministic under same seed.
- Multi-ref: `$subject wearing $outfit` — each pinned to the seed independently.
- Unknown variable passes through literally (do NOT raise — typos mustn't break generation). Logged as warning.
- Word-boundary: `$subject,` matches `subject`, not `subject,`. Regex uses identifier word boundaries.
- Interaction with existing wildcard pass: `$subject` → `{a|b}` → wildcard picks deterministically, order matters.

API integration via `TestClient`:
- `POST /api/library/variables` returns 201 + full object.
- `GET` after `POST` reflects the new entry.
- `DELETE` removes it.

Frontend component tests (vitest + React Testing Library):
- `PromptAutocomplete`: `$` opens dropdown, typing filters, keyboard nav works, `Esc` and click-outside close, `Tab`/`Enter` insert.
- `VariableEditor`: name validation feedback, add/remove rows, live preview updates.
- `useLibrary`: fetches on mount, optimistic create, error rollback.

Manual smoke: create variable, switch to Generate, autocomplete, insert, generate, verify backend log shows expansion, verify gallery entry has the expanded prompt.

### Stage 2

Extend `test_library.py` with saved-prompt CRUD mirroring variable tests. Integration: POST a preset, GET it, all fields survive including nested `settings`.

Frontend:
- `SavedPromptEditor`: copy button writes to clipboard (mock `navigator.clipboard`), delete confirms, title edit persists.
- `handleLoadPreset`: writes localStorage, switches section, sets model, assert via `localStorage.getItem`.

Manual smoke: save a prompt, navigate away, come back, load it, verify prompt + settings + model restored.

### Stage 3

`parsePins` unit tests:
- `$subject=young woman` → `{cleanPrompt: "$subject", pins: {subject: "young woman"}}`.
- Multiple pins.
- Pin value with spaces — runs until next unescaped `$`, `{`, or EOL.
- Pinned variable not in library — sent anyway, backend tolerates.

Backend: pin overrides wildcard expansion; pin to value outside the variable's list still works (we don't constrain).

Second-level autocomplete: `$subject=` opens values dropdown, select fills, keyboard dismisses.

Manual smoke: type `$subject=`, pick value, generate, verify pinned value lands in expanded prompt.

### Stage 4

Backend: round-trip export → import with `replace` produces identical file. Merge mode collisions get suffixed. Malformed JSON rejected pre-disk. Bad entry mid-payload = zero writes.

Frontend: file-picker mocked, confirmation dialog renders, post-import refetch populates new entries.

Manual smoke: export on machine A, import on B, verify all entries.

### CI gates (all stages)

- `ruff check` — backend lint
- `pytest` — backend tests
- `npm run build` — tsc + vite (frontend compile)
- `npm run test` — frontend vitest

No new tools or frameworks.

### Out of scope

- Visual regression / snapshot tests
- E2E browser automation
- Scale testing (library is bounded by human attention span)

## Open Questions

None at this time. Pin value termination rule and pin-unknown-name behavior are decided in the spec but worth revisiting during stage 3 implementation if real-world use surfaces edge cases.

## References

- Mockups (persisted): `.superpowers/brainstorm/84862-1775955684/content/`
  - `tab-layout.html` — Variables sub-tab two-column layout
  - `saved-prompts.html` — Saved Prompts sub-tab
  - `insertion-ux.html` — autocomplete vs chip-panel decision
- Related code:
  - `backend/flopsy/utils.py` — existing `expand_prompt_wildcards`, sibling target for `expand_prompt_variables`
  - `backend/flopsy/engine.py` — generation pipeline, pre-pass insertion point
  - `backend/flopsy/job_store.py` — reference for persistence pattern (SQLite, but same lifecycle)
  - `src/App.tsx` — `handleRemix` is the reference for `handleLoadPreset`
  - `src/components/GenerateView.tsx` — prompt bar, textarea, where autocomplete lives
  - `src/components/IconRail.tsx` — new tab entry

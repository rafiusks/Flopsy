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

**Storage.** Single JSON file at `~/.flopsy/library.json` holds both variables and saved prompts. Loaded once at backend startup into a `LibraryManager` instance stored on `app.state.library`, initialized in the FastAPI `lifespan` context manager and injected into routes via a `get_library` dependency (FastAPI's recommended pattern for app-scoped singletons — avoids module-global state that's hard to test and can leak between requests). All mutations go through the manager. Same persistence pattern as `job_store.py` but JSON-backed instead of SQLite — the shape is small, write frequency is low, and human-readability/shareability matters. SQLite would be overkill and a worse story for "copy this file to share your library with a friend."

**Write durability.** File writes follow the write-temp-then-replace pattern: serialize to `library.json.tmp` in the same directory as the target, `fsync` the temp file descriptor, `os.replace(tmp, final_path)`, then `fsync` the parent directory descriptor. The directory fsync is the piece most naive implementations skip — without it, macOS (and several Linux filesystems) can lose the rename across a power cut even though `os.replace` has already returned (per Dan Luu's "Files are hard" write-up). For the library workload, worst-case durability failure just means the user re-saves a variable they just edited — low stakes — but the spec commits to doing it right rather than pretending `os.replace` alone is crash-atomic.

A helper at `backend/flopsy/library.py::atomic_write_json` encapsulates the dance so every writer in the codebase gets it correctly. The `python-atomicwrites` library was considered — it's well-tested and handles edge cases like Windows (where renaming onto an existing path fails without a flag) — but since Flopsy targets Unix-family platforms (macOS primarily) and the helper is ~20 lines, we hand-roll to avoid another dependency. On macOS, `fcntl(fd, F_FULLFSYNC)` gives stronger durability than plain `fsync` (flush to stable media, not just the drive cache). For library-level data this is overkill — we use `fsync` — but the helper is structured so the fsync call can swap to `F_FULLFSYNC` under a feature flag if someone's library gets corrupted in practice.

On load, any of (a) unknown `schema_version`, (b) malformed JSON, (c) Pydantic validation failure against the `LibraryFile` model, (d) file size exceeding 10 MB, or (e) entry count exceeding 10,000 per list causes the backend to rename the broken file to `library.json.broken-{YYYYMMDD-HHMMSS}` and start with an empty in-memory library. A loud `WARNING` log line names the broken file's path so the user can inspect or manually recover their data. We never overwrite a broken file without preserving the original — a user who hand-edits the file and makes a typo shouldn't lose their library. The size and count caps are defense-in-depth against an accidentally-huge import file locking up startup; a realistic library is kilobytes, not megabytes, and dozens of entries, not thousands. Migrations for known-future schema versions get added when we hit version 2 — not before.

**Regex safety.** The variable expansion regex `\$([a-z][a-z0-9_]*)` is deliberately linear: a single capture group, no alternation, no nested quantifiers. This avoids any possibility of ReDoS-style catastrophic backtracking. Flopsy is a local single-user app so the threat is minimal, but it's good hygiene and the simpler regex is also easier to read.

**Expansion pipeline.** The existing `expand_prompt_wildcards(text, seed)` gains a sibling pre-pass: `expand_prompt_variables(text, variables, pins=None) -> str`, where `variables` is a plain `dict[str, list[str]]` — not the `LibraryManager` itself. Keeping the function pure makes it trivial to unit test without a manager fixture, and mirrors the shape of `expand_prompt_wildcards`. The engine calls `manager.snapshot()` to get the dict, then passes it in. Order is strict:

```
raw template  →  variable expansion (with pins)  →  wildcard expansion  →  final prompt
  $subject               {v1|v2|v3}                       v2                    v2
  {a|b}                  {a|b}                            a                     a
```

Variable expansion rewrites `$name` into `{opt1|opt2|...}` inline using the regex `r"\$([a-z][a-z0-9_]*)"` (explicit capture group, no reliance on `\b` — `$` is already a non-word character so `\b` is misleading here), then the existing wildcard pass picks one. Unknown variable names pass through literally and are logged as warnings — a typo must not break generation. When pins are present, `$name` resolves directly to the pinned string instead of going through wildcard expansion. Negative prompts get the same two-pass treatment with the decorrelated seed stream (`seed ^ 0x5AFE`) already in place.

**Frontend role.** `src/hooks/useLibrary.ts` is a thin client over the backend endpoints. Fetch on mount, mutate via API, optimistic updates via React 19's built-in `useOptimistic` hook (Flopsy already uses React 19 per `CLAUDE.md`). Two important implementation notes:

1. **`useOptimistic` must be called from a Transition.** The hook only applies optimistic state when the setter runs inside a Transition — either a React 19 Action (`<form action={...}>`) or a manual `startTransition(() => { ... })` wrapper from `useTransition`. Plain event handlers that call the setter directly won't see the optimistic state update. The `useLibrary` hook wraps every mutation: `startTransition(async () => { setOptimistic(next); try { await api.call(); } catch (e) { toast.error(e); refetch(); } })`.

2. **No automatic rollback.** `useOptimistic` makes the *apply* side easy but does **not** auto-roll-back or surface errors on failure. When the mutation rejects, the hook discards the optimistic state — the developer still has to toast the error and re-fetch the real state. That's why the catch block above calls `refetch()`.

No localStorage copy of the library, no sync loop. When the backend is down, the Library tab shows a "Backend disconnected" state consistent with other tabs.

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
| `id` | string (ULID, 26 chars, Crockford base32) | Server-assigned, stable across renames. Library: `python-ulid` (most maintained Python ULID implementation). UUID v7 would also work and avoids the third-party dep, but ULID's shorter representation is friendlier in JSON payloads and log lines. |
| `name` | string | `^[a-z][a-z0-9_]*$`, max 32 chars, unique across variables. |
| `values` | `string[]` | Non-empty. Plain strings only — no nested `$refs`, no `{wildcards}` inside values. Empty list rejected. |
| `created_at` / `updated_at` | int (unix seconds) | Server-assigned. |

**ASCII-only identifiers, intentional.** The name regex restricts variables to lowercase ASCII. This matches programming-identifier conventions, keeps the autocomplete regex simple, and avoids Unicode case-folding edge cases. The tradeoff: non-English users can't name variables in their native script or use accented characters (`$sujet` is fine since it's ASCII, but `$sujét` is not). For v1 this is acceptable — the variable *values* are unconstrained Unicode, so users can still work in any language. If post-launch feedback shows the constraint hurts, we widen to Unicode identifiers per UAX #31 in a follow-up.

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

All endpoints under `/api/library/*`. JSON in, JSON out. No version segment in the path — the Flopsy backend is unversioned by convention (single-user local app, frontend and backend ship together). Schema evolution is handled by the `schema_version` field inside `library.json`, not by URL versioning.

### Status codes

| Code | When |
|---|---|
| `200` | Read or update success with response body |
| `201` | Create success |
| `204` | Delete success — **empty body**, per RFC 9110 |
| `400` | Business validation failure raised explicitly (e.g., empty values list, "values cannot be empty") |
| `404` | Unknown id on update / delete |
| `409` | Name collision (variable name already exists) |
| `422` | Pydantic schema validation failure (FastAPI default — unrecognized field, wrong type, missing required field) |
| `500` | File I/O failure |

FastAPI returns `422` automatically for schema-level validation; we accept that as the framework default rather than installing a custom `RequestValidationError` handler to remap to `400`. `400` is reserved for explicit business-rule violations raised by route handlers.

### Variables

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/library/variables` | — | `{variables: Variable[]}` |
| `POST` | `/api/library/variables` | `{name, values}` | `Variable` (201) |
| `PATCH` | `/api/library/variables/{id}` | `{name?, values?}` | `Variable` (200) |
| `DELETE` | `/api/library/variables/{id}` | — | empty body (204) |

`PATCH` is used for partial updates instead of `PUT` because the semantics are partial-merge, not full-replace. Using `PUT` for partial would be misleading.

PATCH semantics are **simple partial-merge, not RFC 7396 JSON Merge Patch** — specifically, we do *not* interpret a `null` value as a delete instruction. A `null` in a PATCH body is treated as a valid field value (or rejected by Pydantic if the field isn't nullable). Fields the client wants to leave alone are simply omitted from the body. Implementation-side, the backend uses Pydantic v2's `model_dump(exclude_unset=True)` on the request model to distinguish "field omitted" from "field explicitly set to default" — this is the idiomatic FastAPI pattern for PATCH handlers.

### Saved prompts

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/library/prompts` | — | `{prompts: SavedPrompt[]}` |
| `POST` | `/api/library/prompts` | `{title, prompt, negative_prompt, model_id, settings}` | `SavedPrompt` (201) |
| `PATCH` | `/api/library/prompts/{id}` | partial `SavedPrompt` | `SavedPrompt` (200) |
| `DELETE` | `/api/library/prompts/{id}` | — | empty body (204) |

### Size expectations

No pagination in v1. Expected library size is dozens of variables and low hundreds of saved prompts — well within a single-response payload on a local loopback connection. If someone outgrows this (10k+ entries), we revisit with pagination or a lazy-loaded list; until then, the simplicity is worth more than the flexibility.

POST bodies (single-entry create and import) are subject to Starlette's default request-size limit. Realistic library imports are in the low-MB range — well below any reasonable cap. If a user ever hits the ceiling with a pathologically large library, we raise the limit explicitly in `server.py`; until then, defaults are fine.

### Export / Import (stage 4)

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/library/export` | — | Full `library.json` (attachment header) |
| `POST` | `/api/library/import` | `{mode: "replace" \| "merge", data: LibraryFile}` | `ImportResult` |

`ImportResult` shape:

```typescript
{
  imported_variables: number;  // count of new or replacing variables committed
  imported_prompts: number;    // count of new or replacing prompts committed
  conflicts: Array<{
    kind: "variable" | "prompt";
    original_name: string;      // name the client sent
    renamed_to: string;         // name actually committed (e.g., "subject_2")
    reason: "name_collision";   // forward-compat — future reasons may appear
  }>;
}
```

The frontend uses `conflicts` to render a post-import summary ("2 variables were renamed to avoid collision"). Empty array means clean import.

Error responses use FastAPI's default `{detail: string}` shape — no RFC 7807 Problem Details adoption. For a local single-user API, the extra ceremony isn't worth it; the `detail` string is enough for the frontend to toast.

**Import transaction semantics** (batch, not bulk — all-or-nothing, no partial success):

1. Pydantic validation of the entire incoming `data` payload. Any schema error → 422, nothing touched.
2. Business validation of every entry (name regex, values non-empty, schema_version supported). Any failure → 400 with a list of per-entry errors, nothing touched.
3. Mutations applied to a staging in-memory copy of the current library (replace wipes to empty, merge starts from the current state). Name collisions in merge mode get suffixed — suffix counter runs up to `_999`; beyond that the import fails with 400 (practically unreachable).
4. Staging copy serialized and written to a temp file.
5. Single `os.replace(temp, library_path)` commits atomically. Any failure at this step → 500, on-disk state is unchanged (temp file gets cleaned up in a `finally` block).
6. On success, the in-memory state swaps to the staging copy.

Any failure in steps 1–5 leaves both memory and disk unchanged — callers can safely retry. `conflicts` in the response lists merge-mode rename events so the client can show "2 variables were renamed to avoid collision."

### Generation contract

Stage 1: no new fields on `GenerateRequest`. Backend reads `LibraryManager` on every generation and resolves `$vars` against current state. Shape-compatible with the existing client.

Stage 3: one additive optional field on `GenerateRequest`:

```python
pins: dict[str, str] | None = None  # {"subject": "young woman with freckles"}
```

The frontend parses `$name=<value>` syntax out of the prompt bar at submit time, strips it back to `$name`, and sends the pin map separately. Keeps the raw template clean and makes pin intent explicit in the API.

### Concurrency

A single `asyncio.Lock` on `LibraryManager` covers both reads and writes. The critical section is trivial (dict lookup or dict mutation + file write), and the workload is bounded by human interaction — a user can't mutate the library and generate fast enough for lock contention to matter. Explicit simplicity over premature optimization: no read-write split, no copy-on-read, no `aiorwlock`. If benchmarks ever show contention (extremely unlikely), we reconsider. All mutation points use `async with self._lock:` and mutations are followed by an atomic file write before the lock releases, so on-disk state never lags memory.

## Frontend UX

### New Library tab

Fifth entry in `IconRail.tsx`, below Console. Keyboard shortcut: `Cmd/Ctrl+4`, consistent with existing `Cmd+1/2/3` for generate/gallery/console. The shortcut is global — even with the autocomplete dropdown open, `Cmd+4` switches to the Library tab (the dropdown only intercepts unmodified keys: arrow keys, Enter, Tab, Esc, and letters that extend the filter). A test in stage 1 asserts this. Reuses the existing `IconRail` expansion mechanism.

The tab contains a sub-tab bar (Variables / Saved Prompts), with a two-column layout underneath: list on the left, editor on the right. Mockups live at `.superpowers/brainstorm/84862-1775955684/content/` (tab-layout.html, saved-prompts.html).

### Empty states

NN/g calls empty states "teachable moments" — first-run users will leave if they see silence, but they'll stay if the screen explains, suggests, and guides. Keep copy conversational and action-oriented; lead with the payoff, not the mechanics.

- **Variables sub-tab, empty.**
  - Headline: `Name once, reuse everywhere.`
  - Body: `Variables are named lists you can drop into any prompt with $name. Then type $ in the prompt bar to pick one.`
  - CTA: `Create your first variable` — clicking this opens the editor pane with the name field pre-focused and pre-filled with `my_variable`, and two empty value rows ready to type into. Users should reach their first working variable inside 30 seconds without fighting the UI.
- **Saved Prompts sub-tab, empty.**
  - Headline: `Save the prompts you love.`
  - Body: `Iterate in Generate, then hit the bookmark in the prompt bar to keep the template — variables, wildcards, and settings intact.`
  - CTA: `Go to Generate`

**Seed sample considered, not shipped.** We considered seeding a sample variable (`$example = [cat, dog, bird]`) on first library load so the feature self-demonstrates — Grammarly's demo-doc / Dropbox's sample-file pattern. Decided against: it's a side-effecting first-run behavior, and the empty-state copy + pre-filled editor already gets the user to "first value" in under a minute. If post-launch feedback shows people bouncing off the empty state, revisit.

### Variables sub-tab

Left column: searchable list of variables, each showing `$name` and value count. Right column: editor with:
- Editable name field (validated as the user types — monospace, `$` prefix, red border on invalid/collision)
- "Used in N saved prompts" badge (computed client-side from the loaded prompts list). Clicking it expands a list of those prompts so the user can see the impact before deleting.
- Values list: each row is an editable text field with a delete button, plus an "Add value" row at the bottom
- Live preview: `$subject → {v1 | v2 | v3 | ...}`
- Delete variable button (top-right of editor pane)

**Delete confirmation with cascade awareness.** Clicking Delete opens an inline confirmation pill with `Delete` (destructive style) and `Cancel`. `Esc` dismisses. **Initial keyboard focus is on `Cancel`, not `Delete`** — per NN/g's "consequential options close to benign options" guidance, accidental Enter should be a safe no-op. If the variable is referenced by at least one saved prompt, the confirmation includes a warning listing the affected prompts: "`$subject` is used in 3 saved prompts. Deleting it will leave those prompts with broken `$subject` references. [ view prompts ]". No cascade delete — saved prompts are not modified, and the broken reference passes through the expansion pre-pass literally (existing unknown-variable behavior). The user can choose to edit or delete the affected prompts manually. Same pattern applies to saved-prompt deletes (no cascade to worry about there, but the focus-on-Cancel rule still holds).

**Rename with cascade option (stage 2).** Renaming a variable via the name field is trickier than delete — the user almost always *wants* the references in saved prompts to follow. Once Saved Prompts exist (stage 2), the name-field edit flow gains an inline confirmation pill on blur: "Rename `$subject` to `$character`?" with an optional checkbox (**checked by default**) labeled "Also update 3 saved prompts that reference `$subject`." If checked, the backend rewrites the matching references in the same atomic write (no partial state). This mirrors IDE "rename refactor" behavior and prevents the silent-break footgun where a rename invisibly orphans a bunch of presets. The cascade is scoped to exact `$subject` token matches in `prompt` and `negative_prompt` strings — we don't touch the titles or any free-text fields. Implementation lives in `LibraryManager.rename_variable(old_name, new_name, cascade: bool) -> RenameResult` with `RenameResult.updated_prompt_ids: list[str]` returned so the frontend can toast "Renamed and updated 3 saved prompts."

**Bulk actions deferred.** Multi-select and bulk delete are explicitly not in v1. If the library grows to hundreds of entries and users need to clean house, we add a select-mode toggle in a follow-up. Until then, one-at-a-time delete is fine.

### Saved Prompts sub-tab

Left column: searchable list of saved prompts, each showing title, prompt preview (first ~40 chars, with colored `$vars`), and a `model · WxH` footer. Right column:
- Editable title field. Default on save is `Untitled preset {N}` where `N` is the next available counter — not the first 40 chars of the prompt (which produces broken half-sentences and leaks `$` refs into titles). User can edit inline immediately after save.
- Prompt panel: monospace, `$vars` highlighted teal, `{wildcards}` styled distinctly, **copy-to-clipboard icon button** in the top-right of the prompt panel (writes raw template via `navigator.clipboard.writeText`, toast on success)
- Negative prompt panel: same treatment
- Settings pills row: model, size, steps, CFG
- Primary action: "Load into Generate" (teal button)
- Delete action

### Prompt-bar autocomplete (on `$`)

Typing `$` in either the positive or negative textarea opens a floating dropdown anchored to the caret. When the query after `$` is empty (you just typed `$`), the dropdown shows **all** variables — that's the moment a new user discovers what's available. Matches then narrow by prefix first, then substring. Keyboard: `↑/↓` select, `Tab`/`Enter` insert, `Esc` close, `Space` or any non-identifier character closes and inserts the literal `$name` so far. Click-outside closes. No network calls during typing — the `useLibrary` hook holds the variable list in memory after initial fetch.

**Caret position anchoring.** Mapping the textarea's (row, col) caret to (x, y) pixel coordinates for dropdown placement is the 80% of this component's complexity. The historical `textarea-caret-position` package is unmaintained (unpublished 11+ years), and its forks (`textarea-caret`, `textarea-caret-ts`) are similarly stale. Rather than depend on an abandoned package, Stage 1 vendors a ~80-line local implementation of the standard mirrored-div algorithm at `src/lib/caret-position.ts` (MIT-licensed, origin cited in the file header). The algorithm is well-understood, public-domain engineering, and keeping it in-tree avoids a supply-chain risk for a feature that ships for years. Unit-tested against a fixture textarea.

**Accessibility (WAI-ARIA combobox pattern).** Keyboard navigation alone isn't enough — screen-reader users need the right ARIA wiring. The textarea gets `role="combobox"`, `aria-expanded` (true when the dropdown is open), `aria-controls` pointing to the listbox id, `aria-activedescendant` pointing to the currently-highlighted option id, and `aria-autocomplete="list"`. The dropdown gets `role="listbox"` with `role="option"` children, each with a stable `id`. DOM focus stays on the textarea; visual focus inside the listbox is driven by `aria-activedescendant`. `Enter` commits the active descendant and closes. This matches the W3C APG "Editable Combobox With List Autocomplete" pattern.

**Critical caveat:** `aria-activedescendant` does **not** actually move DOM focus — it's a pure announcement to assistive technology. The JavaScript still has three responsibilities: (1) update `aria-activedescendant` on `↑/↓`, (2) manually `scrollIntoView({block: 'nearest'})` the active option so browser-zoom users can see it, (3) apply a visual highlight class to the active option that tracks `aria-activedescendant` exactly — the sighted keyboard user must see the same option the screen reader announces. Mismatch between visual focus and `aria-activedescendant` is a common a11y bug.

**Discoverability hints.** Features hidden behind a trigger character have notoriously low discoverability — new users won't know to type `$`. Two affordances:
1. **Placeholder text adapts.** If the library contains at least one variable, the prompt textarea placeholder changes from `Describe what you want to see...` to `Describe what you want to see... (type $ to use variables)`.
2. **`$` pill button.** A small pill sits to the left of the textarea (near the existing `⊖` negative-prompt toggle). Clicking it inserts `$` at the caret and pops the dropdown open. Hidden when the library has zero variables (shows the "create your first variable" empty state in the Library tab instead).

**Syntax highlighting overlay.** `$name` and `{wildcards}` are highlighted inside the textarea using the standard transparent-textarea technique: the textarea sits on top with `-webkit-text-fill-color: transparent` (works cross-browser — Firefox, Chrome, Safari, Edge) and `caret-color: var(--text-primary)` so the caret stays visible. A `<pre>` element sits directly behind it with identical font metrics, padding, and scroll position, rendering tokenized spans for vars and wildcards. On every textarea `input` and `scroll` event, the `<pre>` re-tokenizes and syncs `scrollTop`/`scrollLeft`.

Re-tokenizing on every keystroke is fine for typical Flopsy prompts (well under 2KB, usually a single paragraph). If someone ever types a 50KB prompt, typing may lag — at that point we'd debounce re-tokenization by ~50ms with `requestIdleCallback`, but this is a hypothetical future concern and the v1 implementation is straightforward and synchronous. If overlay sync turns out to be fiddly in practice, v1 falls back to unhighlighted textareas — the feature works fine without it.

**Component boundary.** `PromptAutocomplete.tsx` is fully decoupled from `useLibrary`. It takes `items: Array<{id, label, description?}>` as a prop along with controlled input state and an `onSelect` callback. This way the same component serves stage 1 (variable names) and stage 3 (variable values for pinning) — different `items` source, same behavior.

**XSS hygiene.** All user-entered strings (variable values, prompt templates, titles, pinned values, preview text) are rendered via React's default text interpolation, which escapes content automatically. The raw-HTML injection prop is not used anywhere — the syntax highlighting overlay builds its `<pre>` content via React element construction, not string concatenation, so token spans are safe. DOMPurify is not required because we never render user input as HTML. Any future change that wants to introduce rich-text rendering (e.g., Markdown-formatted prompt descriptions) must go through DOMPurify explicitly and be called out in review as a security-relevant change.

**List search.** The Library tab list columns (left side) use a simple case-insensitive substring match against `name` (variables) or `title` + `prompt` (saved prompts). No fuzzy search in v1 — substring is fast, predictable, and matches what users expect from a small list they created themselves. If post-launch usage shows libraries growing past ~50 entries with users asking for typo-tolerant search, we swap to `fuzzysort` (1KB, zero deps, ~1ms for thousands of items).

### Save preset flow

A bookmark `+` button sits next to the Generate button in the prompt bar. Clicking it opens a small inline popover with a title field (prefilled with `Untitled preset {N}`, where `N` is the next counter) and Save/Cancel. On save, `POST /api/library/prompts` with the current raw prompt, negative prompt, `selectedModel.id`, and current settings. Success/error toast.

### Load preset flow

Clicking "Load into Generate" on a saved prompt:
1. **Overwrite guard.** If the current prompt bar is non-empty and differs from the preset, show a small inline confirmation ("Replace current prompt? This will overwrite what you've typed."). If the current prompt is empty or already identical, skip the confirm.
2. Switch `activeSection` to `"generate"`
3. If preset's `model_id` matches a downloaded model, set `selectedModel` to it
4. Write the preset's settings to `flopsy:settings:<model.id>` localStorage (the existing model-change sync effect picks them up — same trick as `handleRemix`)
5. Fill `prompt` and `negative_prompt` in `GenerateView`
6. If the model is missing, toast a warning and keep the currently-selected model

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
- `src/lib/caret-position.ts` — new. Vendored mirrored-div caret-to-pixel algorithm (~80 lines), unit-tested. No new npm dependency.
- `src/lib/api.ts` — `Variable` interface, `api.library.variables.*` methods.
- `src/hooks/useLibrary.ts` — new. Fetch on mount, mutate helpers, optimistic updates via React 19's `useOptimistic`. Error path: toast + refetch (no automatic rollback).
- `src/components/Library.tsx` — new. Tab shell with sub-tab bar (Variables populated, Saved Prompts stubbed as "Coming soon"). Empty-state copy for Variables sub-tab.
- `src/components/VariableEditor.tsx` — new. Two-column list + editor. Name validation feedback.
- `src/components/PromptAutocomplete.tsx` — new. Generic dropdown (takes `items` prop so stage 3 can reuse it). Full WAI-ARIA combobox attributes (`role="combobox"`, `aria-expanded`, `aria-controls`, `aria-activedescendant`, `aria-autocomplete="list"`). Keyboard nav, filter logic, caret-anchored positioning via `textarea-caret-position`.
- `src/components/PromptOverlay.tsx` — new. Transparent-textarea syntax highlighting layer: `<pre>` behind, textarea on top with `-webkit-text-fill-color: transparent`, scroll sync on `input`/`scroll`.
- `src/components/GenerateView.tsx` — wire autocomplete into positive and negative textareas. Add `$` pill discoverability button. Adapt placeholder when library is non-empty.
- `src/components/IconRail.tsx` — 5th entry, `Cmd+4`.
- `src/App.tsx` — route the new section, add `library` to `AppSection`.
- `src/styles.css` — Library + autocomplete + overlay styling.

**Ships:** Fully working variable system end-to-end. Create a variable, reference it in the prompt bar with autocomplete (discoverable via the `$` pill and placeholder hint, accessible via screen reader), generate, expansion visible in backend logs, resulting gallery entry shows the expanded prompt.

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
- **Lifespan note:** `TestClient` must be used as a context manager (`with TestClient(app) as client:`) to trigger the FastAPI `lifespan` and initialize `app.state.library`. A bare `TestClient(app)` never runs lifespan and will fail with an uninitialized manager. Alternatively, tests can override the `get_library` dependency via `app.dependency_overrides[get_library] = lambda: test_manager` before entering the client context to bypass lifespan entirely and inject a fresh manager per test — preferred for fast, isolated unit tests.
- `POST /api/library/variables` returns 201 + full object.
- `GET` after `POST` reflects the new entry.
- `DELETE` removes it, returns 204 with **empty body** (assert `response.content == b""`, not `response.json()`).
- `POST` with duplicate name → 409. `POST` with empty values list → 400. `POST` with missing required field → 422 (Pydantic default).
- `GET /api/library/export` returns the full `library.json` shape. `POST /api/library/import` round-trips with `mode: "replace"` — after import, `GET` reflects the imported state exactly.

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

## Design Decisions

Non-obvious choices made in this design, surfaced so the reader doesn't have to reverse-engineer them.

### Variable reference syntax: `$name` (not `__name__`)

The dominant prior art in the Stable Diffusion ecosystem is AUTOMATIC1111's `sd-dynamic-prompts` extension, which uses `__name__` (double underscores) as its wildcard reference syntax. Flopsy chooses `$name` instead, for three reasons:

1. **Broader familiarity.** `$` is recognizable from shell scripts, Makefiles, template engines (Mustache, Handlebars), and most environment-variable systems. Users coming from a general software background will recognize it immediately. `__name__` is only familiar if you've used A1111.
2. **Visual distinction from the existing `{a|b|c}` wildcard syntax.** `{` and `$` have different shapes and live in different ergonomic positions on the keyboard. `__name__` and `{a|b}` are both low-profile punctuation clusters that blend together in a long prompt.
3. **Simpler autocomplete trigger.** A single-character trigger (`$`) is cleaner for dropdown activation than a two-character sequence (`__`), which requires ambiguity resolution if the user intends a literal double-underscore.

**Tradeoff accepted:** users migrating from A1111 with a muscle-memory of `__subject__` will need to adapt. Mitigation: the discoverability hint (placeholder + `$` pill button) makes the new syntax immediately obvious. If this becomes a real pain point in post-launch feedback, supporting `__name__` as a second accepted syntax is a ~10-line change in the backend regex — we can add it without rework.

### Batch (all-or-nothing) import, not bulk (per-item partial success)

Import uses batch semantics (the whole payload validates + commits atomically, or nothing does) rather than bulk semantics (each item independently succeeds or fails). Batch is simpler to reason about — there's no "partially imported" state the user has to recover from — and library imports are low-volume enough that partial-success doesn't carry real throughput benefits. If a single item is malformed, the user fixes it and retries. Terminology follows industry convention (e.g., SPS API standards): *bulk* = independent items, *batch* = all-or-nothing transaction.

### No API versioning in the URL path

The Flopsy backend is local, single-user, and ships together with its frontend in the same binary. There's no external API consumer, no SDK, no staged rollout. Versioning the URL (`/api/v1/library/...`) would add ceremony with zero near-term benefit. Schema evolution lives in `library.json`'s `schema_version` field, which is enough to migrate users across app upgrades. If Flopsy ever gets a remote-serve mode with external clients, we revisit.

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

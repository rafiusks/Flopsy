<!-- human -->
# GGUF Model Management UI — Design Spec

**Goal:** Let users search, browse, download, and manage GGUF chat models through the Flopsy UI instead of manually placing files.

**Context:** This is spec 1 of 2. Spec 2 (future) adds mlx-lm as an alternative chat backend. This spec focuses on GGUF model management only — no new inference backend.

**Architecture:** Hybrid approach — Models screen gets a "Chat Models" tab for browsing/downloading, Chat tab dropdown gets a light upgrade with a cross-navigation link. Both surfaces share the same `~/.flopsy/models/gguf/` storage and `/api/chat/*` endpoints.

---

## 1. Models Screen — Chat Models Tab

### Tab Layout

Third tab in ModelsScreen: `Library | Discover | Chat Models`

Tab selection persisted to localStorage key `flopsy:models-tab` (existing mechanism).

### Search

- Search bar at top, queries HuggingFace API filtered to GGUF repos
- Debounced input (500ms) — HF API is slower than local filtering, avoid excessive requests
- **Default view (empty query):** show trending GGUF models — call `HfApi().list_models(filter="gguf", sort="downloads", limit=20)` with no search term. Not curated, but not blank
- **Size filter pills** below search bar: All | Small (≤3B) | Medium (4-9B) | Large (10B+) — client-side filter on `tags` field (HF tags include parameter counts like `"3b"`, `"7b"`, `"13b"`)

### Results Grid

Cards showing:
- Model name (repo name, cleaned)
- Author
- Download count
- Parameter size (from HF repo tags if available)
- **Compatibility indicator:** green/yellow/red dot based on estimated Q4 size vs system RAM. Computed client-side from `system_ram_mb` (fetched once via `GET /api/chat/system-ram`) and parameter count heuristic. Tag parsing: extract first match of `/(\d+)[bB]/` from tags array. If no param tag found, omit indicator (show grey dot). Green = estimated Q4 fits (params_B × 0.6 GB ≤ RAM - 4GB), yellow = tight, red = won't fit
- Likes count

**Loading state:** skeleton cards while search runs.
**Error state:** inline error banner with retry button ("HuggingFace search failed — check your connection").
**Empty results:** "No GGUF models found for '{query}'" with suggestion to try different terms.

### Model Detail View

On card click, opens detail view (same pattern as existing ModelCard):
- README via `ModelCardReadme` (reuse existing lazy-loaded component)
- **GGUF file picker table:**
  - Columns: filename, file size, RAM estimate (file size × 1.2), status tag
  - **Loading state:** spinner while `gguf-files` endpoint responds (can be slow — HF `list_repo_tree` is blocking)
  - **Error state:** "Failed to list files" with retry
  - "Already downloaded" badge if file exists locally
  - Download button per file (recommended file pre-highlighted)
- "Open in Chat →" button — visible when any file for this model is downloaded (not only after a fresh download). Navigates to Chat tab with `sectionParams: {loadModel: downloaded_filename}` to auto-load
- Escape key returns to grid (existing pattern)

### Local Models Section

At top of Chat Models tab, above search:
- List of locally downloaded GGUF files from `/api/chat/models`
- Each entry: filename (sans `.gguf`), file size, "Load in Chat →" button, delete button
- "Load in Chat →" navigates to Chat tab with `sectionParams: {loadModel: filename}`. ChatView reads this param on mount and auto-triggers `handleLoadModel(filename)` — user lands on Chat with model loading
- Delete calls `DELETE /api/chat/models/{filename}` (new endpoint)
- Confirmation dialog before delete ("Delete gemma-3-1b-it-Q4_K_M? This cannot be undone.")

---

## 2. Chat Tab Dropdown Upgrade

### Display Name Cleanup

Strip `.gguf` extension, show size: `gemma-3-1b-it-Q4_K_M (769 MB)`

### "Browse models →" Link

Last item in `<select>` dropdown, navigates to Models screen Chat Models tab.

Technically: `<option>` with sentinel value `"__browse__"`. In onChange handler, if value is `"__browse__"`, call `onNavigate("models", {tab: "chat-models"})` and reset `selectedModel` to previous value (not null — preserve current selection).

### Empty State Update

Existing empty states updated:
- "No models downloaded" state: add "Browse models" button linking to Models screen Chat Models tab
- "Select a model" state: unchanged (models exist, just pick one)

---

## 3. Backend — HF GGUF Search Endpoint

### `GET /api/chat/discover?q=<query>`

- If `q` is empty or omitted: calls `HfApi().list_models(filter="gguf", sort="downloads", limit=20)` (trending)
- If `q` provided: calls `HfApi().list_models(search=query, filter="gguf", sort="downloads", limit=20)`
- Blocking HF call → `run_in_executor`
- **Caching:** Search queries not cached. Trending (empty query) response cached in-memory for 10 minutes (lost on backend restart — acceptable for desktop app). Same results for all callers, no reason to re-hit HF API on every tab mount
- **Error handling:** `HfApi` network errors → 502 with `{"detail": "HuggingFace API unavailable"}`. Invalid repos or rate limits → 429/502 with descriptive detail.

**Response model `ChatDiscoverModel`:**
```
id: str              # HF repo id (e.g., "google/gemma-3-4b-it-GGUF")
author: str
downloads: int
likes: int
tags: list[str]      # includes parameter count tags ("3b", "7b", etc.)
pipeline_tag: str | None
last_modified: str
```

**Note on pagination:** Initial implementation returns top 20 results only. No offset/cursor. If needed later, add `offset` query param — HF API supports it natively.

### `GET /api/chat/gguf-files?model_id=<repo_id>` (existing, enhanced)

Enhanced response wraps file list in object. Backend computes per-file recommendation using available RAM internally.

**Response shape change:** was flat `GGUFFile[]`, now wrapped in `GGUFFilesResponse` object. Frontend code must update to read `.files`.

Response:
```
{
  files: [{filename, size_bytes, ram_estimate_mb, status}]
}
```

RAM info comes from `GET /api/chat/system-ram` (fetched once on tab mount), not duplicated here.

`ram_estimate_mb`: file size × 1.2 (accounts for KV cache and runtime overhead).

`status` field per file (computed by backend using `psutil.virtual_memory().available` internally):
- `"recommended"` — the Q4_K_M variant if it fits in `available_ram - 4096 MB`. If no Q4_K_M exists, fall back to smallest Q4 variant, then Q5_K_M. Only one file gets this tag. Rationale: Q4_K_M offers 92-98% quality retention at lowest practical RAM — research confirms it as the default sweet spot.
- `"fits"` — `ram_estimate_mb <= available_ram - 4096 MB` but not the recommended pick.
- `"tight"` — `ram_estimate_mb <= available_ram` but less than 4 GB headroom.
- `"too_large"` — `ram_estimate_mb > available_ram`.
- `"downloaded"` — file already exists in `~/.flopsy/models/gguf/` (overrides above).

### `GET /api/chat/system-ram` (new)

Returns `{total_ram_mb: int, available_ram_mb: int}` from `psutil.virtual_memory()`. `total` for card compatibility estimates, `available` for file picker "tight"/"too_large" thresholds. Lightweight, no HF calls. Frontend fetches once on Chat Models tab mount.

### `DELETE /api/chat/models/{filename}` (new)

Deletes GGUF file from `~/.flopsy/models/gguf/`.

**Security:** Sanitize `filename` — reject if it contains `/`, `..`, or null bytes. Only allow `[a-zA-Z0-9._-]` characters. Return 400 for invalid filenames, 404 if not found.

If the file is currently loaded in llama-server, unload it first via `llm_server.unload_model()` before deleting.

---

## 4. Download Integration

### Progress Tracking

GGUF downloads report through existing `/api/downloads` polling endpoint. QueuePanel shows progress — no new download UI needed.

`POST /api/chat/download` upgraded to:
- Return `download_id` in response
- **Progress mechanism:** `hf_hub_download` does not expose a direct `progress_callback`. Instead, pass a custom `tqdm_class` that feeds progress updates to the shared download state dict read by `/api/downloads`. The custom tqdm class overrides `update()` to write `{downloaded_bytes, total_bytes}` to the tracker.
- Label in QueuePanel: `"Downloading gemma-3-1b-it-Q4_K_M.gguf"`
- **Concurrent download limit:** max 3 simultaneous GGUF downloads. Additional requests queued. Prevents bandwidth saturation and HF rate limiting.
- **Response model:** `{download_id: str, status: "downloading" | "queued" | "exists", filename: str}`. `download_id` is a UUID4 string
- **Thread safety:** Custom tqdm class writes to download tracker via thread-safe dict updates (GIL protects simple dict assignment in CPython, but use a lock if tracker grows complex)

### Cancel

`DELETE /api/chat/download/{download_id}` aborts in-flight download, deletes partial file. Uses path param (consistent with other DELETE endpoints).

**Mechanism:** Set a cancel flag on the download tracker entry. The custom `tqdm_class.update()` checks this flag each chunk and raises an exception to abort `hf_hub_download`. Clean up partial file in the exception handler.

### Resume

`hf_hub_download` supports resume natively (etag-based partial file detection). Behavior:
- Explicit cancel (user clicks cancel) → delete partial file
- Connection lost / app restart → partial file preserved → next attempt resumes automatically

---

## 5. Navigation Wiring

### Chat → Models Screen

Two entry points:
1. "Browse models →" sentinel option in Chat dropdown
2. "Browse models" button in empty state (no models downloaded)

Both call `onNavigate("models", {tab: "chat-models"})`.

### Models Screen → Chat

"Open in Chat →" / "Load in Chat →" buttons. Both call `onNavigate("chat", {loadModel: filename})`.

### App.tsx Changes

- Add optional `sectionParams` state alongside `activeSection`
- `setActiveSection("models", {tab: "chat-models"})` sets both
- ModelsScreen accepts `initialTab` prop, uses it on mount
- ChatView accepts optional `loadModel` param from `sectionParams`. On mount, if `loadModel` is set, auto-triggers `handleLoadModel(filename)`. Otherwise remounts fresh and fetches model list

---

## 6. TypeScript Interfaces

```typescript
// New
interface ChatDiscoverModel {
  id: string;
  author: string;
  downloads: number;
  likes: number;
  tags: string[];
  pipeline_tag: string | null;
  last_modified: string;
}

// Enhanced (was flat list, now wrapped — breaking change from old flat array)
interface GGUFFilesResponse {
  files: GGUFFile[];
}

// System RAM info (fetched once on tab mount)
interface SystemRAM {
  total_ram_mb: number;
  available_ram_mb: number;
}

// GGUFFile — enhanced with status
interface GGUFFile {
  filename: string;
  size_bytes: number;
  ram_estimate_mb: number;
  status: "recommended" | "fits" | "tight" | "too_large" | "downloaded";
}

// Existing ChatModelEntry — unchanged
```

---

## 7. Files to Create or Modify

### Create
- `src/components/ChatModelsTab.tsx` — Chat Models tab container: local models list + search bar + size filter pills
- `src/components/ChatModelGrid.tsx` — Search results grid with compatibility indicators
- `src/components/ChatModelDetail.tsx` — Model detail: README + GGUF file picker + download actions

### Modify
- `backend/flopsy/server.py` — add `/api/chat/discover`, `/api/chat/system-ram`, `DELETE /api/chat/models/{filename}`, `DELETE /api/chat/download/{download_id}`, enhance `/api/chat/gguf-files` response, wire GGUF downloads into download tracker with custom tqdm, add concurrent download limit
- `src/components/ModelsScreen.tsx` — add Chat Models tab
- `src/components/ChatView.tsx` — dropdown display cleanup, "Browse models →" option, empty state links
- `src/lib/api.ts` — add `ChatDiscoverModel`, `GGUFFilesResponse`, new API methods, update `getGGUFFiles` return type
- `src/App.tsx` — `sectionParams` state, `onNavigate` callback passed to ChatView + ModelsScreen

---

## Out of Scope

- Featured/curated GGUF model list (trending-by-downloads serves as default view instead)
- mlx-lm backend (separate spec)
- Custom llama-server flags per model (context size, GPU layers)
- Chat history persistence
- System prompt configuration
- Pagination beyond 20 results (add offset param later if needed)
- Quant tooltips / educational UI (keep it simple for v1)
- Estimated tokens/sec per quant (would need benchmarking data we don't have)

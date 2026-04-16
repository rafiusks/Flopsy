# GGUF Model Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add GGUF chat model browsing, downloading, and management to Flopsy via a new "Chat Models" tab in the Models screen, with cross-navigation to the Chat tab.

**Architecture:** Backend gets new endpoints for HF GGUF search, system RAM, model deletion, and enhanced download with progress tracking. Frontend gets three new components (ChatModelsTab, ChatModelGrid, ChatModelDetail) wired into ModelsScreen. App.tsx gains `sectionParams` for cross-tab navigation. ChatView dropdown gets a light upgrade.

**Tech Stack:** Python/FastAPI backend, React 19/TypeScript frontend, `huggingface_hub` for HF API, existing `DownloadManager` pattern for progress tracking.

**Spec:** `docs/superpowers/specs/2026-04-16-gguf-model-management-design.md`

---

## File Structure

### Create
| File | Responsibility |
|------|---------------|
| `backend/tests/test_chat_discover.py` | Tests for discover, system-ram, delete, enhanced gguf-files, download upgrade |
| `src/components/ChatModelsTab.tsx` | Tab container: local models list + search bar + size filter pills, fetches system RAM once |
| `src/components/ChatModelGrid.tsx` | Search results card grid with compatibility dots |
| `src/components/ChatModelDetail.tsx` | Detail view: README + GGUF file picker table + download/navigate actions |

### Modify
| File | Changes |
|------|---------|
| `backend/flopsy/server.py` | New endpoints: `GET /api/chat/discover`, `GET /api/chat/system-ram`, `DELETE /api/chat/models/{filename}`, `DELETE /api/chat/download/{download_id}`. Enhance `GET /api/chat/gguf-files` response shape. Upgrade `POST /api/chat/download` with progress tracking + concurrency limit |
| `src/lib/api.ts` | New interfaces: `ChatDiscoverModel`, `GGUFFilesResponse`, `SystemRAM`. New methods in `api.chat`: `discover`, `getSystemRAM`, `deleteModel`, `cancelDownload`. Update `getGGUFFiles` return type |
| `src/components/ModelsScreen.tsx` | Add `"chat-models"` to Tab union. Accept `initialTab` prop. Render `ChatModelsTab` for third tab |
| `src/App.tsx` | Add `sectionParams` state. Create `handleNavigate(section, params?)` helper. Pass to ChatView + ModelsScreen |
| `src/components/ChatView.tsx` | Accept `onNavigate` + `loadModel` props. Strip `.gguf` from dropdown display. Add `__browse__` sentinel option. Update empty states with "Browse models" button. Auto-load on `loadModel` prop |
| `src/components/IconRail.tsx` | No changes needed (Tab type is `"chat-models"` inside ModelsScreen, not a new sidebar section) |

---

### Task 1: Backend — New endpoints (discover, system-ram, delete model)
**Model: Sonnet**
**Files:**
- Modify: `backend/flopsy/server.py`
- Create: `backend/tests/test_chat_discover.py`

These are straightforward REST endpoints. Read the spec Section 3 for exact behavior.

**Context the agent needs:**
- Existing chat endpoints are at `server.py:2139-2278`. Add new endpoints in the same region.
- Pydantic models for chat are at `server.py:175-188` (`ChatLoadRequest`, `ChatLoadResponse`, `ChatStatusResponse`, `ChatModelEntry`). Add new models adjacent.
- `LLMServer` is imported at `server.py:37` and available as `app.state.llm_server`.
- GGUF dir is `Path.home() / ".flopsy" / "models" / "gguf"`.
- `psutil` is already imported in `server.py`.
- For `run_in_executor` pattern, see existing `chat_gguf_files` at line ~2232.
- Test pattern: see `backend/tests/test_chat_routes.py` — uses `TestClient`, mocks `app.state.llm_server`, patches `Path.home`.

**Steps:**

- [ ] **Step 1:** Add Pydantic models: `ChatDiscoverModel(id, author, downloads, likes, tags, pipeline_tag, last_modified)`, `SystemRAMResponse(total_ram_mb, available_ram_mb)`.

- [ ] **Step 2:** Add `GET /api/chat/discover` endpoint. Query param `q` (optional). If empty → `HfApi().list_models(filter="gguf", sort="downloads", limit=20)`. If provided → same with `search=q`. Run in executor. Cache trending (empty q) result in a module-level `_trending_cache = {"data": None, "expires": 0}` dict, 10 min TTL. Wrap HF errors → 502.

- [ ] **Step 3:** Add `GET /api/chat/system-ram` endpoint. Return `SystemRAMResponse` from `psutil.virtual_memory()` — `.total // (1024*1024)` for total, `.available // (1024*1024)` for available.

- [ ] **Step 4:** Add `DELETE /api/chat/models/{filename}` endpoint. Validate filename with regex `^[a-zA-Z0-9._-]+$` — return 400 if invalid. Check file exists in gguf dir — 404 if not. If `llm_server` running and `loaded_model == filename`, call `unload_model()` first. Then delete file. Return `{"status": "deleted"}`.

- [ ] **Step 5:** Enhance `GET /api/chat/gguf-files` — change return type from flat list to `{"files": [...]}`. Each file gets `ram_estimate_mb` (size_bytes × 1.2 / 1024 / 1024, rounded) and `status` field. Status logic: check if file exists locally → `"downloaded"`. Otherwise compute from `psutil.virtual_memory().available`: find Q4_K_M file (or fallback Q4/Q5) → mark `"recommended"` if fits with 4GB headroom. Others: `"fits"` / `"tight"` / `"too_large"` based on RAM thresholds.

- [ ] **Step 6:** Write tests in `test_chat_discover.py`: test discover with/without query (mock HfApi), test trending cache TTL, test system-ram returns ints, test delete model (valid/invalid filename, loaded model unloads first, 404), test enhanced gguf-files response shape with status field.

- [ ] **Step 7:** Run tests: `cd backend && .venv/bin/pytest tests/test_chat_discover.py -v`

- [ ] **Step 8:** Commit: `feat(chat): add discover, system-ram, delete, enhanced gguf-files endpoints`

---

### Task 2: Backend — Download upgrade with progress tracking + cancel
**Model: Opus**
**Files:**
- Modify: `backend/flopsy/server.py`
- Modify: `backend/tests/test_chat_discover.py` (add download tests)

This is the most complex backend task — needs custom tqdm class, integration with existing `DownloadManager.active_downloads` dict, cancel mechanism, concurrency limit.

**Context the agent needs:**
- Existing download system: `DownloadManager` in `sources.py` uses `active_downloads: dict[str, DownloadTask]` (line 729). `DownloadTask` dataclass at line 121 has fields: model_id, model_name, source, status, progress, downloaded_mb, total_mb, speed_mbps, error, files, current_file, _cancel.
- `/api/downloads` endpoint at server.py:1382 iterates `download_mgr.active_downloads.values()` to return progress.
- GGUF downloads should register entries in `download_mgr.active_downloads` so `/api/downloads` polling picks them up automatically. Use `model_id = f"gguf:{filename}"` as key to avoid collision with image model downloads.
- Existing `POST /api/chat/download` at server.py:2256 just calls `hf_hub_download` in executor with no progress. Upgrade it.
- `hf_hub_download` accepts `tqdm_class` param. Create a custom class that inherits from `tqdm.utils.CallbackIOWrapper` or just provides `__init__(self, *args, **kwargs)`, `update(self, n)`, `close(self)` — hf_hub internally creates an instance and calls `update()` per chunk.
- Cancel: set `_cancel = True` on the DownloadTask. Custom tqdm `update()` checks flag → raises `CancelledError`. Clean up partial file in except block.
- Concurrency: use `asyncio.Semaphore(3)`. Acquire before starting download, release after.
- Return `download_id` (UUID4) so frontend can cancel specific downloads.

**Steps:**

- [ ] **Step 1:** Create `_GGUFProgressTqdm` class in server.py (near chat endpoints). Must implement `__init__(**kwargs)` capturing `total` from kwargs, `update(n)` that increments downloaded bytes and updates the DownloadTask entry, checks cancel flag, and `close()`. Raise a custom `DownloadCancelled` exception on cancel.

- [ ] **Step 2:** Add module-level `_gguf_downloads: dict[str, DownloadTask] = {}` and `_gguf_semaphore = asyncio.Semaphore(3)`. Register GGUF downloads into `download_mgr.active_downloads` using key `f"gguf:{filename}"` so `/api/downloads` picks them up.

- [ ] **Step 3:** Upgrade `POST /api/chat/download`: generate `download_id = str(uuid4())`. Create DownloadTask entry. If file exists return `{"download_id": download_id, "status": "exists", "filename": ...}`. Otherwise spawn background task with semaphore: `asyncio.create_task(_do_gguf_download(...))`. Return `{"download_id": download_id, "status": "downloading"|"queued", "filename": ...}`.

- [ ] **Step 4:** Implement `_do_gguf_download(repo_id, filename, download_id, task)` async function. Acquire semaphore. Update task status to DOWNLOADING. Run `hf_hub_download` in executor with custom tqdm_class. On success: status=COMPLETED. On DownloadCancelled: delete partial file, status=CANCELLED. On any other error: status=FAILED, set error msg. Release semaphore in finally.

- [ ] **Step 5:** Add `DELETE /api/chat/download/{download_id}` endpoint. Find task in `download_mgr.active_downloads` by scanning values for matching download_id (store download_id on task). Set `_cancel = True`. Return 200 or 404.

- [ ] **Step 6:** Write tests: test download creates task in active_downloads, test cancel sets flag, test exists returns early, test progress tqdm updates task fields.

- [ ] **Step 7:** Run all chat tests: `cd backend && .venv/bin/pytest tests/test_chat_discover.py tests/test_chat_routes.py -v`

- [ ] **Step 8:** Commit: `feat(chat): upgrade GGUF download with progress tracking, cancel, concurrency limit`

---

### Task 3: Frontend — TypeScript interfaces + API client methods
**Model: Haiku**
**Files:**
- Modify: `src/lib/api.ts`

Mechanical task — add interfaces and methods matching spec Section 6.

**Context the agent needs:**
- Existing chat namespace at api.ts:596-617. Add new methods there.
- Existing interfaces around line 333-350 (ChatStatus, ChatModelEntry, etc). Add new ones adjacent.
- Follow existing `request<T>()` pattern for all calls.
- `GGUFFile` interface already exists (check current shape) — needs `ram_estimate_mb` and `status` fields added.

**Steps:**

- [ ] **Step 1:** Add interfaces: `ChatDiscoverModel`, `GGUFFilesResponse`, `SystemRAM`. Update existing `GGUFFile` to add `ram_estimate_mb: number` and `status: "recommended" | "fits" | "tight" | "too_large" | "downloaded"`.

- [ ] **Step 2:** Add methods to `api.chat`: `discover(query?: string)` → GET `/api/chat/discover?q=...`, `getSystemRAM()` → GET `/api/chat/system-ram`, `deleteModel(filename: string)` → DELETE `/api/chat/models/{filename}`, `cancelDownload(downloadId: string)` → DELETE `/api/chat/download/{downloadId}`.

- [ ] **Step 3:** Update `getGGUFFiles` return type from `GGUFFile[]` to `GGUFFilesResponse`.

- [ ] **Step 4:** Run TypeScript check: `npx tsc --noEmit` (will have errors in ChatView.tsx from changed return type — expected, fixed in Task 7).

- [ ] **Step 5:** Commit: `feat(chat): add GGUF management TypeScript interfaces and API methods`

---

### Task 4: Frontend — App.tsx navigation wiring (sectionParams)
**Model: Haiku**
**Files:**
- Modify: `src/App.tsx`

Add `sectionParams` state and `handleNavigate` helper.

**Context the agent needs:**
- `activeSection` state at App.tsx:70. `AppSection` type from IconRail.tsx.
- Section rendering at App.tsx:420-478. ChatView at line 476, ModelsScreen at line 448.
- ModelsScreen props interface: `{ models, onSelectModel }`. Will gain `initialTab?: string`.
- ChatView currently takes no props. Will gain `onNavigate`, `loadModel?`.

**Steps:**

- [ ] **Step 1:** Add state: `const [sectionParams, setSectionParams] = useState<Record<string, unknown>>({})`.

- [ ] **Step 2:** Add helper: `const handleNavigate = useCallback((section: AppSection, params?: Record<string, unknown>) => { setActiveSection(section); setSectionParams(params ?? {}); }, [])`. Clear sectionParams when IconRail onChange fires (user manually switches tabs).

- [ ] **Step 3:** Pass to ModelsScreen: `initialTab={sectionParams.tab as string | undefined}` and `onNavigate={handleNavigate}`.

- [ ] **Step 4:** Pass to ChatView: `onNavigate={handleNavigate}` and `loadModel={sectionParams.loadModel as string | undefined}`. Clear `loadModel` from params after ChatView mounts (so remount doesn't re-trigger): add effect in App.tsx that clears `sectionParams` when `activeSection` changes.

- [ ] **Step 5:** TypeScript check passes: `npx tsc --noEmit` (ModelsScreen and ChatView don't accept these props yet — will error. That's expected, fixed in Tasks 5-7).

- [ ] **Step 6:** Commit: `feat(chat): add sectionParams navigation wiring in App.tsx`

---

### Task 5: Frontend — ModelsScreen "Chat Models" tab integration
**Model: Sonnet**
**Files:**
- Modify: `src/components/ModelsScreen.tsx`

Add third tab. Wire to ChatModelsTab (which doesn't exist yet — import will error until Task 6).

**Context the agent needs:**
- Tab type at ModelsScreen.tsx:19 is `"library" | "discover"`. Add `"chat-models"`.
- Tab rendering: read ModelsScreen.tsx fully to see how tab bar is rendered (likely a row of buttons/spans).
- `initialTab` prop: use it in useState initializer — `loadJSON(...) ?? initialTab ?? "library"`.
- `onNavigate` prop: pass through to ChatModelsTab.
- Card pattern: when tab is `"chat-models"`, don't use the shared ModelCard — ChatModelDetail is separate.

**Steps:**

- [ ] **Step 1:** Extend `Tab` type to `"library" | "discover" | "chat-models"`. Update Props interface to add `initialTab?: string` and `onNavigate?: (section: string, params?: Record<string, unknown>) => void`.

- [ ] **Step 2:** Update tab useState initializer to respect `initialTab` prop (if provided, use it; otherwise loadJSON fallback).

- [ ] **Step 3:** Add "Chat Models" tab button in the tab bar JSX, same pattern as existing tabs.

- [ ] **Step 4:** Add conditional render: `{tab === "chat-models" && <ChatModelsTab onNavigate={onNavigate} />}`. Import ChatModelsTab (will fail until Task 6 — create empty stub file `src/components/ChatModelsTab.tsx` that exports a placeholder div).

- [ ] **Step 5:** Commit: `feat(chat): add Chat Models tab to ModelsScreen`

---

### Task 6: Frontend — ChatModelsTab + ChatModelGrid + ChatModelDetail
**Model: Opus**
**Files:**
- Create: `src/components/ChatModelsTab.tsx`
- Create: `src/components/ChatModelGrid.tsx`
- Create: `src/components/ChatModelDetail.tsx`
- Modify: `src/styles.css`

This is the largest frontend task — three new components. Follow existing patterns from DiscoverGrid.tsx and ModelCard.tsx.

**Context the agent needs:**
- Read `src/components/DiscoverGrid.tsx` for search pattern (debounce, loading/error/empty states, card rendering).
- Read `src/components/ModelCard.tsx` for detail view pattern (back button, README loading, escape key).
- Read `src/components/ChatMarkdown.tsx` / ModelCardReadme for lazy markdown rendering.
- CSS: add to `src/styles.css` using existing dark theme variables and BEM naming (`chat-models__*`). Look at existing `.models-screen__*` and `.discover-grid__*` classes for patterns.
- `api.chat.discover()`, `api.chat.getSystemRAM()`, `api.chat.getGGUFFiles()`, `api.chat.download()`, `api.chat.deleteModel()`, `api.chat.cancelDownload()` — all from Task 3.
- `formatMB` from `src/lib/formatting.ts` for size display.

**ChatModelsTab.tsx:**
- Props: `{ onNavigate }`.
- State: `systemRAM` (fetched once on mount via `api.chat.getSystemRAM()`), `localModels` (from `api.chat.getModels()`), `selectedModel` (ChatDiscoverModel | null for grid→detail swap), `searchQuery`.
- Renders: local models section (top), search bar, size filter pills (All/Small/Medium/Large), then either ChatModelGrid or ChatModelDetail based on selectedModel.
- Local models section: each entry shows name (strip .gguf), size (formatMB), "Load in Chat →" button (calls `onNavigate("chat", {loadModel: filename})`), delete button (confirm dialog → `api.chat.deleteModel(filename)` → refresh).

**ChatModelGrid.tsx:**
- Props: `{ query, systemRAM, onSelect }`.
- Fetches `api.chat.discover(query)` on query change (500ms debounce via useEffect + setTimeout).
- Size filter: client-side on tags. Extract param count from tags via `/(\d+)[bB]/` regex.
- Compatibility dot: green/yellow/red/grey based on `params_B * 0.6 * 1024` vs `systemRAM.total_ram_mb - 4096`.
- Card click → `onSelect(model)`.
- Loading: skeleton cards. Error: banner with retry. Empty: message.

**ChatModelDetail.tsx:**
- Props: `{ model, onBack, onNavigate }`.
- Fetches `api.chat.getGGUFFiles(model.id)` on mount. Optionally fetches README via existing `api.getModelReadme(model.id)`.
- Renders: back button, model name, README (ModelCardReadme), GGUF file picker table (filename, size, RAM estimate, status badge, download button). Status badge colors: green=recommended, blue=fits, yellow=tight, red=too_large, purple=downloaded.
- Download button calls `api.chat.download(model.id, filename)`. Poll `/api/downloads` for progress (same pattern as DiscoverGrid).
- "Open in Chat →" button visible when any file has status `"downloaded"`. Calls `onNavigate("chat", {loadModel: downloaded_filename})`.
- Escape key calls `onBack()`.

**Steps:**

- [ ] **Step 1:** Create `ChatModelGrid.tsx` with search, debounce, discover fetch, card rendering with compatibility dots, loading/error/empty states, size filter pills.

- [ ] **Step 2:** Create `ChatModelDetail.tsx` with back button, README via ModelCardReadme, GGUF file picker table, download integration, "Open in Chat →" button, escape key handler.

- [ ] **Step 3:** Create `ChatModelsTab.tsx` that composes the above — local models list, search bar, grid/detail swap.

- [ ] **Step 4:** Add CSS to `src/styles.css` — `.chat-models__*` classes for tab content, grid cards, detail view, file picker table, status badges, compatibility dots. Follow existing dark theme variables.

- [ ] **Step 5:** Test manually: start backend (`flopsy-backend`), start frontend (`npm run dev`), navigate to Models → Chat Models. Verify: trending models load on empty search, search works, card click opens detail, file picker shows status tags, download button works.

- [ ] **Step 6:** Commit: `feat(chat): add ChatModelsTab, ChatModelGrid, ChatModelDetail components`

---

### Task 7: Frontend — ChatView dropdown upgrade + navigation
**Model: Sonnet**
**Files:**
- Modify: `src/components/ChatView.tsx`

**Context the agent needs:**
- Current ChatView at `src/components/ChatView.tsx` — read fully. Has no props currently.
- Dropdown is a `<select>` at line ~169-185. Options are `availableModels.map(m => ...)`.
- Empty states at lines ~210-231 (three states: no binary, no models, has models but none selected).
- `handleLoadModel` callback at line ~77.
- `formatSize` helper at line ~140.

**Steps:**

- [ ] **Step 1:** Add props: `{ onNavigate?: (section: string, params?: Record<string, unknown>) => void; loadModel?: string }`.

- [ ] **Step 2:** Update dropdown `<option>` display: change from `{m.filename} ({formatSize(m.size_bytes)})` to `{m.filename.replace('.gguf', '')} ({formatSize(m.size_bytes)})`.

- [ ] **Step 3:** Add `__browse__` sentinel option after model options: `<option value="__browse__">Browse models →</option>`. In onChange handler: if `value === "__browse__"`, call `onNavigate?.("models", {tab: "chat-models"})` and reset select to previous `selectedModel` value, return early.

- [ ] **Step 4:** Update empty state (no models downloaded, line ~216-224): add "Browse models" button that calls `onNavigate?.("models", {tab: "chat-models"})`.

- [ ] **Step 5:** Add `loadModel` effect: `useEffect` that triggers `handleLoadModel(loadModel)` when `loadModel` prop is truthy and model list is loaded. Include `loadModel` in dep array. Guard against re-triggering with a ref.

- [ ] **Step 6:** Run TypeScript check: `npx tsc --noEmit`. Fix any type errors.

- [ ] **Step 7:** Commit: `feat(chat): upgrade ChatView dropdown with navigation and auto-load`

---

### Task 8: Integration test + polish
**Model: Opus**
**Files:**
- All created/modified files

Full flow smoke test. Build app, test golden paths, fix issues.

**Steps:**

- [ ] **Step 1:** Run full backend tests: `cd backend && .venv/bin/pytest -v`. Fix any failures.

- [ ] **Step 2:** Run TypeScript check: `npx tsc --noEmit`. Fix any errors.

- [ ] **Step 3:** Build and launch app: `./build-and-run.sh`. Use Tauri MCP to smoke test:
  - Navigate to Models → Chat Models tab. Verify trending models load.
  - Search for "gemma". Verify results appear with compatibility dots.
  - Click a model card. Verify detail view with file picker.
  - Verify "recommended" tag on Q4_K_M file.
  - Download a GGUF if not already downloaded. Verify QueuePanel shows progress.
  - Verify "Open in Chat →" appears after download.
  - Click "Open in Chat →". Verify Chat tab opens and model starts loading.
  - In Chat, verify dropdown shows clean names (no .gguf extension).
  - Verify "Browse models →" option in dropdown navigates back to Models screen.
  - Verify empty state "Browse models" button works.
  - Delete a model from local models list. Verify confirmation + removal.

- [ ] **Step 4:** Fix any UI issues found during smoke test.

- [ ] **Step 5:** Commit: `fix(chat): integration test polish for GGUF model management`

---

## Task-Model Assignment Summary

| Task | Model | Rationale |
|------|-------|-----------|
| 1. Backend new endpoints | **Sonnet** | Straightforward REST endpoints, clear spec, no complex integration |
| 2. Backend download upgrade | **Opus** | Complex: custom tqdm, cancel mechanism, concurrency, integration with existing download system |
| 3. TS interfaces + API | **Haiku** | Mechanical — copy interfaces from spec, add request methods |
| 4. App.tsx navigation | **Haiku** | Small scope — add state + helper + prop passing |
| 5. ModelsScreen tab | **Sonnet** | Moderate — follows existing tab pattern, needs to read existing code |
| 6. Three new components | **Opus** | Largest frontend task — three components, search/grid/detail/download, CSS |
| 7. ChatView upgrade | **Sonnet** | Moderate — modify existing component, sentinel option, auto-load effect |
| 8. Integration test | **Opus** | Needs judgment — full-flow testing, debugging, polish |

## Dependency Order

```
Task 1 (backend endpoints) ──┐
Task 2 (backend download)  ──┤── can run in parallel
Task 3 (TS interfaces)     ──┘
         │
Task 4 (App.tsx nav) ← depends on Task 3 (types)
         │
Task 5 (ModelsScreen tab) ← depends on Task 4
         │
Task 6 (3 components) ← depends on Tasks 1,2,3,5
         │
Task 7 (ChatView upgrade) ← depends on Tasks 3,4
         │
Task 8 (integration) ← depends on all above
```

Tasks 1, 2, 3 can run in parallel (no file conflicts). Tasks 4-7 are sequential. Task 8 is last.

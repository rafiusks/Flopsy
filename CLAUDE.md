# Flopsy

Desktop app for local AI image generation. Tauri 2.0 (Rust) shell + React/TypeScript frontend + Python FastAPI backend.

## Commands

### Frontend
```bash
npm install              # Install frontend deps
npm run dev              # Vite dev server on :1420
npm run build            # TypeScript check + Vite build
npm run tauri dev        # Full Tauri dev (Vite HMR + auto-spawned backend)
./build-and-run.sh       # Self-contained debug build (tauri build --debug + launch)
```

### Backend
```bash
cd backend
/opt/homebrew/opt/python@3.12/libexec/bin/python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,perf]"       # Dev + perf optimizations (DeepCache, ToMe, peft)
pip install -e ".[upscale]"        # Optional: Real-ESRGAN + SwinIR upscaling + GFPGAN face restore
pip install -e ".[coreml]"         # Optional: Core ML backend (macOS only)
pip install --no-deps "git+https://github.com/apple/ml-stable-diffusion.git"  # Optional: Core ML pipeline
flopsy-backend           # Start FastAPI server on :18423
```

### Testing & Linting
```bash
cd backend && ruff check .       # Python lint
cd backend && pytest             # Python tests
```

### Benchmarking
```bash
cd backend
python -m flopsy.benchmark --model Lykon/dreamshaper-8 --runs 3    # Single model
python -m flopsy.benchmark --all                                    # Full matrix
```

## Architecture

Three-process stack communicating over HTTP:
- **src-tauri/** — Rust/Tauri 2.0 shell. Window management, Python sidecar lifecycle. Entry: `src/lib.rs`
- **src/** — React 19 + TypeScript frontend. Path alias `@/` → `src/`. Vite build.
- **backend/flopsy/** — Python FastAPI server. Hardware detection, model registry, triple-backend inference engine (MLX + Core ML + Diffusers).

Backend API base: `http://127.0.0.1:18423`
WebSocket job queue: `ws://127.0.0.1:18423/ws/queue`
WebSocket log stream: `ws://127.0.0.1:18423/ws/logs` (read-only, backfill on connect)
Legacy WebSocket: `ws://127.0.0.1:18423/ws/generate` (bridges to queue internally)
WebSocket chat stream: `ws://127.0.0.1:18423/ws/chat` (SSE proxy to llama-server)
llama-server sidecar: `http://127.0.0.1:18424` (router mode, managed by Python backend, lazy-started on first chat use)

## Key Files

- `src/lib/api.ts` — Frontend API client (all backend communication)
- `src/hooks/useBackend.ts` — React hooks: useBackendStatus, useHardware, useModels
- `src/lib/formatting.ts` — Shared formatting utilities (truncate, modelBaseName, formatMB, acceleratorLabel, acceleratorColor, acceleratorEmoji, compatibilityColor)
- `src/lib/storage.ts` — Typed localStorage helpers (`loadJSON<T>`, `saveJSON`) with swallowed errors
- `src/components/Gallery.tsx` — Gallery container: selectedId state swap between MasonryGrid and GalleryDetail, scroll position preservation
- `src/components/MasonryGrid.tsx` — JS-computed masonry layout (shortest-column placement, ResizeObserver, responsive 2/3/4 columns)
- `src/components/GalleryCard.tsx` — Single masonry card with hover overlay (prompt + params)
- `src/components/GalleryDetail.tsx` — Page takeover detail view: full-size image, metadata panel, post-processing (upscale/faces/enhance), keyboard nav
- `backend/flopsy/hardware.py` — GPU/VRAM detection logic
- `backend/flopsy/engine.py` — Dispatch orchestrator: picks backend, resolution clamping, gallery saving
- `backend/flopsy/backend_mlx.py` — MLX/mflux backend for FLUX and Z-Image models on Apple Silicon
- `backend/flopsy/backend_diffusers.py` — Diffusers backend with MPS/CUDA optimizations
- `backend/flopsy/job_queue.py` — Job queue: QueueManager, worker loop, WebSocket broadcasting
- `backend/flopsy/job_store.py` — SQLite persistence for job history and crash recovery
- `backend/flopsy/server.py` — FastAPI routes + WebSocket handler, entry point (`flopsy-backend` CLI)
- `backend/flopsy/sources.py` — Model sources (HF/Civitai), download manager, featured models registry
- `backend/flopsy/backend_coreml.py` — Core ML backend for SD/SDXL on Apple Silicon (~25% faster than MPS)
- `backend/flopsy/coreml_convert.py` — Diffusers → Core ML conversion utility
- `backend/flopsy/benchmark.py` — Inference benchmark harness (CLI + API)
- `backend/flopsy/upscaler.py` — Real-ESRGAN + SwinIR super-resolution upscaling with tile mode
- `backend/flopsy/face_restore.py` — GFPGAN face restoration with MPS fallback
- `backend/flopsy/utils.py` — Shared utilities (get_torch_device, download_file, expand_prompt_variables for `$name` → `{val|val}` rewriting, expand_prompt_wildcards for A1111-style `{a|b|c}` syntax)
- `backend/flopsy/log_stream.py` — WebSocket log stream: captures Python log records, ring buffer (200 lines), broadcasts to /ws/logs clients
- `src/hooks/useJobQueue.ts` — Job queue WebSocket hook (submit, cancel, progress)
- `src/hooks/useBackendLogs.ts` — Log stream WebSocket hook (backfill + live, 500 line cap)
- `src/components/BackendConsole.tsx` — Console tab: real-time backend log viewer with module/level filter pills, auto-scroll
- `src/components/QueuePanel.tsx` — Floating queue status panel with progress and cancel
- `src/components/Icon.tsx` — Inline SVG icon component with path data lookup
- `src/components/IconRail.tsx` — Expandable vertical nav sidebar (collapsed icons / expanded labels)
- `src/components/TopBar.tsx` — Window chrome: drag region, sidebar toggle, centered title
- `src/components/ModelDropdown.tsx` — Custom ARIA combobox for model selection (keyboard nav, click-outside)
- `src/components/GenerateView.tsx` — Prompt form, canvas with live generation progress/preview, example prompts
- `src/components/SettingsPanel.tsx` — Model selector (dropdown + eject), aspect ratio, size multiplier, steps/CFG/seed
- `src-tauri/tauri.conf.json` — Tauri config, overlay title bar, traffic light positioning
- `backend/flopsy/library.py` — LibraryManager (JSON-backed variables + saved prompts), `atomic_write_json` helper with parent-dir fsync, variable CRUD, saved prompt CRUD, `rename_variable` with cascade (rewrites `$refs` in saved prompts), `import_library` with replace/merge modes
- `src/components/Library.tsx` — Library tab shell with Variables / Saved Prompts sub-tabs, Export/Import buttons (Tauri dialog + fs), empty states
- `src/components/VariableEditor.tsx` — Two-column variable list + editor with inline validation and focus-on-Cancel delete confirmation
- `src/components/SavedPromptEditor.tsx` — Two-column saved prompt list + detail view with copy-to-clipboard, load-into-generate, settings pills, delete confirmation
- `src/components/PromptAutocomplete.tsx` — Generic WAI-ARIA combobox dropdown (reused across stages), caret-anchored positioning
- `src/lib/caret-position.ts` — Vendored mirrored-div caret-to-pixel algorithm (historical `textarea-caret-position` npm package is unmaintained)
- `src/hooks/useLibrary.ts` — Library client hook with React 19 `useOptimistic` + `useTransition` (no auto-rollback; error path toasts + refetch)
- `src/lib/parsePins.ts` — Extracts inline `$name=value` pin syntax from prompt templates, returns cleaned prompt + pins map for backend
- `backend/flopsy/llm_server.py` — LLMServer class: llama-server subprocess lifecycle, health polling, model load/unload proxy, shared aiohttp session
- `src/components/ChatView.tsx` — Chat tab: model picker, message list, streaming display, three empty states (no binary, no models, no model loaded)
- `src/components/ChatMarkdown.tsx` — Lazy-loaded react-markdown + rehype-sanitize for LLM output (separate from ModelCardReadme — no img/link allowlist)
- `src/hooks/useChat.ts` — Chat WebSocket hook (token streaming, cancel, tok/s)

## Backend Management

The Tauri shell auto-spawns the Python backend on startup (`src-tauri/src/lib.rs`) and kills it on exit. The backend path is baked in via `CARGO_MANIFEST_DIR` in debug builds; release builds must set `FLOPSY_BACKEND` explicitly.

```bash
# Manual restart — only needed when running the backend in isolation (no Tauri shell)
lsof -ti:18423 | xargs kill -9; sleep 1; backend/.venv/bin/flopsy-backend
```

## Smoke Testing (Tauri MCP)

Flopsy uses `tauri-plugin-mcp-bridge` for automated UI smoke testing via MCP tools. This is the default way to test UI features — no manual testing or handoff needed.

Setup: Rust plugin (`tauri-plugin-mcp-bridge` in Cargo.toml, gated behind the `dev-mcp` cargo feature) communicates via Tauri's IPC channel — no socket, no webview JS injection, no host-OS focus required. The MCP server bridge is `@hypothesi/tauri-mcp-server` (npx'd from `.mcp.json`).

How to use: build with `./build-and-run.sh` (passes `--features dev-mcp`), then use `mcp__tauri-mcp__*` tools — `query_page` (mode=map for element refs, state for URL/viewport, find_element for click targets), `click` (by ref or text selector), `type_text`, `take_screenshot`. Start with `query_page(mode='app_info')` to discover the app, then `take_screenshot` to see current state. Tools work whether or not the Flopsy window has OS focus.

Gotchas:
- The MCP bridge is gated behind a cargo feature, NOT `#[cfg(debug_assertions)]`. Build with `--features dev-mcp` (already wired into `build-and-run.sh`). Without the feature, the plugin isn't compiled in at all, so the capability resolver won't see `mcp-bridge:default` and the build won't fail
- `build.rs` writes `capabilities/dev-mcp.json` when `CARGO_FEATURE_DEV_MCP` is set, removes it otherwise. Don't add `mcp-bridge:default` to `capabilities/default.json` — Tauri's compile-time capability resolver hard-fails on unknown permission prefixes when the plugin isn't a dependency
- `tauri.conf.json` has `withGlobalTauri: true` so the bridge plugin's init script can access `window.__TAURI__` IPC. This applies to all builds (Tauri has no per-profile config override) — the production-build security trade-off is acceptable because rehype-sanitize already blocks script injection from untrusted README content
- CSP `script-src 'self'` is still in place (does NOT include `'unsafe-eval'`). Anything that previously needed `execute_js` (e.g. injecting a completion toast) won't work — use the bridge plugin's native tools instead
- Backend must be running separately — the MCP plugin doesn't manage it. The Tauri shell auto-spawns it on debug builds via `spawn_backend()` in lib.rs
- After rebuilding the app, reconnect the MCP server via `/mcp`
- Smoke test scripts live in `docs/smoke-tests/`
- Signal completion via macOS notification: `osascript -e 'display notification "All tests passed" with title "Flopsy Smoke Tests" sound name "Glass"'`. (The previous in-app toast pattern relied on `execute_js` and is no longer usable under the strict CSP.)

## API Contract

TypeScript interfaces in `api.ts` must match Pydantic models in `server.py` exactly.
Common mismatch: adding a field to the Python response but forgetting the TS interface.
The `api-contract-checker` agent can verify this.

## Code Style

- TypeScript strict mode: `noUnusedLocals`, `noUnusedParameters`, `noFallthroughCasesInSwitch`
- Python: ruff for linting
- Frontend uses `@/` import alias for `src/`

## Gotchas

### General
- Backend must be running for most UI features to work — start it first or use `npm run tauri dev` which manages the sidecar
- PyTorch install varies by GPU: CUDA index URL for NVIDIA, standard pip for Apple Silicon MPS
- Python venv lives at `backend/.venv` — always activate before running backend commands
- Tauri uses overlay title bar (`titleBarStyle: "Overlay"`) — sidebar toggle in TopBar clears traffic lights via `trafficLightPosition` in tauri.conf.json
- `@tauri-apps/plugin-os` required for macOS detection (platform check adds `app--macos` body class)
- Plain `cargo build` in `src-tauri/` produces a binary that still expects Vite at `:1420` — Tauri only picks `frontendDist` when built via `tauri build`. For a self-contained debug binary use `./build-and-run.sh` (wraps `tauri build --debug --no-bundle`).

### Inference
- All GPU work runs through a single-thread `ThreadPoolExecutor` owned by `QueueManager` — never call blocking PyTorch code directly in async routes
- Jobs are queued via `asyncio.PriorityQueue`, processed sequentially by a single worker coroutine, persisted to SQLite (`~/.flopsy/queue.db`)
- REST endpoints for upscale/face-restore/enhance submit to the queue internally and await completion
- Safety checker is disabled (`safety_checker=None`) — many fine-tunes don't include it and it wastes 600MB VRAM
- FLUX and Z Image Turbo need different generation args (no negative_prompt, guidance_scale=0 for distilled models)

### Triple Backend (MLX → Core ML → Diffusers)
- engine.py dispatches: FLUX/Z-Image → MLX (mflux), SD/SDXL with Core ML cache → Core ML, everything else → Diffusers
- MLX models use HF Hub cache (`~/.cache/huggingface/`), NOT flopsy's `~/.flopsy/models/`
- Core ML models cached at `~/.flopsy/models/coreml/`. Pre-converted from Apple's HF repos or local conversion via `coreml_convert.py`
- `import torch` is lazy in backend_diffusers.py — don't move to module level (adds 3-5s startup)
- Resolution limits enforced per pipeline type in engine.py `RESOLUTION_LIMITS` — SD max 768, SDXL/FLUX/Z-Image max 1536

### Performance Optimizations (DeepCache + ToMe + LCM)
- DeepCache (cross-step feature reuse) + ToMe (token merging) applied by default on Diffusers load for SD/SDXL only — skipped for DiT architectures (FLUX, Z-Image)
- LCM-LoRA: toggle via `POST/DELETE /api/model/lcm`, works on SD 1.5 and SDXL only. Requires `peft` package.
- Fast-gen models (Turbo/Lightning/Z-Image-Turbo): `fast_gen=True` in sources.py forces guidance_scale=0, drops negative prompt, clamps steps (8 for SDXL, 9 for Z-Image)
- Perf presets: "quality", "balanced" (default), "speed", "maximum" — see `PERF_PRESETS` in engine.py
- DeepCache/ToMe don't work on Core ML (uses its own UNet). LCM also requires Diffusers.
- Python 3.12 required (coremltools + ml-stable-diffusion incompatible with 3.13)

### Core ML
- `backend_coreml.py` uses Apple's `ml-stable-diffusion` (unmaintained — requires monkey-patch for CLIPFeatureExtractor → CLIPImageProcessor)
- `get_coreml_pipe()` expects `compute_unit` as string ("CPU_AND_GPU"), not `ct.ComputeUnit` enum
- Pre-converted models available: `apple/coreml-stable-diffusion-v1-5`, `apple/coreml-stable-diffusion-xl-base`
- Apple's repo uses verbose filenames (`Stable_Diffusion_version_..._unet.mlpackage`), not `Unet.mlpackage`
- Core ML ~25% faster than Diffusers/MPS on raw inference, but can't stack with DeepCache/ToMe/LCM

### MPS (Apple Silicon) Memory
- Do NOT use SDPA (`AttnProcessor2_0`) on MPS — replaces attention slicing, causes 16GB Metal buffer crash at 1024x1024
- Attention upcasting (`upcast_attention` + `upcast_softmax`) to fp32 required to avoid black images (NaN in fp16 on MPS)
- MPS warmup pass runs at model load time (1-step 256x256 latent-only) to trigger Metal shader compilation
- Black image auto-retry: if mean pixel value < 1.0 after generation, retries with seed+1
- VAE tiling always enabled on MPS — prevents Metal allocation crash during VAE decode
- `PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.0` must NOT be set — causes 16GB Metal pre-allocation crash on <32GB Macs

### Upscaler & Face Restore
- Upscaler models cached at `~/.flopsy/models/upscalers/`, face models at `~/.flopsy/models/face_restore/`
- Real-ESRGAN uses FP32 on MPS (FP16 causes NaN artifacts), FP16 on CUDA
- SwinIR needs tile mode (400px default) to avoid Metal OOM with large images
- SwinIR is ~5-6x slower than Real-ESRGAN on MPS (~28s vs ~5s for 512x768 at 4x). Better texture quality but only worth it for photorealistic content
- MPS warm-up run required (64x64 dummy) to avoid 2-3x slower first inference
- GFPGAN needs `PYTORCH_ENABLE_MPS_FALLBACK=1` (set at module level in face_restore.py)
- Face detection model (`detection_Resnet50_Final.pth`, 110MB) auto-downloaded by facexlib on first use
- Upscaler/face-restorer always unloaded before generation (psutil can't see Metal allocations on unified memory)
- 8x upscale supported (two passes through native 4x model)
- Output cap: 8192px per dimension
- Enhance pipeline: face-restore runs FIRST at native res, THEN upscale (not reverse)
- `bg_upsampler` set at enhance-time, NOT load-time, to avoid stale references
- API endpoints accept `gallery_id` (not file paths) for security
- `basicsr`/`realesrgan`/`gfpgan` import `torchvision.transforms.functional_tensor` (removed in torchvision 0.18+). Monkey-patched via `sys.modules` at top of `upscaler.py` and `face_restore.py` -- must run before any basicsr import

### Memory Management
- `torch.mps.empty_cache()` called after every generation in `backend_diffusers.py` — without this, Metal retains intermediate tensors and subsequent generations slow dramatically
- `gc.collect()` runs after generation in both `backend_diffusers.py` and `engine.py` to free PIL images and base64 buffers
- `preview_b64` cleared from job objects after completion in `job_queue.py` to prevent accumulation

### Aspect Ratio System (Frontend)
- Ratios defined in landscape-first normal form (w >= h); portrait via orientation toggle
- `computeDimensions()` in SettingsPanel.tsx uses area-preserving formula: base^2 = target pixel count
- Frontend does NOT clamp dimensions — backend `RESOLUTION_LIMITS` in engine.py handles clamping
- Size multiplier (0.75x-2x) scales the base before computing
- Advanced settings (Manual Size, Steps, Prompt Strength, Seed) collapsed behind toggle by default
- `orientationFromDims(w, h)` exported from SettingsPanel.tsx — used by App.tsx for recommended-defaults and remix paths

### UI State Persistence (localStorage)
- Generation settings persist **per-model** under `flopsy:settings:<modelId>` — each model remembers its own tweaks across sessions
- Model-change effect in App.tsx loads persisted state or falls back to `buildRecommendedSettings(model)` (pulls model.default_* fields)
- `updateSettings()` in App.tsx is the only write path from the UI — it setState + saveJSON together, so SettingsPanel passes it as `onSettingsChange`
- "Reset to recommended" button (bottom of SettingsPanel) calls `handleResetSettings` which snaps back to model defaults and persists
- Prompt state (`flopsy:prompt`, `flopsy:negative-prompt`, `flopsy:show-negative`) persists globally, not per-model — survives section switches and app restarts
- Other localStorage keys: `flopsy:sidebar-expanded`, `flopsy:onboarding-done`
- Remix from gallery pre-writes `flopsy:settings:<model.id>` **before** calling `setSelectedModel` so the sync effect picks up the remix instead of the previously-saved settings

### Downloads & Models
- Downloaded models live at `~/.flopsy/models/`, gallery at `~/.flopsy/gallery/`, preview cache at `~/.flopsy/cache/previews/`
- `is_downloaded()` checks for actual model files (model_index.json, *.safetensors), not just directory existence
- When downloading HF models, must pass `variant="fp16"` to `from_pretrained` if fp16 weight files were downloaded
- File download filter must not exclude `.txt` files (tokenizer needs `merges.txt`)
- Featured models with non-standard repo layouts need `precomputed_variants` in sources.py

### Prompt Library
- Backing store: `~/.flopsy/library.json` (human-readable, shareable). Broken files are renamed to `library.json.broken-{timestamp}` on load failure — never overwritten — and the backend starts with an empty in-memory library plus a loud warning log
- Atomic writes via `atomic_write_json` in `library.py`: write temp → fsync fd → `os.replace` → fsync parent dir. The parent-dir fsync is the piece naive implementations skip
- `LibraryManager` lives on `app.state.library`, initialized in `lifespan`, injected into routes via the `get_library` dependency. Older code uses module-level globals (`engine`, `hw_profile`); new features should prefer `app.state` + `Depends`
- Expansion pipeline in `engine.generate_image` is strict: `$variables` → `{a|b|c}` wildcards → backend dispatch. `expand_prompt_variables` takes a plain `dict[str, list[str]]` from `library.snapshot()`, not the manager itself — keeps the function pure. Short-circuits unless `$` is in at least one prompt
- Unknown `$variable_name` passes through literally (logged as warning). A typo must not break generation
- Variable name regex is ASCII-only: `^[a-z][a-z0-9_]*$`, max 32 chars. Values are unconstrained Unicode
- Autocomplete on `$` uses `caret-position.ts` which only works for `<textarea>`, not `<input>`. The negative-prompt field is an `<input>` so it has NO autocomplete wiring — don't add `updateAutocomplete` calls there expecting them to work
- Backend tests using FastAPI `TestClient` must use `with TestClient(app) as client:` to trigger `lifespan`, or override `get_library` via `app.dependency_overrides` to bypass
- `useLibrary` mutations must run inside a `startTransition` (or React 19 Action). `useOptimistic` does NOT auto-rollback on error — the hook's catch block toasts and calls `refetch()` to resync
- `rename_variable(old, new, cascade=True)` rewrites `$old` → `$new` in all saved prompt texts (word-boundary aware). Without cascade, references become orphaned — the UI should warn
- Save preset flow: GenerateView passes (title, prompt, negativePrompt) up to App.tsx, which adds model_id + current settings and POSTs to `/api/library/prompts`. Settings include width/height/steps/guidance_scale/seed
- Load preset flow: App.tsx seeds localStorage with preset settings, sets selectedModel + remixEntry, switches to Generate tab — the existing model-change sync effect picks up the seeded settings
- Saved prompt routes mirror the variable pattern: `GET/POST /api/library/prompts`, `PATCH/DELETE /api/library/prompts/{sp_id}`
- Pinning syntax `$name=value` overrides random variable picks for one generation. Parsed by `parsePins()` on the frontend before submission — backend receives clean `$name` prompt + separate `pins` dict. `expand_prompt_variables` in utils.py already supports the `pins` parameter
- Autocomplete has two modes: `$partial` triggers variable name completion, `$name=partial` triggers pin value completion (shows the variable's values). Both share `PromptAutocomplete` — only the items list and replacement logic differ
- Rename route: `POST /api/library/variables/{var_id}/rename` calls `library.rename_variable()` with cascade. `get_variable(var_id)` resolves id→name without loading the full list
- Import/Export: `GET /api/library/export` returns full library JSON; `POST /api/library/import` accepts `{mode: "replace"|"merge", data: LibraryFile}`. Merge deduplicates by variable name (renames collisions with `_2` suffix) and prompt ID (skips duplicates). Frontend uses `@tauri-apps/plugin-dialog` (file picker) + `@tauri-apps/plugin-fs` (read/write) — both registered in `src-tauri/src/lib.rs` and `capabilities/default.json`

### LLM Chat (llama-server)
- llama-server runs in router mode (started once, models load/unload via API). Port 18424, one above Python backend
- Model IDs in llama-server API = GGUF filename minus `.gguf` extension. `load_model("foo.Q4_K_M.gguf")` sends `{"model": "foo.Q4_K_M"}`
- GGUF files stored at `~/.flopsy/models/gguf/`, auto-discovered by llama-server's `--models-dir`
- GPU sharing: QueueManager calls `llm_server.unload_model()` before every image gen job. Chat model does NOT auto-reload after — user re-triggers
- LLMServer uses a shared `aiohttp.ClientSession` (created in `start()`, closed in `stop()`). Don't create per-request sessions
- `api_key` generated via `secrets.token_urlsafe(32)` in memory only. Access via `llm.auth_headers()` (public method)
- Status endpoint queries llama-server `/models` for actual loaded state, not client-side `_loaded_model` tracking
- `list_repo_tree` (HF API for GGUF listing) is blocking — must run in `run_in_executor`

### Models Screen
- Models screen lives in `src/components/ModelsScreen.tsx` — replaces the old `ModelBrowser`. Tab + view state is owned locally; persisted under `flopsy:models-tab` and `flopsy:discover-filters`
- `/api/sources/discover` caches the merged Featured+HF+Civitai list for 1h. Cache key is `()` because all filters run client-side; if you add a backend filter you MUST include its args in the key
- `/api/models/readme` and `/api/models/examples` cache responses to `~/.flopsy/cache/{readmes,example_urls}/` for 7 days. Failures return `null`/`[]` silently — frontend hides the section. Cache filenames include both `safe_model_name(id)` (`org--repo`, same encoding as `~/.flopsy/cache/previews/`) AND a `__{source}` suffix so the same id under HF and Civitai never collides
- `_fetch_text_capped` in server.py wraps README/Civitai HTTP fetches with timeout, semaphore, and 1MB size cap. Any new external text fetch that hits HF or Civitai should reuse it instead of opening a raw `aiohttp.ClientSession()`
- Tauri CSP in `src-tauri/tauri.conf.json` explicitly allows `https://huggingface.co`, `https://cdn-lfs.huggingface.co`, `https://civitai.com`, `https://image.civitai.com` under `img-src`. Adding a new image source means updating the CSP
- `ModelCardReadme` is `React.lazy()`-loaded so `react-markdown` + `rehype-sanitize` ship only when a card opens. The wrapper exists because `React.lazy` requires a default export — sanitization schema is encapsulated there so callers can't bypass it
- `library_state.json` at `~/.flopsy/library_state.json` tracks per-model `last_used` timestamps. Touched at the route layer in `/api/model/load` (NOT inside `engine.load_model`) so engine logic stays testable without filesystem state
- `LocalModelInfo.is_loaded` comparison normalizes `engine.current_model_id` via `download_mgr._safe_name()` because the engine stores HF repo ids (`org/repo`) but local dirs use safe names (`org--repo`)

## Search scope

Never read files under docs/superpowers/, docs/smoke-tests/, or root-level review-*.md and IDEADUMP.md unless the user explicitly asks about that topic. These are historical artifacts that pollute context.

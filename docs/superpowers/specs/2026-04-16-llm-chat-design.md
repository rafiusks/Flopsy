# LLM Chat via llama.cpp — Design Spec

**Date:** 2026-04-16
**Goal:** Add local LLM chat to Flopsy using llama.cpp server as inference backend.
**Vision:** Multimodal vision chat (discuss/refine generated images). MVP = basic text chat proving the plumbing.

## Decisions

- Runtime: llama.cpp server in **router mode** (separate process, OpenAI-compatible HTTP API, dynamic model load/unload)
- Models: any GGUF from HuggingFace, reuse existing HF download infrastructure
- UI: new "Chat" tab in IconRail, same level as Generate/Gallery/Models
- Lifecycle: lazy start on first chat use, persist until app exit. Models load/unload dynamically without server restart
- Architecture: Python-managed — FastAPI backend proxies to llama.cpp server
- Conversation history: frontend-managed for MVP, no backend persistence

## Architecture Overview

```
Frontend (React)
    │
    ├── HTTP  → Python backend :18423 → /api/chat/* routes
    └── WS    → Python backend :18423 → /ws/chat
                    │
                    └── HTTP proxy → llama.cpp server :18424 (router mode, OpenAI-compatible)
                        ├── /v1/chat/completions (streaming SSE)
                        ├── /models (list + status)
                        ├── /models/load, /models/unload
                        └── /health
```

Frontend talks only to Python backend. Python manages llama.cpp server as subprocess and proxies chat requests. Single API surface. llama-server runs in router mode — models load/unload via API, no process restart.

## Section 1: llama.cpp Server Management

New module: `backend/flopsy/llm_server.py`

### LLMServer class

- Manages `llama-server` subprocess in **router mode** (no `--model` flag)
- `start(port=18424)` — spawn with `--models-dir ~/.flopsy/models/gguf/`, `--port`, `--host 127.0.0.1`, `-ngl 99` (full GPU offload), `--parallel 1` (single user — no context splitting), `-c 4096` (default context window — ~1GB KV cache for 7B, conservative for 16GB Macs), `--api-key <random>` (defense-in-depth via `secrets.token_urlsafe(32)`, stored in `app.state` only, never disk), `--models-max 1` (single model at a time — GPU memory safety)
- `stop()` — kill process, cleanup
- `is_running()` — health check via `GET /health`
- `status()` — returns server running state, loaded models, port, PID
- `load_model(filename)` — proxy to `POST /models/load`
- `unload_model(filename)` — proxy to `POST /models/unload`

### Binary resolution

- MVP: use `shutil.which("llama-server")` (checks full PATH including `~/.local/bin`, `/usr/local/bin`), fall back to Homebrew (`/opt/homebrew/bin/llama-server`), then `FLOPSY_LLAMA_SERVER` env var
- On startup (Python lifespan), check for binary presence. If missing, set `app.state.llm_available = False` — Chat tab shows install guidance: "Install llama.cpp via `brew install llama.cpp` or set FLOPSY_LLAMA_SERVER"
- Future: bundled binary per platform (aarch64-apple-darwin suffix for Tauri sidecar)

### Port

`:18424` (one above Python backend). API key via `secrets.token_urlsafe(32)`, stored in `app.state.llm_api_key` (memory only), passed in all proxy requests via `Authorization: Bearer` header.

### Lifecycle

- Created in `server.py` lifespan, stored on `app.state.llm_server`
- Not started until first chat model load (lazy)
- Once started, persists until app exit — models load/unload dynamically via router mode API
- Killed in lifespan shutdown alongside queue cleanup
- `atexit` handler as safety net

### Subprocess monitoring

- Capture llama-server stdout/stderr via `asyncio.subprocess` pipes
- Feed output lines into Flopsy's `log_stream` system (appears in Backend Console under `[llama]` module)
- Detect crash via process exit code — surface in UI as "Chat server stopped unexpectedly"
- No polling — use `asyncio.create_task(proc.wait())` for non-blocking exit detection

### Model path

GGUF files stored in `~/.flopsy/models/gguf/`. Directory created in Python lifespan if it doesn't exist (same pattern as other model dirs). llama-server's `--models-dir` auto-discovers all `.gguf` files in this directory.

### Server flags summary

```bash
llama-server \
  --models-dir ~/.flopsy/models/gguf/ \
  --host 127.0.0.1 \
  --port 18424 \
  --parallel 1 \
  -ngl 99 \
  -c 4096 \
  --api-key <generated> \
  --models-max 1 \
  --no-models-autoload
```

`--no-models-autoload` prevents loading on first chat request — Python backend controls when models load via explicit `/models/load` calls.

**Note:** `--parallel 1` + `-c 4096` gives the single slot the full 4K context. This is the conversation length limit — roughly 3K words of history before truncation. Sufficient for casual chat; can increase for users with more RAM.

## Section 2: Chat API Routes

Routes in `server.py` (or split to `chat_routes.py` if it grows).

### Endpoints

**`GET /api/chat/status`** — Chat subsystem status
- Returns: `{available: bool, server_running: bool, loaded_model: string|null, health: "ok"|"loading"|"error"}`
- `health` reflects server health; `loaded_model: null` means server is running but no model loaded (health can still be "ok")
- Proxies to llama-server `/health` + `/models` when server is running
- Error format (all REST endpoints): `{error: string, detail?: string}` — consistent with existing Flopsy API

**`POST /api/chat/models/load`** — Load a GGUF model
- Body: `{filename: "llama-3.2-3b.Q4_K_M.gguf"}`
- If llm_server not running → start it first (may take 1-2s)
- Proxies to llama-server `POST /models/load` with `{model: filename}`
- Returns immediately: `{status: "loading", model: filename}` (accepted)
- Frontend polls `GET /api/chat/status` at 1s interval until `health: "ok"` (typically 5-15s for 7B)

**`POST /api/chat/models/unload`** — Unload current model, free GPU
- Proxies to llama-server `POST /models/unload`

**`GET /api/chat/models`** — List available + loaded models
- If llama-server running: proxy to `GET /models` — returns models with status (loaded/unloaded)
- If llama-server not running: scan `~/.flopsy/models/gguf/` directly for `.gguf` files with sizes (filesystem fallback)
- Sanitize model filenames before returning to frontend (prevent XSS via crafted filenames)

**`WebSocket /ws/chat`** — Streaming chat
- Client sends: `{messages: [{role, content}], model?, temperature?, max_tokens?}`
- Python proxies to llama-server `POST /v1/chat/completions` with `stream: true` (SSE)
- Relays SSE chunks as WebSocket frames (Flopsy-specific format for simplicity):
  ```json
  {"event": "token", "content": "..."}
  {"event": "done", "usage": {"prompt_tokens": N, "completion_tokens": N}, "timings": {"tokens_per_second": N}}
  {"event": "error", "message": "..."}
  ```
- SSE→WS proxy uses `aiohttp.ClientSession` (already a backend dependency via `_fetch_text_capped`) for streaming POST to llama-server's `/v1/chat/completions`
- If model not loaded (503 from llama-server) → return `{event: "error", message: "Model not loaded"}`

### Why WebSocket over SSE

Consistent with existing patterns (`/ws/queue`, `/ws/logs`). Bidirectional — future: cancel mid-generation, context updates.

### Conversation history

Frontend-managed for MVP. Client sends full message array each turn. No backend persistence.

## Section 3: Model Discovery for GGUFs

Reuse existing HF download infrastructure from `sources.py` + download manager.

### Discovery

- Add `type=gguf` query param to existing `/api/sources/discover` endpoint — filters HF results to GGUF repos via `library_name=gguf` HF API filter
- Returns same shape as image model results but with GGUF-relevant metadata

### GGUF-specific handling

- Repos often contain multiple quant files (Q4_K_M, Q5_K_M, Q8_0, etc.)
- New endpoint: `GET /api/models/gguf-files?model_id=TheBloke/...` — list `.gguf` files with sizes
- Tag Q4_K_M as "Recommended" in the response — community consensus best quality/speed tradeoff
- Show approximate RAM requirement per quant (rough: filesize × 1.2)
- User picks specific quantization from list

### Download

- Reuse download manager for single-file download
- `hf_hub_download(repo_id, filename)` → store in `~/.flopsy/models/gguf/`
- Note: llama-server also supports `--hf repo:quant` for direct HF download, but using Flopsy's download manager gives progress tracking and consistency with image model downloads

### Local model list

- `GET /api/chat/models` proxies to llama-server's `/models` which auto-discovers from `--models-dir`
- Also scan `~/.flopsy/models/gguf/` directly for size/metadata display before server is running

### Import external GGUFs

- Users can place `.gguf` files directly in `~/.flopsy/models/gguf/` — auto-discovered by llama-server
- Future: "Load from file" button in UI (Tauri file picker → symlink or copy to models dir)

### Out of MVP scope

- Civitai GGUF support
- Auto-recommend quant based on system RAM
- Model card/README for GGUF repos

## Section 4: Chat Tab UI

New component: `src/components/ChatView.tsx`

### Layout

- Standard chat interface: message list + input bar at bottom
- Messages: alternating user/assistant bubbles with markdown rendering
- **Markdown sanitization required** — LLM output rendered via same `rehype-sanitize` pipeline used for model card READMEs (prevents XSS via model output)
- Input: textarea (shift+enter = newline, enter = send), send button
- Top bar: model selector dropdown (loaded GGUF) + status indicator (idle / generating / loading)

### Empty state & onboarding

- First visit with no models: "Download a chat model to get started" + link to Models tab (filtered for GGUFs) + quick-start suggestion (configurable featured model, default: small well-tested GGUF like Gemma 3 4B)
- First visit with models available: "Pick a model to start chatting" + model selector dropdown
- llama-server not installed: "Chat requires llama.cpp. Install via `brew install llama.cpp`" + link to docs

### Model loading UX

- User selects model → "Loading model..." spinner with model name
- Poll `GET /api/chat/status` at 1s interval until health = "ok" (typically 5-15s for 7B)
- On success → auto-focus chat input
- On failure → show error message with model name and suggestion (e.g., "Model too large for available memory — try a smaller quantization")

### State

- `messages: {role, content, id, timestamp}[]` — local React state, not persisted
- `isGenerating: boolean` — streaming in progress
- `isLoading: boolean` — model loading in progress
- `selectedModel` — which GGUF to use

### Streaming UX

- Assistant message appears on first token
- Tokens append in real-time
- Show tok/s counter during generation (from llama-server `timings` in final chunk)
- Stop button replaces send during generation
- Cancel: frontend sends `{event: "cancel"}` on WebSocket → backend aborts the streaming POST to llama-server (close the aiohttp response) and sends `{event: "done"}` with partial usage stats

### New hook: `src/hooks/useChat.ts`

- WebSocket connection to `/ws/chat`
- `sendMessage(messages)` → streams response
- Exposes: `isConnected`, `isGenerating`, `isLoading`, `streamingContent`, `tokensPerSecond`
- Pattern mirrors `useJobQueue.ts`

### IconRail addition

- New entry in `TOP_ITEMS`: `{id: "chat", icon: "chat", label: "Chat"}`
- New icon path data in `Icon.tsx`

### Out of MVP scope

- Chat history persistence
- Multiple conversations
- System prompt configuration
- Code syntax highlighting
- Image attachment (multimodal — phase 2)

## Section 5: Lifecycle & GPU Sharing

### Startup flow

1. App launches → Tauri spawns Python backend (existing)
2. Python lifespan: detect llama-server binary → set `app.state.llm_available`
3. User clicks Chat tab → frontend calls `GET /api/chat/status`
4. If llm not available → show install guidance
5. If no model downloaded → show onboarding with model suggestions
6. User selects model → `POST /api/chat/models/load` → Python starts llm-server (if not running) + loads model
7. Loading indicator until health = "ok"
8. Ready to chat

### GPU sharing

- Image gen + LLM can't efficiently share Metal/CUDA on unified memory
- **Concrete behavior:** before submitting an image generation job, Python backend calls `POST /models/unload` on the active chat model and waits for model status to become "unloaded" (poll `/models` briefly) before starting image gen — prevents both models being in GPU memory simultaneously on tight 16GB systems. After image gen completes, chat model does NOT auto-reload — user re-triggers by sending a message
- `--models-max 1` on llama-server ensures only one model loaded at a time
- Frontend shows "Chat model unloaded for image generation — [Reload]" notification with action to re-load
- Manual unload via button in Chat tab top bar
- Future: `--sleep-idle-seconds 300` for auto-unload after 5min idle (frees GPU for image gen without explicit unload)

### Shutdown

- Tauri exit → Python lifespan shutdown → kills llm_server subprocess
- `atexit` handler as safety net
- Subprocess uses `process.terminate()` (SIGTERM) first, `process.kill()` (SIGKILL) after 5s timeout

### Error handling

- llama-server crash → detected via `asyncio` process watcher, surfaced in UI as "Chat server stopped unexpectedly — restart?"
- Model too large → llama-server returns error on `/models/load`, proxy returns meaningful message with RAM guidance
- Binary not found → clear install guidance in Chat tab
- Model loading interrupted → detect via health endpoint returning 503, allow retry
- Context window full → llama-server returns error when context exceeded. Frontend shows "Conversation too long — clear history or start new chat" instead of cryptic error

### Out of MVP scope

- Auto GPU memory management / smart scheduling
- Context window auto-sizing based on available RAM
- Auto-restart llama-server on crash

## Section 6: Alternative Backends (Future)

Note for post-MVP: many users already have Ollama installed, which exposes the same OpenAI-compatible API. The proxy architecture makes it straightforward to support Ollama as an alternative backend — same endpoints, user just configures the target URL. This would skip the "install llama-server" step entirely.

Similarly, MLX (`mlx-lm`) is ~50% faster than llama.cpp on Apple Silicon for short context. Could be a future backend option for Mac users, though it's macOS-only.

## Future (Post-MVP)

- Multimodal: vision models (LLaVA, etc.) to discuss generated images
- Chat as prompt assistant: refine image prompts via conversation
- Persistent chat history with SQLite
- Multiple conversations
- System prompt presets
- Bundled llama-server binary per platform
- Ollama backend support
- MLX backend for Apple Silicon
- "Load from file" for external GGUFs
- Auto-sleep (`--sleep-idle-seconds`) for idle GPU release

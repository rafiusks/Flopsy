# LLM Chat via llama.cpp — Design Spec

**Date:** 2026-04-16
**Goal:** Add local LLM chat to Flopsy using llama.cpp server as inference backend.
**Vision:** Multimodal vision chat (discuss/refine generated images). MVP = basic text chat proving the plumbing.

## Decisions

- Runtime: llama.cpp server (separate process, OpenAI-compatible HTTP API)
- Models: any GGUF from HuggingFace, reuse existing HF download infrastructure
- UI: new "Chat" tab in IconRail, same level as Generate/Gallery/Models
- Lifecycle: lazy start on first chat use, persist until app exit
- Architecture: Python-managed — FastAPI backend proxies to llama.cpp server
- Conversation history: frontend-managed for MVP, no backend persistence

## Architecture Overview

```
Frontend (React)
    │
    ├── HTTP  → Python backend :18423 → /api/chat/* routes
    └── WS    → Python backend :18423 → /ws/chat
                    │
                    └── HTTP proxy → llama.cpp server :18424 (OpenAI-compatible API)
```

Frontend talks only to Python backend. Python manages llama.cpp server as subprocess and proxies chat requests. Single API surface.

## Section 1: llama.cpp Server Management

New module: `backend/flopsy/llm_server.py`

### LLMServer class

- Manages `llama-server` subprocess
- `start(model_path, port=18424)` — spawn with `--model`, `--port`, `--host 127.0.0.1`, `-ngl 99` (full GPU offload)
- `stop()` — kill process, cleanup
- `is_running()` — health check via `GET /health`
- `status()` — returns model loaded, port, PID

### Binary resolution

- MVP: expect `llama-server` on PATH or set via `FLOPSY_LLAMA_SERVER` env var
- Future: bundled binary per platform

### Port

`:18424` (one above Python backend)

### Lifecycle

- Created in `server.py` lifespan, stored on `app.state.llm_server`
- Not started until first chat model load (lazy)
- Killed in lifespan shutdown alongside queue cleanup
- Model switch = stop current → start with new model path

### Model path

GGUF files downloaded via existing HF download manager. Absolute path passed to `llama-server --model`.

## Section 2: Chat API Routes

Routes in `server.py` (or split to `chat_routes.py` if it grows).

### Endpoints

**`POST /api/chat/load`** — Load a GGUF model
- Body: `{model_id: "TheBloke/Llama-3.2-3B-GGUF", filename: "llama-3.2-3b.Q4_K_M.gguf"}`
- Starts/restarts llm_server with model path
- Returns: `{status: "loaded", model_id, port}`

**`POST /api/chat/unload`** — Stop llm_server, free GPU

**`GET /api/chat/status`** — Is llm_server running, which model, health

**`WebSocket /ws/chat`** — Streaming chat
- Client sends: `{messages: [{role, content}], temperature?, max_tokens?}`
- Python proxies to llama.cpp's `POST /v1/chat/completions` with `stream: true`
- Relays SSE chunks as WebSocket frames: `{event: "token", content: "..."}`, `{event: "done"}`
- Errors: `{event: "error", message: "..."}`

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
- User picks specific quantization from list

### Download

- Reuse download manager for single-file download
- `hf_hub_download(repo_id, filename)` → store in `~/.flopsy/models/gguf/`

### Local model list

- Extend `GET /api/models/local` with `type=gguf` param, or scan `~/.flopsy/models/gguf/` for `.gguf` files

### Out of MVP scope

- Civitai GGUF support
- Auto-recommend quant based on RAM
- Model card/README for GGUF repos

## Section 4: Chat Tab UI

New component: `src/components/ChatView.tsx`

### Layout

- Standard chat interface: message list + input bar at bottom
- Messages: alternating user/assistant bubbles with markdown rendering
- Input: textarea (shift+enter = newline, enter = send), send button
- Top bar: model selector dropdown (loaded GGUF) + status indicator

### State

- `messages: {role, content, id}[]` — local React state, not persisted
- `isGenerating: boolean` — streaming in progress
- `selectedModel` — which GGUF to use

### Streaming UX

- Assistant message appears on first token
- Tokens append in real-time
- Stop button replaces send during generation
- Cancel sends signal on WebSocket

### New hook: `src/hooks/useChat.ts`

- WebSocket connection to `/ws/chat`
- `sendMessage(messages)` → streams response
- Exposes: `isConnected`, `isGenerating`, `streamingContent`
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
2. User clicks Chat tab → frontend calls `GET /api/chat/status`
3. No model loaded → show model picker (GGUFs from HF + local)
4. User selects model → `POST /api/chat/load` → Python spawns `llama-server`
5. Ready to chat

### GPU sharing

- Image gen + LLM can't efficiently share Metal/CUDA
- MVP: warn user if both active, don't auto-manage
- llm_server stays loaded between chats — no unload on tab switch
- Manual unload via button
- Future: auto-unload when image gen needs GPU

### Shutdown

- Tauri exit → Python lifespan shutdown → kills llm_server subprocess
- `atexit` handler as safety net

### Error handling

- llama-server crash → detect via process poll, surface in UI
- Model too large → llama-server exits with error, proxy returns meaningful message
- Binary not found → clear error: "llama-server not found, install or set FLOPSY_LLAMA_SERVER"

### Out of MVP scope

- Auto GPU memory management
- Smart scheduling (pause LLM during image gen)
- Context window auto-sizing based on available RAM

## Future (Post-MVP)

- Multimodal: vision models (LLaVA, etc.) to discuss generated images
- Chat as prompt assistant: refine image prompts via conversation
- Persistent chat history with SQLite
- Multiple conversations
- System prompt presets
- Bundled llama-server binary per platform

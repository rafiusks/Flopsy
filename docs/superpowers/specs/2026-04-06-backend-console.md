# Backend Console — Real-Time Log Viewer

**Date:** 2026-04-06
**Scope:** New "Console" tab showing real-time backend log stream with module/level filtering
**Goal:** Give developers and users visibility into backend activity — model loading, inference decisions, errors — without checking the terminal.

---

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Transport | Dedicated `/ws/logs` WebSocket | Clean separation from job queue WS. Console owns its connection lifecycle. No changes to existing `/ws/queue` contract. |
| Log capture | Custom `logging.Handler` on root `"flopsy"` logger | Every existing `logger.info()` call automatically appears. Zero per-module work. |
| Backfill | `collections.deque(maxlen=200)` ring buffer | On connect, send recent history so user sees what happened before opening the tab. |
| UI placement | Dedicated tab in icon rail | Available when needed, not always visible. No layout complexity (no resizable panels). |
| Filtering | Module pills + level pills (toggle on/off) | Hybrid approach: raw stream by default, filter when you need to focus. Client-side filtering — all lines sent, filtering happens in React. |
| Persistence | None (session-only) | Logs reset on backend restart. Frontend caps at 500 lines in memory. |

---

## Backend

### WebSocketLogHandler

A custom `logging.Handler` subclass that:

1. Formats each `LogRecord` into a JSON-serializable dict:
```json
{
  "timestamp": "16:22:03.142",
  "level": "INFO",
  "module": "engine",
  "message": "Loading Lykon/dreamshaper-8 via diffusers backend"
}
```

2. Appends to a `collections.deque(maxlen=200)` ring buffer
3. Broadcasts to all connected WebSocket clients via a bounded `asyncio.Queue(maxsize=100)` per client. If `put_nowait()` raises `QueueFull`, drain the oldest entry with `get_nowait()` and retry — this drops the oldest log line for slow consumers rather than blocking the handler.

**Thread safety:** `Handler.emit()` is called by the logging system in whatever thread the log call originates. Flopsy's GPU work runs in a `ThreadPoolExecutor`, so `emit()` will be called from background threads. Since `asyncio.Queue` is not thread-safe, the handler must use `loop.call_soon_threadsafe()` to schedule the queue put from the event loop thread. The handler stores a reference to the running loop at install time.

**Module name extraction:** Strip `flopsy.` prefix from `record.name`, then strip `backend_` prefix for brevity. Examples: `"flopsy.backend_diffusers"` → `"diffusers"`, `"flopsy.backend_mlx"` → `"mlx"`, `"flopsy.backend_coreml"` → `"coreml"`, `"flopsy.engine"` → `"engine"`, `"flopsy.face_restore"` → `"face_restore"`, root `"flopsy"` → `"server"`.

**Timestamp format:** `HH:MM:SS.mmm` (time-only, no date — logs are ephemeral).

**Level mapping:** Python's `INFO`, `WARNING`, `ERROR`, `DEBUG`. Only `INFO` and above are captured (matching the existing `basicConfig(level=logging.INFO)`).

### WebSocket Endpoint: `/ws/logs`

**On connect:**
```json
{"event": "backfill", "lines": [
  {"timestamp": "16:21:58.001", "level": "INFO", "module": "server", "message": "Started on :18423"},
  {"timestamp": "16:21:58.142", "level": "INFO", "module": "server", "message": "Platform: macOS arm64, 18432 MB RAM"},
  ...
]}
```

**Ongoing (per log record):**
```json
{"event": "log", "line": {"timestamp": "16:22:03.142", "level": "INFO", "module": "engine", "message": "Loading Lykon/dreamshaper-8..."}}
```

**Client-to-server:** No messages needed. Read-only stream.

**Connection lifecycle:** Each client gets a bounded `asyncio.Queue(maxsize=100)`. The handler pushes to all queues via `loop.call_soon_threadsafe()`. The WebSocket send loop wraps each `send_json()` in try/except — on `WebSocketDisconnect` or any send error, the client's queue is removed from the active set and the connection is closed. No authentication — this is a localhost-only application; the endpoint is not exposed to the network.

### File Location

All backend code lives in a single new file: `backend/flopsy/log_stream.py`
- `WebSocketLogHandler` class
- Ring buffer management
- `install_log_handler(loop)` function called from `server.py`'s `@app.on_event("startup")` handler (must run after the event loop is available, not at module import time)
- `websocket_logs()` route handler (added to FastAPI app in `server.py`)

---

## Frontend

### Hook: `useBackendLogs`

**File:** `src/hooks/useBackendLogs.ts`

```typescript
interface LogLine {
  timestamp: string;
  level: "INFO" | "WARNING" | "ERROR" | "DEBUG";
  module: string;
  message: string;
}

interface UseBackendLogs {
  logs: LogLine[];
  connected: boolean;
}
```

- Connects to `ws://.../ws/logs` on mount, disconnects on unmount
- Handles `backfill` event: replaces logs array with backfill lines
- Handles `log` event: appends to logs array
- Caps in-memory array at 500 lines (drops from front)
- Auto-reconnect on disconnect (2s interval, same as `useJobQueue`)

Note: The hook does not expose a `modules` list. The filter bar uses the static `MODULE_COLORS` keys — no dynamic module discovery needed.

### Component: `BackendConsole`

**File:** `src/components/BackendConsole.tsx`

**Filter bar** (top):
- Left side: "MODULES" label + pill button per module. Each pill is color-coded and toggleable. All enabled by default. Clicking toggles visibility of that module's lines. Module pills are shown for all modules present in `MODULE_COLORS` upfront (not dynamically discovered), so the filter bar doesn't shift as new modules appear in the log stream.
- Right side: "LEVEL" label + pills for INFO, WARN, ERROR. All enabled by default. Toggleable.
- Filter state is local (not persisted). Resets when you leave the tab.
- Keyboard accessible: Tab navigates between pills, Enter/Space toggles.

**Module colors** (consistent assignment):
| Module | Color |
|--------|-------|
| engine | `#818cf8` (indigo) |
| diffusers | `#4ade80` (green) |
| mlx | `#c084fc` (purple) |
| queue | `#facc15` (yellow) |
| server | `rgba(255,255,255,0.4)` (gray) |
| coreml | `#38bdf8` (sky) |
| upscaler | `#fb923c` (orange) |
| face_restore | `#f472b6` (pink) |
| Other | `rgba(255,255,255,0.5)` (default gray) |

Stored as a `MODULE_COLORS: Record<string, string>` constant. Unknown modules fall back to default.

**Log area:**
- Monospace font (`SF Mono`, `Fira Code`, `monospace` fallback)
- Each line: `<timestamp> <module-tag> <message>`
- Timestamp in `rgba(255,255,255,0.3)`, module tag in its assigned color, message in `rgba(255,255,255,0.7)`
- **XSS prevention:** All log text rendered as React text nodes (JSX expressions), never via raw HTML injection. Log messages may contain user prompts with arbitrary content.
- Error lines: message text in `#fca5a5` (red-200)
- Warning lines: message text in `#fde68a` (yellow-200)
- Auto-scroll to bottom. Pauses when user scrolls up (detect via `scrollTop + clientHeight < scrollHeight - threshold`). Resumes when user scrolls back to bottom. A small floating "↓ Jump to bottom" button appears when paused — clicking it scrolls to bottom and re-enables auto-scroll.
- At 500 lines max, no virtualization is needed. Plain DOM rendering is sufficient. If the cap is ever raised above ~2000, add windowed rendering. This is explicitly deferred.

**Status bar** (bottom):
- Connection indicator (green dot + "Connected" / red dot + "Disconnected")
- Line count: total lines in the `logs` array, plus filtered count if filters are active (e.g., "42 lines" or "42 lines (showing 28)" when module/level filters hide some)
- Auto-scroll state ("Auto-scroll ON" / "Auto-scroll paused")

### Icon Rail Entry

New section in `IconRail.tsx`: `"console"` with a terminal icon (`>_`). Positioned after Gallery.

### App.tsx Integration

- Add `"console"` to `AppSection` type
- Render `<BackendConsole />` when `activeSection === "console"`
- `BackendConsole` only mounts when active (WebSocket connects/disconnects with tab visibility)

---

## CSS

All new CSS uses `.console__` prefix (BEM-style, matches existing patterns):

- `.console` — full-height flex column container
- `.console__filters` — top filter bar
- `.console__pill` / `.console__pill--active` — filter pill buttons (use `<button>` elements for keyboard accessibility)
- `.console__jump` — floating "jump to bottom" button, shown when auto-scroll is paused
- `.console__log` — scrollable log area
- `.console__line` — single log line
- `.console__timestamp`, `.console__module`, `.console__message` — line parts
- `.console__line--error`, `.console__line--warning` — level-specific coloring
- `.console__status` — bottom status bar

---

## What NOT to Do

1. **Don't build structured/categorized log sections** — raw stream with filters is simpler and more flexible
2. **Don't persist logs to disk** — session-only, ring buffer in memory
3. **Don't add log levels below INFO** — DEBUG would flood the console with PyTorch internals
4. **Don't filter server-side** — send all lines, let the client filter. Keeps the WebSocket handler simple.
5. **Don't add a "clear" button** — just switch tabs and come back (backfill gives last 200). Not worth the complexity.
6. **Don't worry about pre-handler logs** — a few log lines emitted during early startup (before `install_log_handler` runs) will be missed. These are just the initial platform/GPU info lines which appear in the backfill from the ring buffer anyway once the handler is active.

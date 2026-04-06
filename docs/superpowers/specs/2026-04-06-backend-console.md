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
3. Broadcasts to all connected WebSocket clients via an `asyncio.Queue` per client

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

**Connection lifecycle:** Each client gets an `asyncio.Queue`. The handler pushes to all queues. Disconnected clients are cleaned up. No authentication.

### File Location

All backend code lives in a single new file: `backend/flopsy/log_stream.py`
- `WebSocketLogHandler` class
- Ring buffer management
- `install_log_handler()` function called from `server.py` at startup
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
  modules: string[];      // deduplicated set of module names seen
  connected: boolean;
}
```

- Connects to `ws://.../ws/logs` on mount, disconnects on unmount
- Handles `backfill` event: replaces logs array with backfill lines
- Handles `log` event: appends to logs array
- Caps in-memory array at 500 lines (drops from front)
- `modules` derived from logs (deduplicated, sorted)
- Auto-reconnect on disconnect (2s interval, same as `useJobQueue`)

### Component: `BackendConsole`

**File:** `src/components/BackendConsole.tsx`

**Filter bar** (top):
- Left side: "MODULES" label + pill button per module. Each pill is color-coded and toggleable. All enabled by default. Clicking toggles visibility of that module's lines.
- Right side: "LEVEL" label + pills for INFO, WARN, ERROR. All enabled by default. Toggleable.
- Filter state is local (not persisted). Resets when you leave the tab.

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
- Error lines: message text in `#fca5a5` (red-200)
- Warning lines: message text in `#fde68a` (yellow-200)
- Auto-scroll to bottom. Pauses when user scrolls up (detect via `scrollTop + clientHeight < scrollHeight - threshold`). Resumes when user scrolls back to bottom. Small "scroll to bottom" indicator when paused.

**Status bar** (bottom):
- Connection indicator (green dot + "Connected" / red dot + "Disconnected")
- Line count ("42 lines" / "42 lines (showing 28)")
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
- `.console__pill` / `.console__pill--active` — filter pill buttons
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

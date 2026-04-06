# Backend Console Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a real-time backend log viewer as a dedicated Console tab, streaming Python log messages to the frontend via WebSocket.

**Architecture:** Backend adds a custom `logging.Handler` that captures all `flopsy.*` log records into a ring buffer and broadcasts them over a new `/ws/logs` WebSocket. Frontend adds a `useBackendLogs` hook (same pattern as `useJobQueue`) and a `BackendConsole` component with module/level filter pills and auto-scrolling log area.

**Tech Stack:** Python logging, FastAPI WebSocket, asyncio, React 19, TypeScript

---

## File Map

| Action | File | Responsibility |
|--------|------|---------------|
| Create | `backend/flopsy/log_stream.py` | WebSocketLogHandler, ring buffer, client management, install function |
| Modify | `backend/flopsy/server.py` | Install log handler at startup, add `/ws/logs` route |
| Create | `backend/tests/test_log_stream.py` | Backend tests for log handler and formatting |
| Create | `src/hooks/useBackendLogs.ts` | WebSocket hook for log stream |
| Create | `src/components/BackendConsole.tsx` | Console tab UI: filter bar, log area, status bar |
| Modify | `src/components/Icon.tsx` | Add "terminal" icon path |
| Modify | `src/components/IconRail.tsx` | Add "console" to AppSection and nav items |
| Modify | `src/App.tsx` | Render BackendConsole when console tab active |
| Modify | `src/styles.css` | Console CSS classes |

---

### Task 1: Backend — log_stream.py

**Files:**
- Create: `backend/flopsy/log_stream.py`
- Create: `backend/tests/test_log_stream.py`

- [ ] **Step 1: Write tests for log formatting and ring buffer**

```python
# backend/tests/test_log_stream.py
"""Tests for WebSocket log stream handler."""

import asyncio
import logging
from unittest.mock import MagicMock

import pytest

from flopsy.log_stream import WebSocketLogHandler, format_module_name


class TestFormatModuleName:
    def test_strips_flopsy_prefix(self):
        assert format_module_name("flopsy.engine") == "engine"

    def test_strips_backend_prefix(self):
        assert format_module_name("flopsy.backend_diffusers") == "diffusers"

    def test_strips_both_prefixes(self):
        assert format_module_name("flopsy.backend_mlx") == "mlx"

    def test_root_flopsy_becomes_server(self):
        assert format_module_name("flopsy") == "server"

    def test_non_flopsy_module_unchanged(self):
        assert format_module_name("uvicorn.error") == "uvicorn.error"

    def test_face_restore_keeps_name(self):
        assert format_module_name("flopsy.face_restore") == "face_restore"

    def test_coreml(self):
        assert format_module_name("flopsy.backend_coreml") == "coreml"


class TestWebSocketLogHandler:
    def test_formats_log_record(self):
        handler = WebSocketLogHandler()
        record = logging.LogRecord(
            name="flopsy.engine",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Loading model %s",
            args=("dreamshaper-8",),
            exc_info=None,
        )
        line = handler.format_line(record)
        assert line["level"] == "INFO"
        assert line["module"] == "engine"
        assert line["message"] == "Loading model dreamshaper-8"
        assert "timestamp" in line

    def test_ring_buffer_max_size(self):
        handler = WebSocketLogHandler(buffer_size=3)
        for i in range(5):
            record = logging.LogRecord(
                name="flopsy", level=logging.INFO,
                pathname="", lineno=0, msg=f"msg {i}", args=(), exc_info=None,
            )
            handler.buffer.append(handler.format_line(record))
        assert len(handler.buffer) == 3
        assert handler.buffer[0]["message"] == "msg 2"

    def test_error_level_captured(self):
        handler = WebSocketLogHandler()
        record = logging.LogRecord(
            name="flopsy.engine", level=logging.ERROR,
            pathname="", lineno=0, msg="Generation failed", args=(), exc_info=None,
        )
        line = handler.format_line(record)
        assert line["level"] == "ERROR"

    def test_warning_level_captured(self):
        handler = WebSocketLogHandler()
        record = logging.LogRecord(
            name="flopsy.engine", level=logging.WARNING,
            pathname="", lineno=0, msg="Low memory", args=(), exc_info=None,
        )
        line = handler.format_line(record)
        assert line["level"] == "WARNING"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_log_stream.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'flopsy.log_stream'`

- [ ] **Step 3: Implement log_stream.py**

```python
# backend/flopsy/log_stream.py
"""WebSocket log stream — captures Python log records and broadcasts to connected clients."""

import asyncio
import logging
from collections import deque
from datetime import datetime
from typing import Any

_clients: set[asyncio.Queue] = set()
_buffer: deque[dict[str, str]] = deque(maxlen=200)
_loop: asyncio.AbstractEventLoop | None = None


def format_module_name(name: str) -> str:
    """Convert logger name to short display name.

    'flopsy.backend_diffusers' -> 'diffusers'
    'flopsy.engine' -> 'engine'
    'flopsy' -> 'server'
    """
    if name == "flopsy":
        return "server"
    if name.startswith("flopsy."):
        name = name[len("flopsy."):]
    if name.startswith("backend_"):
        name = name[len("backend_"):]
    return name


class WebSocketLogHandler(logging.Handler):
    """Logging handler that captures records to a ring buffer and broadcasts to WebSocket clients."""

    def __init__(self, buffer_size: int = 200):
        super().__init__()
        self.buffer = _buffer
        self.buffer_size = buffer_size

    def format_line(self, record: logging.LogRecord) -> dict[str, str]:
        """Format a LogRecord into a JSON-serializable dict."""
        return {
            "timestamp": datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:12],
            "level": record.levelname,
            "module": format_module_name(record.name),
            "message": record.getMessage(),
        }

    def emit(self, record: logging.LogRecord) -> None:
        """Called by the logging system — may be from any thread."""
        line = self.format_line(record)
        self.buffer.append(line)

        if not _clients or _loop is None:
            return

        # Thread-safe: schedule the broadcast on the event loop
        try:
            _loop.call_soon_threadsafe(_broadcast_sync, line)
        except RuntimeError:
            pass  # Loop closed during shutdown


def _broadcast_sync(line: dict[str, str]) -> None:
    """Push a log line to all client queues (runs on the event loop thread)."""
    dead: list[asyncio.Queue] = []
    for q in _clients:
        try:
            q.put_nowait(line)
        except asyncio.QueueFull:
            # Drop oldest for slow consumers
            try:
                q.get_nowait()
                q.put_nowait(line)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                dead.append(q)
    for q in dead:
        _clients.discard(q)


def register_client() -> asyncio.Queue:
    """Register a new WebSocket client. Returns its message queue."""
    q: asyncio.Queue = asyncio.Queue(maxsize=100)
    _clients.add(q)
    return q


def unregister_client(q: asyncio.Queue) -> None:
    """Remove a WebSocket client queue."""
    _clients.discard(q)


def get_backfill() -> list[dict[str, str]]:
    """Return the current ring buffer contents for backfill on connect."""
    return list(_buffer)


def install_log_handler(loop: asyncio.AbstractEventLoop) -> None:
    """Install the WebSocket log handler on the flopsy root logger.

    Must be called after the event loop is running (e.g., from lifespan startup).
    """
    global _loop
    _loop = loop

    handler = WebSocketLogHandler()
    handler.setLevel(logging.INFO)

    root_logger = logging.getLogger("flopsy")
    root_logger.addHandler(handler)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_log_stream.py -v`
Expected: All 9 tests PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/log_stream.py backend/tests/test_log_stream.py
git commit -m "feat(console): add WebSocketLogHandler with ring buffer and thread-safe broadcast"
```

---

### Task 2: Backend — server.py integration

**Files:**
- Modify: `backend/flopsy/server.py`

- [ ] **Step 1: Add log handler installation to lifespan**

In `backend/flopsy/server.py`, add the import at the top (with the other flopsy imports):

```python
from flopsy.log_stream import install_log_handler, register_client, unregister_client, get_backfill
```

In the `lifespan()` function, add `install_log_handler` call right after `logger.info("Flopsy backend starting up...")` (line 53):

```python
    logger.info("Flopsy backend starting up...")
    install_log_handler(asyncio.get_running_loop())
```

- [ ] **Step 2: Add `/ws/logs` endpoint**

Add after the existing `/ws/queue` endpoint (after line 363 in server.py):

```python
# ── Log Stream WebSocket ─────────────────────────────────────────

@app.websocket("/ws/logs")
async def logs_ws(websocket: WebSocket):
    """Read-only WebSocket streaming backend log messages."""
    await websocket.accept()

    client_queue = register_client()

    try:
        # Send backfill of recent log history
        await websocket.send_json({"event": "backfill", "lines": get_backfill()})

        # Stream new log lines
        while True:
            line = await client_queue.get()
            if line is None:
                break
            await websocket.send_json({"event": "log", "line": line})
    except Exception:
        pass
    finally:
        unregister_client(client_queue)
```

- [ ] **Step 3: Verify backend starts**

Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; cd backend && timeout 10 .venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/health`
Expected: `{"status":"ok","version":"0.1.0"}`

- [ ] **Step 4: Test WebSocket manually**

Run: `python3 -c "
import asyncio, websockets, json
async def test():
    async with websockets.connect('ws://127.0.0.1:18423/ws/logs') as ws:
        msg = json.loads(await ws.recv())
        print(f'Event: {msg[\"event\"]}, lines: {len(msg.get(\"lines\", []))}')
        for line in msg.get('lines', [])[:3]:
            print(f'  {line[\"timestamp\"]} [{line[\"module\"]}] {line[\"message\"]}')
asyncio.run(test())
"`
Expected: Backfill event with startup log lines (platform, RAM, GPU info)

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/server.py
git commit -m "feat(console): add /ws/logs endpoint and install log handler at startup"
```

---

### Task 3: Frontend — useBackendLogs hook

**Files:**
- Create: `src/hooks/useBackendLogs.ts`

- [ ] **Step 1: Create useBackendLogs.ts**

```typescript
import { useState, useEffect, useRef } from "react";
import { WS_BASE_URL } from "../lib/api";

const WS_URL = `${WS_BASE_URL}/ws/logs`;
const MAX_LINES = 500;

export interface LogLine {
  timestamp: string;
  level: "INFO" | "WARNING" | "ERROR" | "DEBUG";
  module: string;
  message: string;
}

interface LogEvent {
  event: string;
  line?: LogLine;
  lines?: LogLine[];
}

export function useBackendLogs() {
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;

    const connect = () => {
      if (!mountedRef.current) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (mountedRef.current) setConnected(true);
      };
      ws.onclose = () => {
        if (!mountedRef.current) return;
        setConnected(false);
        reconnectRef.current = setTimeout(connect, 2000);
      };

      ws.onmessage = (event) => {
        if (!mountedRef.current) return;
        const msg: LogEvent = JSON.parse(event.data);

        if (msg.event === "backfill" && msg.lines) {
          setLogs(msg.lines.slice(-MAX_LINES));
          return;
        }

        if (msg.event === "log" && msg.line) {
          setLogs((prev) => {
            const next = [...prev, msg.line!];
            return next.length > MAX_LINES ? next.slice(-MAX_LINES) : next;
          });
        }
      };
    };

    connect();
    return () => {
      mountedRef.current = false;
      clearTimeout(reconnectRef.current);
      wsRef.current?.close();
    };
  }, []);

  return { logs, connected };
}
```

- [ ] **Step 2: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds (hook exists but isn't used yet)

- [ ] **Step 3: Commit**

```bash
git add src/hooks/useBackendLogs.ts
git commit -m "feat(console): add useBackendLogs WebSocket hook"
```

---

### Task 4: Frontend — BackendConsole component

**Files:**
- Create: `src/components/BackendConsole.tsx`

- [ ] **Step 1: Create BackendConsole.tsx**

```tsx
/**
 * BackendConsole — real-time backend log viewer.
 *
 * Shows a filterable stream of Python log messages from the backend.
 * Module and level filter pills toggle visibility. Auto-scrolls to
 * bottom, pauses on scroll-up with a jump-to-bottom button.
 */

import { useState, useEffect, useRef, useMemo } from "react";
import { useBackendLogs, LogLine } from "../hooks/useBackendLogs";

const MODULE_COLORS: Record<string, string> = {
  engine: "#818cf8",
  diffusers: "#4ade80",
  mlx: "#c084fc",
  queue: "#facc15",
  server: "rgba(255,255,255,0.4)",
  coreml: "#38bdf8",
  upscaler: "#fb923c",
  face_restore: "#f472b6",
};

const MODULE_NAMES = Object.keys(MODULE_COLORS);
const LEVEL_NAMES = ["INFO", "WARNING", "ERROR"] as const;
const DEFAULT_COLOR = "rgba(255,255,255,0.5)";

function getModuleColor(mod: string): string {
  return MODULE_COLORS[mod] ?? DEFAULT_COLOR;
}

export default function BackendConsole() {
  const { logs, connected } = useBackendLogs();

  // Filter state
  const [enabledModules, setEnabledModules] = useState<Set<string>>(
    () => new Set(MODULE_NAMES),
  );
  const [enabledLevels, setEnabledLevels] = useState<Set<string>>(
    () => new Set(LEVEL_NAMES),
  );

  // Auto-scroll state
  const logRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);

  const toggleModule = (mod: string) => {
    setEnabledModules((prev) => {
      const next = new Set(prev);
      if (next.has(mod)) next.delete(mod);
      else next.add(mod);
      return next;
    });
  };

  const toggleLevel = (level: string) => {
    setEnabledLevels((prev) => {
      const next = new Set(prev);
      if (next.has(level)) next.delete(level);
      else next.add(level);
      return next;
    });
  };

  // Filter logs
  const filteredLogs = useMemo(
    () =>
      logs.filter(
        (l) => enabledModules.has(l.module) && enabledLevels.has(l.level),
      ),
    [logs, enabledModules, enabledLevels],
  );

  // Auto-scroll on new logs
  useEffect(() => {
    if (autoScroll && logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [filteredLogs, autoScroll]);

  const handleScroll = () => {
    const el = logRef.current;
    if (!el) return;
    const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 30;
    setAutoScroll(atBottom);
  };

  const jumpToBottom = () => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
    setAutoScroll(true);
  };

  const levelColor = (level: string) => {
    if (level === "ERROR") return "#fca5a5";
    if (level === "WARNING") return "#fde68a";
    return undefined;
  };

  return (
    <div className="console">
      {/* Filter bar */}
      <div className="console__filters">
        <span className="console__filter-label">Modules</span>
        {MODULE_NAMES.map((mod) => (
          <button
            key={mod}
            className={`console__pill ${enabledModules.has(mod) ? "console__pill--active" : ""}`}
            style={
              enabledModules.has(mod)
                ? { borderColor: getModuleColor(mod), color: getModuleColor(mod), background: `${getModuleColor(mod)}20` }
                : undefined
            }
            onClick={() => toggleModule(mod)}
          >
            {mod}
          </button>
        ))}

        <span className="console__filter-sep" />

        <span className="console__filter-label">Level</span>
        {LEVEL_NAMES.map((level) => (
          <button
            key={level}
            className={`console__pill ${enabledLevels.has(level) ? "console__pill--active" : ""}`}
            onClick={() => toggleLevel(level)}
          >
            {level}
          </button>
        ))}
      </div>

      {/* Log area */}
      <div className="console__log" ref={logRef} onScroll={handleScroll}>
        {filteredLogs.map((line, i) => (
          <div
            key={i}
            className={`console__line ${line.level === "ERROR" ? "console__line--error" : line.level === "WARNING" ? "console__line--warning" : ""}`}
          >
            <span className="console__timestamp">{line.timestamp}</span>
            <span className="console__module" style={{ color: getModuleColor(line.module) }}>
              {line.module}
            </span>
            <span className="console__message" style={levelColor(line.level) ? { color: levelColor(line.level) } : undefined}>
              {line.message}
            </span>
          </div>
        ))}
      </div>

      {/* Jump to bottom */}
      {!autoScroll && (
        <button className="console__jump" onClick={jumpToBottom}>
          ↓ Jump to bottom
        </button>
      )}

      {/* Status bar */}
      <div className="console__status">
        <span className={connected ? "console__dot console__dot--on" : "console__dot console__dot--off"} />
        <span>{connected ? "Connected" : "Disconnected"}</span>
        <span>
          {logs.length} lines
          {filteredLogs.length < logs.length && ` (showing ${filteredLogs.length})`}
        </span>
        <span className="console__status-right">
          {autoScroll ? "Auto-scroll ON" : "Auto-scroll paused"}
        </span>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 3: Commit**

```bash
git add src/components/BackendConsole.tsx
git commit -m "feat(console): add BackendConsole component with filter pills and auto-scroll"
```

---

### Task 5: Frontend — Icon, IconRail, App integration

**Files:**
- Modify: `src/components/Icon.tsx`
- Modify: `src/components/IconRail.tsx`
- Modify: `src/App.tsx`

- [ ] **Step 1: Add terminal icon to Icon.tsx**

In `src/components/Icon.tsx`, add a new entry to the `ICONS` object after the existing `sidebar` entry:

```typescript
  terminal: [
    { d: "M4 17L10 11L4 5", fill: false },
    { d: "M12 19H20", fill: false },
  ],
```

This draws a `>_` terminal prompt icon using two strokes.

- [ ] **Step 2: Add "console" to AppSection and IconRail**

In `src/components/IconRail.tsx`, update the `AppSection` type (line 11):

From:
```typescript
export type AppSection = "generate" | "models" | "gallery" | "settings";
```

To:
```typescript
export type AppSection = "generate" | "models" | "gallery" | "console" | "settings";
```

Add a new entry to `TOP_ITEMS` array (after the gallery entry):

```typescript
  { id: "console", icon: "terminal", label: "Console", shortcut: "⌘3" },
```

- [ ] **Step 3: Wire up App.tsx**

In `src/App.tsx`, add the import:

```typescript
import BackendConsole from "./components/BackendConsole";
```

Add the console section rendering after the Gallery conditional (around line 332):

```tsx
      {activeSection === "console" && (
        <div className="app__section">
          <BackendConsole />
        </div>
      )}
```

Add keyboard shortcut for `⌘3` in the keyboard handler (where `⌘1` → generate and `⌘2` → gallery):

```typescript
      if (e.key === "3" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setActiveSection("console");
      }
```

- [ ] **Step 4: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 5: Commit**

```bash
git add src/components/Icon.tsx src/components/IconRail.tsx src/App.tsx
git commit -m "feat(console): add Console tab to icon rail and app routing"
```

---

### Task 6: CSS — Console styles

**Files:**
- Modify: `src/styles.css`

- [ ] **Step 1: Append console CSS to styles.css**

Add at the end of `src/styles.css`:

```css
/* ── Backend Console ─────────────────────────────────────────── */

.console {
  display: flex;
  flex-direction: column;
  height: 100%;
  position: relative;
}

.console__filters {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.console__filter-label {
  font-size: var(--font-xxs, 10px);
  color: rgba(255, 255, 255, 0.3);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-right: 2px;
}

.console__filter-sep {
  width: 1px;
  height: 16px;
  background: rgba(255, 255, 255, 0.08);
  margin: 0 4px;
}

.console__pill {
  padding: 2px 10px;
  border-radius: 10px;
  font-size: 11px;
  background: rgba(255, 255, 255, 0.04);
  color: rgba(255, 255, 255, 0.3);
  border: 1px solid rgba(255, 255, 255, 0.08);
  cursor: pointer;
  transition: all 0.15s;
}

.console__pill:hover {
  background: rgba(255, 255, 255, 0.08);
  color: rgba(255, 255, 255, 0.5);
}

.console__pill--active {
  background: rgba(255, 255, 255, 0.08);
  color: rgba(255, 255, 255, 0.6);
  border-color: rgba(255, 255, 255, 0.15);
}

.console__pill:focus-visible {
  outline: 2px solid var(--accent, #6366f1);
  outline-offset: 1px;
}

.console__log {
  flex: 1;
  overflow-y: auto;
  padding: 8px 14px;
  font-family: "SF Mono", "Fira Code", "Cascadia Code", monospace;
  font-size: 11px;
  line-height: 1.7;
  min-height: 0;
}

.console__line {
  display: flex;
  gap: 8px;
  white-space: nowrap;
}

.console__timestamp {
  color: rgba(255, 255, 255, 0.25);
  flex-shrink: 0;
}

.console__module {
  flex-shrink: 0;
  min-width: 70px;
}

.console__message {
  color: rgba(255, 255, 255, 0.7);
  white-space: pre-wrap;
  word-break: break-word;
  min-width: 0;
}

.console__line--error .console__message {
  color: #fca5a5;
}

.console__line--warning .console__message {
  color: #fde68a;
}

.console__jump {
  position: absolute;
  bottom: 40px;
  left: 50%;
  transform: translateX(-50%);
  padding: 4px 14px;
  background: var(--bg-secondary, #1e1e2e);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 12px;
  color: rgba(255, 255, 255, 0.6);
  font-size: 11px;
  cursor: pointer;
  z-index: 5;
}

.console__jump:hover {
  background: var(--bg-tertiary, #2a2a3e);
  color: rgba(255, 255, 255, 0.8);
}

.console__status {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 14px;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
  font-size: 10px;
  color: rgba(255, 255, 255, 0.25);
  flex-shrink: 0;
}

.console__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.console__dot--on {
  background: #22c55e;
}

.console__dot--off {
  background: #ef4444;
}

.console__status-right {
  margin-left: auto;
}
```

- [ ] **Step 2: Verify build**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 3: Commit**

```bash
git add src/styles.css
git commit -m "feat(console): add console CSS styles"
```

---

### Task 7: Visual verification

No new files — manual testing.

- [ ] **Step 1: Start backend and frontend**

Run: `npm run dev` (or verify dev server is already running on :1420)
Ensure backend is running on :18423.

- [ ] **Step 2: Visual checks**

Verify in the browser:
1. Console tab appears in icon rail (terminal icon, after Gallery)
2. Clicking Console tab shows the console view
3. Filter bar shows module pills (engine, diffusers, mlx, queue, server, coreml, upscaler, face_restore) and level pills (INFO, WARNING, ERROR)
4. Backfill log lines appear immediately (startup messages)
5. Status bar shows "Connected" with green dot and line count
6. Clicking a module pill toggles it — filtered lines disappear/reappear
7. Generate an image — new log lines stream in real-time
8. Scroll up — auto-scroll pauses, "Jump to bottom" button appears
9. Click "Jump to bottom" — scrolls to end, auto-scroll resumes
10. ⌘3 keyboard shortcut switches to Console tab
11. Switching to another tab and back preserves filter state during the session

- [ ] **Step 3: Fix any visual issues**

Common fixes:
- If pills are too cramped: adjust gap in `.console__filters`
- If log area doesn't fill height: check `.console` has `height: 100%` and parent has proper height
- If module tag widths vary: adjust `min-width` on `.console__module`

- [ ] **Step 4: Commit any polish fixes**

```bash
git add -A
git commit -m "polish(console): visual fixes from manual testing"
```

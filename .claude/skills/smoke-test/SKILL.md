---
name: smoke-test
description: Run the canonical Tauri MCP smoke-test workflow — build the app, reconnect MCP, exercise a feature checklist, and signal completion via macOS notification. Use when the user asks to smoke-test, verify, or validate UI changes.
---

# Smoke Test

Drives Flopsy through Tauri's MCP bridge to verify a UI feature end-to-end. CLAUDE.md L112-128 documents the underlying setup; this skill packages the run sequence.

## Inputs

If the user names a checklist file (e.g. "smoke test the prompt library"), use the matching one in `docs/smoke-tests/`:

- `docs/smoke-tests/prompt-library.md`
- `docs/smoke-tests/prompt-library-bugs.md`
- `docs/smoke-tests/models-screen.md`

If no checklist is named, ask: "Which area? (prompt library / models screen / other)" — don't guess.

## Steps

### 1. Build with the dev-mcp feature

```bash
cd /Users/rafael/Code/Flopsy && ./build-and-run.sh
```

`build-and-run.sh` already passes `--features dev-mcp`. Without it the MCP plugin isn't compiled in. Wait for the app window to appear (the script blocks until launch).

### 2. Confirm backend is up

```bash
lsof -ti:18423 >/dev/null && echo "backend up" || echo "backend DOWN"
```

If down, fall back to `/restart-backend` skill or `npm run tauri dev`. Tauri shell auto-spawns it on debug builds, so this should just be a sanity check.

### 3. Reconnect the MCP server (after rebuild)

After every rebuild Claude Code's MCP connection to `tauri-mcp` is stale. Tell the user:

> Reconnect the tauri-mcp server via `/mcp` before continuing.

Then wait for confirmation.

### 4. Discover and screenshot

```
mcp__tauri-mcp__query_page(mode='app_info')
mcp__tauri-mcp__take_screenshot()
```

Confirms the bridge is live and shows current UI state.

### 5. Walk the checklist

Read the chosen smoke-test file. For each `- [ ]` item:

- Use `mcp__tauri-mcp__query_page(mode='find_element', ...)` or `mode='map'` to locate the target
- Use `mcp__tauri-mcp__click` (by ref or text selector) and `mcp__tauri-mcp__type_text` to drive interactions
- Use `mcp__tauri-mcp__take_screenshot` to verify visible state changes
- Mark pass/fail in your running tally — do not edit the checklist file

`execute_js` is BLOCKED under the strict CSP (CLAUDE.md L124). Anything that would have called it must use the bridge's native tools.

### 6. Signal completion

Always notify the user even if they're not watching the terminal. Toast injection is no longer available (CSP) — use macOS notification:

```bash
osascript -e 'display notification "All tests passed" with title "Flopsy Smoke Tests" sound name "Glass"'
```

On failure, swap the message to "FAILED — see chat for details" with the same Glass sound.

### 7. Report

Concise — one section per stage of the checklist:

- Stage N: K/L passed. (failures listed as `- item — one-sentence what went wrong`).

End with a single PASSED or FAILED line.

## Gotchas

- The MCP bridge is gated behind a cargo feature, NOT debug_assertions. Plain `cargo build` won't compile the bridge in.
- Tools work whether or not the Flopsy window has OS focus — don't worry about activation.
- `withGlobalTauri: true` is set so the bridge's init script can access `window.__TAURI__`. Don't assume CSP fully hides the IPC surface.
- Backend not running silently breaks every UI feature that fetches data. Always do the step-2 check before walking the checklist.

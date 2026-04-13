# Models Screen Smoke Test

Run this after any change to `ModelsScreen`, `LibraryGrid`, `DiscoverGrid`,
`ModelCard`, or any of the supporting card components.

## Prereqs
- `./build-and-run.sh` has been run after the latest changes.
- Backend is up (the Tauri shell auto-spawns it).
- At least one model is installed locally.
- `/mcp` is connected to the Tauri MCP socket.

## Steps

1. **Open Models** — click the Models icon in the rail.
   - Library tab is active by default (or whichever the user was on last).
   - Installed models render grouped by architecture.
   - Storage breakdown popover toggles open on click and shows per-arch totals + free disk.

2. **Local model card** — click any installed model.
   - Page-takeover Model Card opens.
   - Metadata block shows architecture, type, format, size, repo id.
   - Action panel shows "Load model" + "Delete from disk" buttons.
   - README renders (or is silently absent).
   - Example gallery renders (or shows placeholder).
   - Press `Escape` — returns to Library Grid with the previously-clicked
     card focused (focus restoration).

3. **Discover tab** — click the Discover tab.
   - Filter sidebar visible: Source, Architecture, Compatibility.
   - Result grid populated.
   - Each filter facet shows a `(N)` count.

4. **Filter interaction** — uncheck `huggingface` source.
   - Result count drops; HF cards disappear.
   - Re-check it; results return.

5. **Architecture filter** — check `SDXL` only.
   - Results filter to SDXL family.
   - Other arch counts update.

6. **Search** — type a known model name into the search bar.
   - After ~400ms debounce, results refresh from live HF/Civitai search.
   - Clear the search; merged list returns.

7. **Discover model card** — click a Discover result.
   - Model Card opens.
   - If the model is already local, the action panel shows "Load model".
   - Otherwise it shows variant picker + "Download".
   - Trigger words (if Civitai LoRA) render as clickable chips.
   - Press `Escape` — returns to Discover Grid.

8. **Keyboard tab switch** — click any non-input area, then press `]`.
   - Tabs flip from Discover → Library.
   - Press `[` — flips back.

9. **Input-guard** — focus the search bar, press `]`.
   - Tab does NOT switch.
   - `]` is typed into the input.

10. **Empty filter state** — apply a filter combination with no results.
    - Empty state with "Reset filters" button appears.
    - Clicking Reset restores defaults.

## Pass criteria
- All 10 steps pass without console errors.
- No CSP violations in DevTools.
- Sticky action panel stays in view as the README scrolls.

## Completion signal
Fire a macOS notification — green sound on pass, red on fail. Skip the in-app
toast (the strict CSP blocks `execute_js`-based injection):

```bash
# pass
osascript -e 'display notification "Models screen smoke test passed" with title "Flopsy" sound name "Glass"'
# fail
osascript -e 'display notification "Models screen smoke test FAILED" with title "Flopsy" sound name "Basso"'
```

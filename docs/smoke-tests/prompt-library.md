# Prompt Library — Smoke Tests

Manual verification checklist for each stage. Run with `./build-and-run.sh`.

## Completion Signal

When running smoke tests via Tauri MCP, always signal completion so the user doesn't have to watch the terminal:

1. **In-app toast** — inject a green banner via `execute_js`:
```js
(() => {
  const toast = document.createElement('div');
  toast.textContent = '\u2705 Smoke tests complete — all passed';
  Object.assign(toast.style, {
    position: 'fixed', top: '16px', left: '50%', transform: 'translateX(-50%)',
    background: '#22c55e', color: '#fff', padding: '12px 24px', borderRadius: '8px',
    fontSize: '14px', fontWeight: '600', zIndex: '99999',
    boxShadow: '0 4px 12px rgba(0,0,0,0.3)',
    transition: 'opacity 0.5s', opacity: '1'
  });
  document.body.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; setTimeout(() => toast.remove(), 500); }, 5000);
})();
```

2. **macOS notification** — plays the Glass sound:
```bash
osascript -e 'display notification "All tests passed" with title "Flopsy Smoke Tests" sound name "Glass"'
```

Use red (`#ef4444`) background and "FAILED" text if any test fails.

---

## Stage 1: Variables + Autocomplete

### Variable CRUD

- [ ] Open Library tab (`Cmd+4`). Empty state shows "Name once, reuse everywhere."
- [ ] Click "Create your first variable". A variable `my_variable` with two values appears and is selected.
- [ ] Rename to `subject`. Change values to `cat`, `dog`, `bird`.
- [ ] Create a second variable. Search filter narrows the list.
- [ ] Delete the second variable via the Delete button + confirmation.

### Autocomplete

- [ ] Switch to Generate tab (`Cmd+1`). Placeholder says `(type $ to use variables)`.
- [ ] Type `a $sub` in the prompt bar. Autocomplete dropdown appears.
- [ ] Press `Enter` or `Tab` to accept — text becomes `a $subject`.
- [ ] Click the `$` pill button — a `$` is inserted at cursor and dropdown opens.

### Keyboard accessibility

- [ ] Tab-focus to the prompt textarea. Type `$`. Dropdown opens.
- [ ] Arrow Down / Arrow Up — selection moves.
- [ ] Tab — inserts the selected variable.
- [ ] Escape — closes the dropdown without inserting.

### Variable expansion (requires a loaded model)

- [ ] With `$subject` in the prompt, click Generate.
- [ ] Check Console tab or backend logs for `Expanded prompt: 'a $subject' -> 'a cat'` (or dog/bird).
- [ ] Open Gallery — the entry's prompt shows the expanded value, not `$subject`.

### Edge cases

- [ ] Type an unknown variable `$nonexistent` — no autocomplete match, generates without error (passes through literally or logs a warning).
- [ ] Negative prompt field does NOT show autocomplete when typing `$` (by design — `<input>` limitation).

---

## Stage 2: Saved Prompts + Rename Cascade

### Save and load

- [ ] Create variable `subject = [cat, dog, bird]`.
- [ ] In Generate tab, type `a $subject in a garden`, select a model. Click Save preset.
- [ ] Switch to Library > Saved Prompts sub-tab. Entry appears with colored `$subject` in preview.
- [ ] Click the copy button. Paste elsewhere — contains `a $subject in a garden` (raw template, not expanded).
- [ ] Clear the prompt bar. Click "Load into Generate" — switches tabs and fills prompt + settings.

### Rename cascade

- [ ] Rename `$subject` to `$character` with cascade checked.
- [ ] Verify the saved prompt's text is now `a $character in a garden`.

### Orphan warning

- [ ] Delete the variable. The saved prompt still exists.
- [ ] The delete confirmation dialog warns about the saved prompt reference.

---

## Stage 3: Pinning

### Pin a variable value

- [ ] Create `$subject = [cat, dog, bird]`.
- [ ] In the prompt bar, type `$subject=`. Dropdown shows `cat`, `dog`, `bird`.
- [ ] Pick `dog`. Prompt reads `$subject=dog`.
- [ ] Generate. Backend log shows expansion used `dog` (not random). Gallery entry confirms.

### Unpin

- [ ] Remove the `=dog` part so prompt is just `$subject`.
- [ ] Generate again — random pick resumes (could be any of cat/dog/bird).

---

## Stage 4: Import / Export

### Round-trip

- [ ] Create a few variables (and saved prompts if Stage 2 is done).
- [ ] Click Export. Save to `~/Desktop/test-library.json`. Verify the JSON contents look correct.
- [ ] Delete all variables and prompts via the UI.
- [ ] Click Import, select the file, confirm "Replace". All entries reappear.

### Merge mode

- [ ] Create one variable, then import the same file in "Merge" mode.
- [ ] Verify conflict handling (e.g., suffixed names like `subject_2`).

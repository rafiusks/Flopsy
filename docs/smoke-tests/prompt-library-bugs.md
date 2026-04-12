# Prompt Library — Smoke Test Bug Report

**Date:** 2026-04-12
**Tested against:** `build-and-run.sh` debug build, macOS / Apple Silicon

---

## Stage 1: Variables + Autocomplete

### Passed (12/13)

All core functionality works: variable CRUD, `$` autocomplete trigger, keyboard navigation (Arrow Up/Down, Tab to accept), variable expansion during generation, unknown `$variable` passthrough, and negative-prompt autocomplete suppression.

### Unclear (1)

**Escape key in autocomplete dropdown** — Pressing Escape closes the dropdown, but it's unclear whether the focus returns correctly to the textarea in all cases. Needs a second look but not a blocker.

---

## Stage 2: Saved Prompts + Rename Cascade

### Passed

- Create variable `$subject`, type prompt `a $subject in a garden`, save preset — works.
- Saved prompt appears in Library > Saved Prompts with colored `$subject` reference.
- Copy button produces raw template text (`a $subject in a garden`).
- "Load into Generate" switches tabs and fills prompt + settings correctly.

### Bug 1: Rename cascade does not update saved prompts

**Severity:** High
**Smoke test:** Stage 2 → "Rename `$subject` to `$character` with cascade checked. Verify the saved prompt's text is now `a $character in a garden`."
**Result:** FAIL — saved prompt text remains `a $subject in a garden` after rename.

**Root cause:** The frontend rename path calls `PATCH /api/library/variables/{id}` with `{ name: "character" }`. The server route (`server.py` line 228) dispatches to `LibraryManager.update_variable()`, which updates the variable's name field but **does not touch saved prompts**.

Meanwhile, `LibraryManager.rename_variable()` (library.py line 277) has full cascade logic — it compiles a word-boundary regex, rewrites `$old_name` → `$new_name` in every saved prompt's `prompt` and `negative_prompt` fields, and returns a `RenameResult` listing affected prompt IDs. But **no server route ever calls it**. The method is dead code.

**Fix outline:**

1. **Backend** — Add a dedicated rename route, e.g.:
   ```
   POST /api/library/variables/{var_id}/rename
   Body: { "new_name": "character", "cascade": true }
   ```
   This route should call `library.rename_variable(old_name, new_name, cascade=cascade)`.

2. **Frontend** — In `useLibrary.ts`, detect when the PATCH payload includes a `name` change and call the rename endpoint instead of the generic update. Alternatively, add a separate `renameVariable(id, newName, cascade)` function.

3. **UI** — When renaming, show a confirmation if saved prompts reference the variable (the `RenameResult.updated_prompt_ids` list tells you how many were affected).

---

### Bug 2: Delete confirmation has no orphan warning

**Severity:** Medium
**Smoke test:** Stage 2 → "Delete the variable. The delete confirmation dialog warns about the saved prompt reference."
**Result:** FAIL — confirmation just says "Delete $character?" with no mention of saved prompts that use it.

**Root cause:** `VariableEditor.tsx` line 182 renders a static confirmation message (`Delete ${selected.name}?`). It has no access to saved prompts and doesn't check for references. The backend `delete_variable()` also doesn't return or check reference counts.

**Fix outline:**

1. **Backend** — Before deleting, scan saved prompts for `$variable_name` references (same regex as rename cascade). Either:
   - Return the count/list in the DELETE response, or
   - Add a `GET /api/library/variables/{id}/references` endpoint the frontend can call before confirming.

2. **Frontend** — Pass saved prompts (or a reference-check function) to `VariableEditor`. When the user clicks Delete, check for references and show a warning like: "This variable is used in 1 saved prompt. Deleting it will leave orphan `$character` references."

---

## Stage 3: Pinning

### Passed (4/4)

All core pinning functionality works: typing `$subject=` triggers value autocomplete (shows cat, dog, bird), selecting "dog" fills `$subject=dog`, generation uses the pinned value (backend log: `Expanded prompt: '$subject' -> 'dog'`), and gallery entry shows the expanded value ("dog") not the raw template. Removing the `=dog` suffix restores random selection (next generation picked "cat").

### UX Issue 1: No validation of pinned values

**Severity:** Low
**Observation:** Typing `$subject=pineapple` (a value not in the variable's list) is silently accepted and sent to the backend as-is. The backend's `expand_prompt_variables()` uses the pinned value literally without checking it against the variable's values list. This is confirmed by an explicit test case (`test_expand_prompt_variables_pin_value_not_in_list`), so it appears intentional.

**Trade-off:** This gives power users flexibility (pin any ad-hoc value without editing the variable), but typos go completely unnoticed. A user pinning `$subject=dgo` instead of `dog` would get no feedback.

**Possible improvements:**

1. **Soft warning** — If the pinned value doesn't match any known value, tint the `=value` portion in the prompt bar (e.g., orange underline) so the user can see it's non-standard. No blocking — just a visual hint.
2. **Autocomplete filtering** — Already partially there: the dropdown filters as you type after `=`. Could add a "custom value" footer item when the typed text doesn't match anything.

### UX Issue 2: No visual indication that a pin is active

**Severity:** Low
**Observation:** A pinned prompt (`$subject=dog`) and an unpinned one (`$subject`) look identical in the prompt bar apart from the raw text. There's no badge, highlight, color change, or other visual cue distinguishing a pinned variable from an unpinned one. Users have to read the text carefully to know whether a pin is in effect.

**Possible improvements:**

1. **Inline styling** — Render `$subject=dog` with the variable name in one color and the `=dog` pin portion in a contrasting accent color (e.g., the variable in purple, the pin value in green). This would require switching from a plain `<textarea>` to a styled overlay or contentEditable approach.
2. **Pin indicator pill** — Show a small pill/badge above or below the prompt bar listing active pins (e.g., `subject → dog`) that can be clicked to remove the pin. Simpler than inline styling and doesn't require changing the textarea.

---

## Summary

| Stage | Test Case | Status | Bug # |
|-------|-----------|--------|-------|
| 1 | Variable CRUD | PASS | — |
| 1 | Autocomplete trigger & keyboard nav | PASS | — |
| 1 | Variable expansion | PASS | — |
| 1 | Edge cases (unknown var, neg-prompt) | PASS | — |
| 1 | Escape key behavior | UNCLEAR | — |
| 2 | Save / load preset | PASS | — |
| 2 | Copy raw template | PASS | — |
| 2 | Rename cascade updates saved prompts | **FAIL** | 1 |
| 2 | Delete orphan warning | **FAIL** | 2 |
| 3 | Pin autocomplete dropdown | PASS | — |
| 3 | Pinned generation uses exact value | PASS | — |
| 3 | Gallery shows expanded value | PASS | — |
| 3 | Unpin restores random selection | PASS | — |
| 3 | Pin value validation | **NOTE** | UX 1 |
| 3 | Visual pin indicator | **NOTE** | UX 2 |

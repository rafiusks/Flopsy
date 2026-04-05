# Review: Gallery Component UX/UI

**Panel:** End-User Advocate, UX Designer, Frontend Developer
**Review mode:** Deep review loop (5 rounds, read-only)
**Date:** 2026-04-05
**Artifact:** `src/components/Gallery.tsx` + gallery CSS in `src/styles.css` (lines 2509–2800)
**Patch reference:** `gallery-review-diff.patch` (in repo root) contains a complete implementation of all findings below

---

## Summary

The Gallery component is functional but has significant accessibility, keyboard navigation, and state management gaps. The 5-round deep review identified **21 findings** (8 Major, 11 Minor, 2 Suggestions) across three expert perspectives. The most critical theme: the lightbox overlay has zero keyboard support and no ARIA semantics — it's completely inaccessible without a mouse.

---

## Findings

All findings are listed below by severity. Each includes the affected file(s), the specific problem, and what the fix should look like. Findings are **not applied** — this is a spec for Claude Code to implement.

### Major

#### F1 — Lightbox has no keyboard navigation
**File:** `Gallery.tsx`
**Panelist:** Frontend Developer (Round 1)
**Problem:** The lightbox overlay has no keydown handler. Escape doesn't close it, arrow keys don't navigate between images. Users must click the backdrop or Close button — impossible for keyboard-only users.
**Fix:** Add a `useEffect` keydown handler when `selected` is non-null:
- `Escape` → close lightbox
- `ArrowLeft` → navigate to previous image (wrap around)
- `ArrowRight` → navigate to next image (wrap around)

Extract `closeLightbox()` and `navigateLightbox(direction)` as `useCallback` functions. `navigateLightbox` should also clear `submitError` and `pendingAction` state (see F8, F12).

#### F2 — Lightbox has no ARIA dialog semantics
**File:** `Gallery.tsx`
**Panelist:** Frontend Developer (Round 1)
**Problem:** The `.gallery__detail` div has no `role`, no `aria-modal`, no `aria-label`. Screen readers don't know it's a dialog. The overlay backdrop has no `role="presentation"`.
**Fix:** On `.gallery__detail`:
```jsx
role="dialog"
aria-modal="true"
aria-label={`Image: ${selected.prompt.slice(0, 60)}`}
ref={dialogRef}
tabIndex={-1}
```
On `.gallery__overlay`: `role="presentation"`.

#### F3 — No focus management in lightbox
**File:** `Gallery.tsx`
**Panelist:** Frontend Developer (Round 1)
**Problem:** Opening the lightbox doesn't move focus into it. Closing doesn't return focus to the gallery card that opened it. Focus stays wherever it was in the grid, behind the overlay.
**Fix:**
- Add `triggerRef = useRef<HTMLButtonElement | null>(null)` to track which card opened the lightbox
- On open: store `e.currentTarget` in `triggerRef`, then focus the dialog via `dialogRef`
- On close: call `triggerRef.current?.focus()` inside `requestAnimationFrame`
- Add a `useEffect` that focuses `dialogRef.current` when `selected` changes

#### F4 — No focus trap in lightbox dialog
**File:** `Gallery.tsx`
**Panelist:** Frontend Developer (Round 2)
**Problem:** Even with focus moved into the dialog, Tab key escapes to elements behind the overlay. `aria-modal="true"` requires focus containment per WAI-ARIA Authoring Practices.
**Fix:** Add Tab key handling to the keydown handler. When Tab is pressed:
1. Query all focusable elements inside `dialogRef.current`
2. If Shift+Tab on first element (or dialog itself) → focus last element
3. If Tab on last element → focus first element

Helper function needed:
```tsx
function getFocusableElements(container: HTMLElement): HTMLElement[] {
  return Array.from(
    container.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )
  );
}
```

#### F5 — No prev/next navigation buttons in lightbox
**File:** `Gallery.tsx`
**Panelist:** UX Designer (Round 1)
**Problem:** The only way to browse between images is arrow keys (once F1 is implemented). Mouse/touch users have no clickable prev/next affordance.
**Fix:** Add two buttons inside `.gallery__detail-img-wrap` (only when `entries.length > 1`):
```jsx
<button className="gallery__nav-btn gallery__nav-btn--prev"
  onClick={() => navigateLightbox(-1)} aria-label="Previous image">‹</button>
<button className="gallery__nav-btn gallery__nav-btn--next"
  onClick={() => navigateLightbox(1)} aria-label="Next image">›</button>
```
**CSS needed** (new classes — see F7):
- `.gallery__nav-btn`: `position: absolute; top: 50%; transform: translateY(-50%); z-index: 2; width: 40px; height: 40px; border: none; border-radius: 50%; background: rgba(0,0,0,0.55); backdrop-filter: blur(4px); color: #fff; font-size: 1.5rem; cursor: pointer`
- `.gallery__nav-btn--prev`: `left: 8px`
- `.gallery__nav-btn--next`: `right: 8px`

#### F6 — Gallery cards force square crop on all images
**File:** `src/styles.css` (line 2558)
**Panelist:** UX Designer (Round 2)
**Problem:** `.gallery__card-img` has `aspect-ratio: 1; object-fit: cover`. With aspect ratio presets (16:9, 4:3, 3:2), generated images lose significant content — a 16:9 image loses ~44% when cropped to square.
**Fix:** Change `aspect-ratio: 1` to `aspect-ratio: 4 / 3` on both `.gallery__card-img` and `.gallery__card-missing`. This preserves more content from landscape/portrait images while keeping a clean grid.

#### F7 — Missing CSS for 6 new element classes
**File:** `src/styles.css`
**Panelist:** Frontend Developer (Round 2)
**Problem:** Implementing findings F1–F5 and F10 introduces new elements with classes that have no CSS rules: `.gallery__nav-btn`, `.gallery__nav-btn--prev`, `.gallery__nav-btn--next`, `.gallery__position`, `.gallery__error-text`, `.gallery__retry-btn`. They'll render unstyled.
**Fix:** Add the following CSS blocks before the Queue Panel section in `styles.css`:

```css
/* Navigation buttons */
.gallery__nav-btn { /* see F5 for full spec */ }
.gallery__nav-btn:hover { background: rgba(0,0,0,0.8); }
.gallery__nav-btn--prev { left: 8px; }
.gallery__nav-btn--next { right: 8px; }

/* Position indicator */
.gallery__position {
  font-size: 0.72rem; color: rgba(255,255,255,0.7);
  margin-right: auto; font-variant-numeric: tabular-nums;
}

/* Error & retry states */
.gallery__error-text { color: var(--red, #ef4444); font-size: 0.85rem; }
.gallery__retry-btn {
  padding: 8px 20px; background: var(--accent-subtle);
  border: 1px solid var(--accent); border-radius: var(--radius-sm, 6px);
  color: var(--accent); font-size: 0.85rem; font-weight: 600; cursor: pointer;
}
.gallery__retry-btn:hover { background: var(--accent); color: var(--text-primary); }

/* Toolbar pending state */
.gallery__toolbar-btn--pending {
  display: inline-flex; align-items: center; gap: 4px; pointer-events: none;
}
.gallery__toolbar-btn .gallery__spinner {
  width: 12px; height: 12px; border-width: 1.5px; vertical-align: middle;
}
```

#### F8 — Post-processing buttons have no pending/loading state
**File:** `Gallery.tsx`
**Panelist:** End-User Advocate (Round 2)
**Problem:** Clicking "2x", "Fix Faces", or "Enhance" fires `submitJob` but the button shows no feedback — no spinner, no disabled state. Users can't tell if their click registered and may click again, queueing duplicate jobs.
**Fix:**
1. Add `const [pendingAction, setPendingAction] = useState<string | null>(null)`
2. In each handler (`handleUpscale`, `handleFaceRestore`, `handleEnhance`):
   - Guard: `if (pendingAction) return` (prevent concurrent submissions)
   - Set `setPendingAction("upscale-2")` (or `"face-restore"`, `"enhance"`) before `try`
   - Set `setPendingAction(null)` in `finally`
3. In JSX, each toolbar button should:
   - Add `disabled={!submitJob || !!pendingAction}` (disable all while any action pending)
   - Show inline spinner when `pendingAction` matches its key: `{pendingAction === "upscale-2" ? <span className="gallery__spinner" /> : "2x"}`
   - For "Fix Faces" and "Enhance", show text alongside spinner: `<><span className="gallery__spinner" /> Fixing…</>`

### Minor

#### F9 — No error handling on gallery load failure
**File:** `Gallery.tsx` (line 30)
**Panelist:** End-User Advocate (Round 1)
**Problem:** The initial `api.getGallery()` call has `.catch(() => {})` — errors are silently swallowed. If the backend is down, users see infinite "Loading gallery..." with no way to recover.
**Fix:**
1. Add `const [loadError, setLoadError] = useState<string | null>(null)`
2. Replace `.catch(() => {})` with `.catch((err) => setLoadError(err.message))`
3. Add an error state render path (between `loading` and `entries.length === 0` checks) showing the error message and a "Retry" button

#### F10 — No position indicator in lightbox
**File:** `Gallery.tsx`
**Panelist:** UX Designer (Round 1)
**Problem:** When browsing images in the lightbox, there's no indication of where you are in the gallery. Users don't know if there are more images in either direction.
**Fix:** Add a `<span className="gallery__position">{selectedIdx + 1} / {entries.length}</span>` inside `.gallery__img-toolbar`, with `margin-right: auto` to push it left. Compute `selectedIdx` from `entries.findIndex(e => e.id === selected.id)`.

#### F11 — `isOpen` missing from refreshTrigger effect dependency array
**File:** `Gallery.tsx` (line 38)
**Panelist:** Frontend Developer (Round 2)
**Problem:** The effect body uses `isOpen` but the dep array is `[refreshTrigger]` only. If `refreshTrigger` changes while the gallery tab is inactive, a fetch fires unnecessarily.
**Fix:** Change `[refreshTrigger]` to `[isOpen, refreshTrigger]`.

#### F12 — `pendingAction` not cleared when navigating between lightbox images
**File:** `Gallery.tsx`
**Panelist:** End-User Advocate (Round 3)
**Problem:** If user clicks "2x" on image A then navigates to image B with arrow keys before the action completes, `pendingAction` stays set. On image B, no button shows a spinner (the key doesn't match), but ALL toolbar buttons are disabled. User sees grayed-out buttons with no explanation.
**Fix:** Clear `pendingAction` (and `submitError`) inside `navigateLightbox`:
```tsx
setSubmitError(null);
setPendingAction(null);
```

#### F13 — Delete failure only logged to console
**File:** `Gallery.tsx` (line 77)
**Panelist:** End-User Advocate (Round 3)
**Problem:** `handleDelete` catches errors with `console.error` but shows no user-facing message. User confirms deletion, nothing happens, no explanation.
**Fix:** Replace `console.error("Delete failed:", e)` with `setSubmitError(err instanceof Error ? err.message : "Failed to delete image")`.

#### F14 — Error messages not announced to screen readers
**File:** `Gallery.tsx` (line 177)
**Panelist:** Frontend Developer (Round 3)
**Problem:** The `submitError` div has no `role="alert"` or `aria-live`. Screen readers won't announce when a post-processing action or deletion fails.
**Fix:** Change `<div className="gallery__result-error">` to `<div className="gallery__result-error" role="alert">`.

#### F15 — `openLightbox` doesn't clear `pendingAction`
**File:** `Gallery.tsx`
**Panelist:** Frontend Developer (Round 4)
**Problem:** Same class of bug as F12, but via close→reopen path. If user starts an upscale on image A, closes lightbox, opens image B before the async resolves, `pendingAction` is still set. All buttons on image B are disabled.
**Fix:** Add `setPendingAction(null)` to `openLightbox` alongside the existing `setSubmitError(null)`.

#### F16 — Lightbox image `alt` text can be extremely long
**File:** `Gallery.tsx` (line 111)
**Panelist:** Frontend Developer (Round 4)
**Problem:** `alt={selected.prompt}` can be 200+ characters. Screen readers read the entire alt text when navigating to the image. The full prompt is already displayed in the metadata section below.
**Fix:** Truncate to ~80 characters: `alt={selected.prompt.length > 80 ? selected.prompt.slice(0, 77) + "…" : selected.prompt}`

#### F17 — Grid card `alt` text also not truncated
**File:** `Gallery.tsx` (line 217)
**Panelist:** Frontend Developer (Round 5)
**Problem:** Same as F16 but for grid thumbnails. Screen readers navigating the grid read full prompts for every card.
**Fix:** Apply same truncation: `alt={entry.prompt.length > 80 ? entry.prompt.slice(0, 77) + "…" : entry.prompt}`

#### F18 — Clipboard copy silently swallows errors
**File:** `Gallery.tsx` (line 169)
**Panelist:** End-User Advocate (Round 1)
**Problem:** `navigator.clipboard.writeText(String(selected.seed))` has no `.catch()`. If the clipboard API fails (e.g., user hasn't granted permission), the promise rejection is unhandled.
**Fix:** Add `.catch(() => {})` at minimum, or ideally show brief feedback (e.g., a toast or temporary "Copied!" / "Failed" label).

### Suggestions

#### F19 — Lightbox vertical layout wastes space for portrait images
**File:** `Gallery.tsx`, `src/styles.css`
**Panelist:** UX Designer (Round 2)
**Problem:** The image-on-top, metadata-below layout works well for landscape/square images but portrait (9:16) images consume most of `max-height: 60vh`, pushing metadata below the fold.
**Suggestion:** Consider a responsive layout that switches to side-by-side when the selected image is portrait-oriented. Can be deferred — the current layout is functional.

#### F20 — Replace `window.confirm()` with themed confirmation dialog
**File:** `Gallery.tsx` (line 71)
**Panelist:** UX Designer (Round 1)
**Problem:** The native browser confirm dialog breaks the dark theme. Functional but visually jarring.
**Suggestion:** Build a small `<ConfirmDialog>` component matching the app's visual language. Reusable for future destructive actions. Not critical — `window.confirm` works.

#### F21 — "Strength" label incorrect
**File:** `Gallery.tsx` (line 166)
**Panelist:** End-User Advocate (Round 1)
**Problem:** The metadata tag reads `Strength {selected.guidance_scale}`. The correct term for Stable Diffusion's guidance_scale parameter is "CFG" (Classifier-Free Guidance).
**Fix:** Change `Strength` to `CFG`.

**Note:** On re-reading the current code, line 166 already says `CFG {selected.guidance_scale}`. This finding was based on an earlier version and may already be resolved. Verify before implementing.

---

## Action Plan for Claude Code

### Implementation order

These are grouped into logical batches. Each batch can be a single commit.

**Batch 1 — Keyboard & ARIA foundation** (F1, F2, F3, F4)
- Add `useRef` for `triggerRef` and `dialogRef`
- Add `useCallback` for `openLightbox`, `closeLightbox`, `navigateLightbox`
- Add unified `useEffect` keydown handler (Escape, ArrowLeft, ArrowRight, Tab focus trap)
- Add `useEffect` to focus dialog on open
- Add ARIA attributes to lightbox overlay and dialog
- Update gallery card `onClick` to pass `e.currentTarget` to `openLightbox`
- Update all close/remix calls to use `closeLightbox()` instead of `setSelected(null)`

**Batch 2 — Visual navigation + error states** (F5, F7, F9, F10)
- Add prev/next navigation buttons inside `.gallery__detail-img-wrap`
- Add position indicator to toolbar
- Add `loadError` state with error UI and retry button
- Add all new CSS classes to `styles.css`

**Batch 3 — Loading states + state cleanup** (F8, F11, F12, F13, F14, F15)
- Add `pendingAction` state
- Update all post-processing handlers with pending guards + try/finally
- Update toolbar buttons with conditional spinner + disabled logic
- Fix `isOpen` dependency array
- Clear `pendingAction` in `navigateLightbox` and `openLightbox`
- Surface delete errors to user
- Add `role="alert"` to error div

**Batch 4 — Polish** (F6, F16, F17, F18, F21)
- Change grid thumbnail aspect ratio from 1:1 to 4:3
- Truncate `alt` text on lightbox and grid images
- Add `.catch(() => {})` to clipboard call
- Verify/fix CFG label

### Testing checklist

- [ ] Open lightbox → press Escape → lightbox closes, focus returns to the card
- [ ] Open lightbox → press ArrowRight repeatedly → wraps from last to first image
- [ ] Open lightbox → Tab through all buttons → focus stays inside dialog, wraps at boundaries
- [ ] Open lightbox → click prev/next arrows → navigates correctly, position indicator updates
- [ ] Click "2x" upscale → button shows spinner, all other buttons disabled → on resolve, buttons re-enable
- [ ] Click "2x" → arrow to next image → buttons are NOT disabled on the new image
- [ ] Kill backend → switch to Gallery tab → error message appears with Retry button
- [ ] Click Retry → gallery loads normally
- [ ] Click Delete → confirmation dialog appears → Cancel does nothing → OK deletes and closes lightbox
- [ ] Gallery grid cards show 4:3 thumbnails, not square
- [ ] Screen reader: lightbox announced as dialog, error messages announced as alerts

### Cross-reference with UX assessment

Items from `2026-04-05-ux-assessment.md` that this review covers:

| UX Assessment ID | Status | Gallery Review Finding |
|---|---|---|
| GA1 — No deletion confirmation | Already in current code (`window.confirm`) | F20 suggests themed replacement |
| GA2 — Seed not copyable | Already in current code (Copy Seed button) | F18 adds error handling |
| GA3 — No "Remix" action | Already in current code (`onRemix` prop) | — |
| GA4 — Post-processing badge on cards | Not covered | Remains on UX assessment backlog |

### Remaining items NOT covered by this review

These are from the broader UX assessment and affect other components:

1. **Global `:focus-visible` styles** — One CSS rule, biggest single accessibility fix (UX assessment X1)
2. **QueuePanel `\u2715` unicode bug** — 3 locations (UX assessment Q1)
3. **QueuePanel ARIA roles + focus management** (UX assessment Q2, Q3)
4. **GenerateView `aria-label` on seed input and negative prompt toggle** (UX assessment G2, G3)
5. **Generate view loading state during generation** (UX assessment G1)
6. **`--text-muted` contrast ratio** (UX assessment X2)
7. **Hardcoded CSS colors** (UX assessment X3)

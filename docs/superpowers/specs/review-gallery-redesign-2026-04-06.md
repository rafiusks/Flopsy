# Review: Gallery Redesign Spec

**Panel:** End-User Advocate, Performance Engineer, Accessibility Specialist
**Mode:** Deep review loop (5 rounds max)
**Date:** 2026-04-06
**Artifact:** `/docs/superpowers/specs/2026-04-06-gallery-redesign.md`

## Loop Progression

| Round | Verdict | 🔴 | 🟠 | 🟡 | 🔵 |
|-------|---------|-----|-----|-----|-----|
| 1     | REVISE AND RESUBMIT | 0 | 4 | 4 | 4 |
| 2     | PASS WITH CONDITIONS | 0 | 0 | 5 | 3 |
| 3     | PASS WITH CONDITIONS | 0 | 0 | 4 | 3 |
| 4     | **PASS** | 0 | 0 | 1 | 3 |

## Final Review (Round 4)

### End-User Advocate
**Research context:**
- Masonry layouts are the standard for image browsing (Pinterest, Midjourney, Unsplash). Users expect left-to-right reading order with newest first.
- Page takeover detail views need clear "back" affordance — users panic if they can't find how to return to the grid.
- Scroll position restoration is critical for browse-and-return workflows — losing position is the #1 UX complaint in gallery apps.
- Hover overlays on desktop apps are effective for quick preview without context switch.

**Findings:**
- 🟡 The `useMemo` key `entries.map(e => e.id).join(',')` creates a string proportional to gallery size on every render. At the specified scale (<500 entries) this is negligible (~15KB), but if scale concerns arise later, switching to a version counter would be cleaner. No action needed now.
- 🔵 Consider adding a "Save to disk" button in the detail view for users who want to export without right-click. Deferred — native right-click-save and drag-to-desktop cover this adequately.

### Performance Engineer
**Research context:**
- Absolute positioning masonry requires DOM measurements and causes layout reflow. For <500 images, this is acceptable.
- The spec uses pre-known dimensions (entry.width/entry.height) to avoid measuring DOM elements — this eliminates the main performance bottleneck of traditional masonry.
- ResizeObserver debounced to 100ms with RAF alignment is a solid approach.
- CSS-only hover effects avoid React re-render overhead entirely.

**Findings:**
- 🔵 The spec now correctly scopes performance expectations (~500 images) and defers virtualization. The memo strategy with entry ID join is sound at this scale. No remaining concerns.

### Accessibility Specialist
**Research context:**
- WCAG 2.4.3 (Focus Order): DOM order and visual order are documented as nearly aligned, with chronological DOM order as the logical sequence.
- WCAG 2.4.7 (Focus Visible): `:focus-visible` outlines specified for both grid cards and detail view elements.
- Focus management for view transitions is well-specified: auto-focus on detail mount, focus restore on return with fallback.
- ARIA roles correctly separate interactive (`<button>`) from structural (`role="listitem"`) semantics.

**Findings:**
- 🔵 The position indicator in the detail view nav bar now has an accessible label ("Image 3 of 46"). The `aria-current="true"` usage is slightly unconventional for a position counter — `aria-label` alone on a `<span>` would be simpler and equally effective. Not blocking.
- 🔵 Arrow key grid navigation was explicitly deferred with rationale (Tab/Shift-Tab sufficient at this density). Acceptable — revisit if user testing surfaces complaints.

## Consensus & Verdict

**PASS.** The spec is ready for implementation.

All four Major findings from Round 1 have been resolved:
1. Missing dimension fallback — now has 1:1 fallback for invalid width/height
2. Scalability threshold — documented at ~500 images with virtualization as deferred upgrade path
3. ARIA roles — proper `role="list"` / `role="listitem"` structure with correct button nesting
4. Grid keyboard navigation — Tab/Shift-Tab strategy documented, arrow keys explicitly deferred with rationale

The spec now covers edge cases (missing dimensions, last-image deletion, narrow windows, focus restoration after delete), performance guardrails (memo strategy, RAF-aligned relayout, CSS-only hover), and accessibility throughout (ARIA roles, focus management, screen reader announcements, keyboard parity for overlays).

## What Changed Along the Way

**Round 1 (4 Major fixes):** Added fallback for missing/invalid image dimensions. Added scalability note with ~500 image threshold. Added full ARIA roles section for the masonry grid (role="list"/role="listitem", focus indicators, DOM order rationale). Added keyboard focus management for detail view (focus on mount, restore on return, fallback for deleted cards). Added image loading placeholder strategy. Added RAF alignment for resize relayout.

**Round 2 (5 Minor fixes):** Added narrow window responsive behavior for detail view (vertical stacking below 700px). Refined memo key from `entries.length` to entry IDs. Added `<article>` with `aria-label` for detail view. Added `aria-live` announcement for seed copy. Added `aria-label` for prev/next buttons. Documented native lazy loading behavior for above-fold images.

**Round 3 (4 Minor fixes):** Fixed ARIA role conflict — changed from `<button role="listitem">` to `<div role="listitem">` wrapping `<button>`. Refined memo key to use entry IDs. Added detail view image alt text. Documented CSS-only hover (no React state). Noted drag-to-desktop / right-click-save compatibility. Clarified delete uses `window.confirm()` with custom modal as future polish.

**Round 4 (1 Minor, accepted):** Added `refreshTrigger` behavior during detail view (entries update, position counter updates). Added accessible position indicator in detail nav bar.

## Action Items

1. During implementation, verify that `GalleryEntry.width` and `GalleryEntry.height` are always populated by the backend — the fallback handles edge cases but shouldn't be the norm
2. After implementation, test scroll position restoration with 100+ entries to confirm it works reliably across sidebar toggle + window resize scenarios
3. Future polish: replace `window.confirm()` with a custom confirm dialog matching the app's design language
4. Future polish: if gallery grows beyond ~500 entries, evaluate `masonic` or `react-virtuoso` for windowed rendering
5. Future polish: arrow key grid navigation (roving tabindex) if user testing indicates Tab navigation is insufficient

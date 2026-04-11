# Gallery Redesign — Masonry Grid + Detail View

**Date:** 2026-04-06
**Scope:** Gallery component rewrite — masonry layout, page takeover detail view, hover overlays
**Goal:** Replace the uniform 4:3 grid with a Midjourney-style masonry layout that respects native aspect ratios, and replace the modal lightbox with a full page takeover detail view.

---

## Current State

The gallery (`src/components/Gallery.tsx`) uses:
- CSS Grid with `auto-fill, minmax(200px, 1fr)` — uniform columns
- All images forced to `aspect-ratio: 4/3` via `object-fit: cover` — crops non-4:3 images
- Modal overlay lightbox (`.gallery__overlay`) — dims the grid, shows detail at 800px max-width
- Post-processing toolbar overlaid on the lightbox image (upscale 2x/4x/8x, face restore, enhance)
- Keyboard nav: Escape close, Arrow left/right navigate, Tab focus trapping

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Layout engine | JS-computed column placement | Correct left-to-right-then-down ordering for chronological gallery. CSS `columns` flows wrong direction. CSS `masonry` not production-ready. |
| Column count | Responsive breakpoints: 4 cols >1200px, 3 cols >800px, 2 cols <800px | Balances density with readability across screen sizes |
| Gap | 6px | Small enough for density, large enough to distinguish images. Matches Flopsy's design language. |
| Border radius | 4px (`var(--radius-sm)`) | Subtle rounding, consistent with existing card styling |
| Image sizing | Native aspect ratio | No cropping. Each image renders at its actual proportions. Heights vary per image. |
| Hover overlay | Prompt + key params (model, dims, steps) | Helps find specific generations without opening detail view |
| Detail view | Page takeover (replaces grid) | Maximizes image viewing area. Simpler than panel layout. |
| Detail layout | Image left (black bg, contain) + info panel right (320px max) | Standard image viewer layout. Info panel scrolls independently if needed. |
| Navigation | Back button + prev/next + keyboard (Escape, ←/→) | Preserves existing keyboard nav. Back returns to grid at saved scroll position. |

---

## Masonry Grid

### Layout Algorithm

The masonry uses a "shortest column" placement strategy:

1. Determine column count from container width (breakpoints: 2/3/4 columns)
2. Initialize an array of column heights, all starting at 0
3. For each image in chronological order (newest first):
   a. Find the column with the smallest height
   b. Position the image at `(columnIndex * columnWidth, columnHeight)` using absolute positioning
   c. Add the image's rendered height + gap to that column's total
4. Set the container height to the tallest column

This produces left-to-right reading order (newest images start top-left) while packing images efficiently.

### Fallback for Missing Dimensions

If `entry.width` or `entry.height` is 0, undefined, or otherwise invalid, fall back to a 1:1 aspect ratio (`renderedHeight = columnWidth`). This prevents NaN/Infinity from breaking the layout for legacy entries or corrupted metadata.

### Scalability Note

The current design is appropriate for personal galleries up to ~500 images. The O(n) layout pass and n absolutely-positioned DOM nodes are acceptable at this scale. If the gallery grows beyond ~500 entries, the grid should be refactored to use windowed rendering (e.g., `react-virtuoso` or `masonic`). This is explicitly deferred — do not pre-optimize.

### Image Height Calculation

Each image's rendered height is derived from its metadata:

```
renderedHeight = (entry.height / entry.width) * columnWidth
```

`entry.width` and `entry.height` are already in `GalleryEntry` from the backend. No need to wait for image load — dimensions are known upfront. This means the layout can be computed before images load, preventing layout shifts.

Each card shows a neutral placeholder (matching the card background color) at the computed height while the image loads via `loading="lazy"`. This prevents empty white flashes and gives the grid its final shape immediately.

### Resize Handling

A `ResizeObserver` on the grid container triggers relayout when the container width changes (window resize, sidebar toggle). Debounced to 100ms to avoid thrashing. The relayout itself runs inside `requestAnimationFrame` to align with the browser's paint cycle and avoid partial-frame visual jank.

### Hover Overlay

Each card has an overlay that appears on hover with `opacity` transition (150ms):

```
┌─────────────────────┐
│                     │
│      (image)        │
│                     │
│  ┌─────────────────┐│
│  │ A mystical fo... ││  ← truncated prompt (2 lines max)
│  │ SDXL · 1024×1024││  ← model · dimensions · steps
│  └─────────────────┘│
└─────────────────────┘
```

Background: gradient from transparent to `rgba(0,0,0,0.75)` at bottom. Text in `--font-xs` / `--font-xxs`. Overlay covers bottom ~40% of the image.

The overlay is also shown when a card receives keyboard focus (`:focus-within`), not only on hover. This ensures keyboard users can preview metadata without opening the detail view.

### Accessibility (Masonry Grid)

- The grid container has `role="list"` and `aria-label="Image gallery, N images"`.
- Each card is a `<div role="listitem">` wrapping a `<button>`. The button is the interactive element; the listitem is the semantic container. This avoids the role conflict of a `<button>` with `role="listitem"`.
- Cards (the inner `<button>`) are natively focusable and activated by Enter/Space.
- DOM order matches chronological order (newest first). While absolute positioning means visual placement may differ slightly from DOM order due to shortest-column packing, the deviation is small (typically 0-1 positions) and the chronological DOM order is the logical reading order.
- Visible focus indicator: cards receive a 2px `var(--accent)` outline on `:focus-visible`, with 2px offset to avoid overlapping the image.
- Arrow key navigation within the grid is NOT implemented. Tab/Shift-Tab between cards is sufficient for a grid of this density. Arrow key grid navigation (roving tabindex) can be added later if user testing indicates need.

---

## Detail View (Page Takeover)

When an image is clicked, the grid unmounts and the detail view mounts in its place. No overlay, no modal — a full component swap.

### Layout

```
┌──────────────────────────────────────────────────────┐
│ ← Back to Gallery                    ← Prev  Next → │  ← top nav bar
├────────────────────────────────┬─────────────────────┤
│                                │ PROMPT              │
│                                │ A mystical forest   │
│                                │ with glowing...     │
│         (image, contain fit,   │                     │
│          black background)     │ MODEL    SIZE       │
│                                │ SDXL     1024×1024  │
│                                │ STEPS    CFG        │
│                                │ 25       7.5        │
│                                │ SEED     TIME       │
│                                │ 2847193📋 4.2s      │
│                                │                     │
│                                │ POST-PROCESSING     │
│                                │ [2x] [4x] [8x] [Faces] │
│                                │ [  Enhance (Face+4x)  ] │
│                                │                     │
│                                │ [Remix]    [Delete]  │
└────────────────────────────────┴─────────────────────┘
```

- **Image area** (left): `flex: 1`, black background, `object-fit: contain`. Image centered both axes. The `<img>` has `alt` set to the truncated prompt text and is not wrapped in anything that would block native drag-to-desktop or right-click-to-save behavior.
- **Info panel** (right): `max-width: 320px`, `min-width: 260px`, scrollable if content overflows. Contains all metadata and actions.
- **Top nav bar**: Back button (left-aligned, `← Back to Gallery` with arrow icon + text), position indicator (e.g., "3 / 46", centered or adjacent to nav buttons, wrapped in `aria-current="true"` with `aria-label="Image 3 of 46"`), prev/next buttons (right-aligned, `aria-label="Previous image"` / `aria-label="Next image"`). Fixed within the detail view (not the window).
- **Narrow window behavior**: Below 700px container width, the layout stacks vertically — image on top (max-height: 50vh), info panel below (full width, scrollable). This prevents the info panel from being crushed.
- The detail view container uses `<article>` with `aria-label="Image detail: [truncated prompt]"` for screen reader context.

### State Management

- `Gallery` holds `selectedId: string | null`
- When `selectedId` is null → render `MasonryGrid`
- When `selectedId` is set → render `GalleryDetail`
- Grid scroll position saved to a `useRef` before swap, restored on return
- Masonry position data (computed `top`/`left` per card) is memoized via `useMemo` keyed on `[entries.map(e => e.id).join(','), containerWidth]`. Using entry IDs ensures the memo invalidates when entries are added, removed, or reordered — not just when the count changes. Returning from detail view reuses cached positions if entries and width haven't changed, avoiding a redundant layout pass.
- Prev/next navigate by updating `selectedId` to adjacent entry in `entries[]`
- The existing `refreshTrigger` prop continues to work: if a new generation completes while viewing the detail view, `entries` updates in the parent Gallery component. The detail view sees the updated list for prev/next navigation. The position counter (e.g., "3 / 46") updates accordingly.
- Deleting the last remaining image from the detail view returns to the grid, which renders the existing empty state ("Your generations will appear here.")

### Keyboard & Focus Management

- **Escape** → back to grid (same as clicking back)
- **ArrowLeft** → previous image
- **ArrowRight** → next image
- Focus auto-set to detail container on mount (via `tabIndex={-1}` + `ref.focus()`) for immediate keyboard nav
- All interactive elements (Back, Prev, Next, action buttons) have visible `:focus-visible` outlines
- When returning to the grid, focus is restored to the card that was originally clicked (stored in a ref before the swap)
- If the focused card no longer exists (e.g., deleted), focus moves to the nearest sibling card or the grid container

### Preserved Features

All existing functionality carries over from the current lightbox:

- Upscale buttons (2x, 4x, 8x) → submit job to queue
- Face restore → submit job to queue
- Enhance (face + 4x) → submit job to queue
- Pending state with spinner on active button
- Remix → calls `onRemix(entry)`, switches to generate tab
- Delete → `window.confirm()` dialog (keep native for now; a custom confirm modal is a polish item for later), calls `api.deleteGalleryEntry()`, navigates to next/prev or back to grid
- Copy seed → click to copy with visual feedback (button text changes to "Copied!" for 1.5s) and `aria-live="polite"` announcement ("Seed copied to clipboard") for screen readers
- Error display for failed post-processing jobs

---

## Component Architecture

```
Gallery (container)
├── MasonryGrid (when selectedId === null)
│   └── GalleryCard[] (image + hover overlay, click → setSelectedId)
└── GalleryDetail (when selectedId !== null)
    ├── top nav bar (back, prev/next)
    ├── image area (full-size, contain fit)
    └── info panel
        ├── prompt + negative prompt
        ├── params grid (model, dims, steps, cfg, seed, time)
        ├── post-processing buttons
        └── action buttons (remix, delete)
```

### File Structure

| File | Responsibility |
|------|---------------|
| `src/components/Gallery.tsx` | Container: entries state, selectedId, fetch, callbacks |
| `src/components/MasonryGrid.tsx` | New file: masonry layout engine, resize observer, column computation |
| `src/components/GalleryCard.tsx` | New file: single card with image + hover overlay |
| `src/components/GalleryDetail.tsx` | New file: page takeover detail view (replaces current lightbox code) |

Gallery.tsx is currently ~400 lines with grid + lightbox interleaved. Splitting into focused files makes each component independently understandable.

### Props Flow

```
Gallery
  → MasonryGrid: entries[], onSelect(id), columnGap=6
    → GalleryCard: entry, onSelect, columnWidth
  → GalleryDetail: entry, entries[], onBack, onNavigate, onRemix, submitJob, onDelete
```

---

## CSS Changes

### New Classes

- `.masonry` — relative positioned container, computed height
- `.masonry__card` — absolute positioned card, transition on opacity for hover
- `.masonry__card-img` — width: 100%, natural aspect ratio (no forced ratio)
- `.masonry__overlay` — hover overlay with gradient, prompt text, param tags
- `.gallery-detail` — full page takeover container (flex row)
- `.gallery-detail__nav` — top navigation bar
- `.gallery-detail__image` — left image area (black bg, centered)
- `.gallery-detail__panel` — right info panel (320px max)
- `.gallery-detail__params` — 2-column grid for metadata
- `.gallery-detail__actions` — button group for post-processing + remix/delete

### Removed Classes

All `.gallery__overlay`, `.gallery__detail`, `.gallery__nav-btn` lightbox classes are removed. The `.gallery__grid` class is replaced by `.masonry`. Individual `.gallery__card*` classes are replaced by `.masonry__card*`.

### Animation

- Grid → Detail: no transition (instant swap, feels like page navigation)
- Detail → Grid: no transition (instant return to scroll position)
- Hover overlay: `opacity 0→1` over 150ms
- Card hover: subtle `brightness(1.05)` filter, no transform (masonry items shouldn't move)
- All hover/focus effects are pure CSS (no React state) — no re-renders triggered by hovering over cards

---

## What NOT to Do

1. **Don't use CSS `columns`** — wrong reading order (top-to-bottom per column, not left-to-right)
2. **Don't use CSS Grid `masonry`** — not production-ready (Firefox flag, Safari 17+ only)
3. **Don't add infinite scroll** — the gallery loads all entries at once from the API. Pagination is a separate concern for later.
4. **Don't add image lazy loading beyond native `loading="lazy"`** — the browser handles this well enough for a personal gallery (<1000 images typically). Note: native `loading="lazy"` automatically loads above-the-fold images eagerly — no need to special-case the first viewport's worth.
5. **Don't animate the grid↔detail transition** — instant swap is faster and avoids complex layout animation bugs

---

## Implementation Order

1. **MasonryGrid + GalleryCard** — new components, masonry layout engine, hover overlays
2. **GalleryDetail** — page takeover detail view with all existing features
3. **Gallery.tsx refactor** — wire up selectedId state, swap between grid and detail, remove old lightbox code
4. **CSS migration** — replace old gallery classes with new masonry/detail classes, remove lightbox CSS
5. **Polish** — scroll position preservation, keyboard nav, resize handling edge cases

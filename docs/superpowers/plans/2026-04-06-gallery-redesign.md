# Gallery Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the uniform 4:3 gallery grid with a masonry layout and replace the modal lightbox with a page takeover detail view.

**Architecture:** Split Gallery.tsx (370 lines) into 4 focused components — GalleryCard (image + hover overlay), MasonryGrid (layout engine + resize observer), GalleryDetail (page takeover with all post-processing features), and Gallery (container with selectedId state swap). CSS migrates from `.gallery__*` lightbox classes to `.masonry__*` grid and `.gallery-detail__*` panel classes.

**Tech Stack:** React 19, TypeScript, CSS custom properties (existing design tokens), ResizeObserver API

---

## File Map

| Action | File | Responsibility |
|--------|------|---------------|
| Create | `src/components/GalleryCard.tsx` | Single masonry card: image, hover overlay with prompt + params |
| Create | `src/components/MasonryGrid.tsx` | JS column placement, ResizeObserver, breakpoints, ARIA list |
| Create | `src/components/GalleryDetail.tsx` | Page takeover: image viewer, metadata panel, post-processing, keyboard nav |
| Modify | `src/components/Gallery.tsx` | Container: selectedId swap, scroll position, data loading |
| Modify | `src/styles.css` | Remove old grid/lightbox CSS, add masonry + detail CSS |

---

### Task 1: GalleryCard Component

**Files:**
- Create: `src/components/GalleryCard.tsx`

This is a leaf component with no dependencies on other new components. Build it first so MasonryGrid can consume it.

- [ ] **Step 1: Create GalleryCard.tsx**

```tsx
/**
 * GalleryCard — single image card for the masonry grid.
 *
 * Renders the image at its native aspect ratio with a hover/focus
 * overlay showing truncated prompt + key params (model, dims, steps).
 */

import { memo } from "react";
import { api, GalleryEntry } from "../lib/api";

interface Props {
  entry: GalleryEntry;
  style: React.CSSProperties; // absolute position from masonry layout
  onSelect: (entry: GalleryEntry) => void;
}

function truncatePrompt(text: string, max = 80): string {
  return text.length > max ? text.slice(0, max - 3) + "\u2026" : text;
}

export default memo(function GalleryCard({ entry, style, onSelect }: Props) {
  const aspectHeight = entry.width > 0 && entry.height > 0
    ? `${(entry.height / entry.width) * 100}%`
    : "100%"; // 1:1 fallback for missing dimensions

  return (
    <div role="listitem" style={style} className="masonry__item">
      <button
        className="masonry__card"
        onClick={() => onSelect(entry)}
        aria-label={truncatePrompt(entry.prompt, 60)}
      >
        <div className="masonry__card-sizer" style={{ paddingBottom: aspectHeight }}>
          {entry.has_image ? (
            <img
              src={api.getGalleryImageUrl(entry.id)}
              alt={truncatePrompt(entry.prompt)}
              className="masonry__card-img"
              loading="lazy"
            />
          ) : (
            <div className="masonry__card-missing">No image</div>
          )}
        </div>
        <div className="masonry__overlay">
          <span className="masonry__overlay-prompt">
            {truncatePrompt(entry.prompt, 100)}
          </span>
          <span className="masonry__overlay-meta">
            {entry.model_id.split("/").pop()} &middot; {entry.width}&times;{entry.height} &middot; {entry.steps} steps
          </span>
        </div>
      </button>
    </div>
  );
});
```

- [ ] **Step 2: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds (component exists but isn't mounted anywhere yet)

- [ ] **Step 3: Commit**

```bash
git add src/components/GalleryCard.tsx
git commit -m "feat(gallery): add GalleryCard component with hover overlay"
```

---

### Task 2: MasonryGrid Component

**Files:**
- Create: `src/components/MasonryGrid.tsx`

The layout engine. Computes column positions from entry dimensions, uses ResizeObserver for responsive relayout.

- [ ] **Step 1: Create MasonryGrid.tsx**

```tsx
/**
 * MasonryGrid — JS-computed masonry layout with responsive columns.
 *
 * Places cards in the shortest column (left-to-right reading order).
 * Uses pre-known dimensions from GalleryEntry to avoid DOM measurement.
 * ResizeObserver triggers relayout on container width changes.
 */

import { useRef, useState, useEffect, useMemo, useCallback } from "react";
import { GalleryEntry } from "../lib/api";
import GalleryCard from "./GalleryCard";

const GAP = 6;
const BREAKPOINTS = [
  { min: 1200, cols: 4 },
  { min: 800, cols: 3 },
  { min: 0, cols: 2 },
];

interface Props {
  entries: GalleryEntry[];
  onSelect: (entry: GalleryEntry) => void;
}

function getColumnCount(width: number): number {
  for (const bp of BREAKPOINTS) {
    if (width >= bp.min) return bp.cols;
  }
  return 2;
}

interface CardPosition {
  top: number;
  left: number;
  width: number;
  height: number;
}

function computeLayout(
  entries: GalleryEntry[],
  containerWidth: number,
  gap: number,
): { positions: CardPosition[]; totalHeight: number } {
  const cols = getColumnCount(containerWidth);
  const colWidth = (containerWidth - gap * (cols - 1)) / cols;
  const colHeights = new Array(cols).fill(0);
  const positions: CardPosition[] = [];

  for (const entry of entries) {
    // Find shortest column
    let minCol = 0;
    for (let c = 1; c < cols; c++) {
      if (colHeights[c] < colHeights[minCol]) minCol = c;
    }

    // Compute card height from aspect ratio (fallback 1:1 for missing dims)
    const aspectRatio =
      entry.width > 0 && entry.height > 0
        ? entry.height / entry.width
        : 1;
    const cardHeight = colWidth * aspectRatio;

    positions.push({
      top: colHeights[minCol],
      left: minCol * (colWidth + gap),
      width: colWidth,
      height: cardHeight,
    });

    colHeights[minCol] += cardHeight + gap;
  }

  const totalHeight = Math.max(...colHeights, 0);
  return { positions, totalHeight };
}

export default function MasonryGrid({ entries, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [containerWidth, setContainerWidth] = useState(0);

  // Measure container width via ResizeObserver
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let rafId: number;
    const observer = new ResizeObserver((observerEntries) => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => {
        const width = observerEntries[0]?.contentRect.width ?? 0;
        setContainerWidth((prev) => (Math.abs(prev - width) > 1 ? width : prev));
      });
    });
    observer.observe(el);

    // Initial measurement
    setContainerWidth(el.clientWidth);

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
    };
  }, []);

  // Compute layout positions (memoized on entries + width)
  const entryIds = useMemo(() => entries.map((e) => e.id).join(","), [entries]);
  const { positions, totalHeight } = useMemo(
    () =>
      containerWidth > 0
        ? computeLayout(entries, containerWidth, GAP)
        : { positions: [], totalHeight: 0 },
    [entryIds, containerWidth],
  );

  return (
    <div
      ref={containerRef}
      className="masonry"
      role="list"
      aria-label={`Image gallery, ${entries.length} images`}
      style={{ height: totalHeight > 0 ? totalHeight : undefined }}
    >
      {positions.map((pos, i) => (
        <GalleryCard
          key={entries[i].id}
          entry={entries[i]}
          style={{
            position: "absolute",
            top: pos.top,
            left: pos.left,
            width: pos.width,
          }}
          onSelect={onSelect}
        />
      ))}
    </div>
  );
}
```

- [ ] **Step 2: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 3: Commit**

```bash
git add src/components/MasonryGrid.tsx
git commit -m "feat(gallery): add MasonryGrid component with JS column placement"
```

---

### Task 3: GalleryDetail Component

**Files:**
- Create: `src/components/GalleryDetail.tsx`

This is the page takeover detail view. It extracts all post-processing, metadata display, and navigation logic from the current Gallery.tsx lightbox code. Longest task — all existing features must be preserved.

- [ ] **Step 1: Create GalleryDetail.tsx**

```tsx
/**
 * GalleryDetail — page takeover detail view.
 *
 * Replaces the grid when an image is selected. Shows full-size image
 * on the left, metadata + post-processing actions on the right.
 * Keyboard: Escape = back, ←/→ = navigate.
 */

import { useState, useEffect, useRef, useCallback } from "react";
import { api, GalleryEntry } from "../lib/api";

interface Props {
  entry: GalleryEntry;
  entries: GalleryEntry[];
  onBack: () => void;
  onNavigate: (entry: GalleryEntry) => void;
  onRemix?: (entry: GalleryEntry) => void;
  onDelete: (id: string) => void;
  submitJob?: (
    type: "generate" | "upscale" | "face_restore" | "enhance",
    params: Record<string, unknown>,
    priority?: number,
  ) => Promise<{ job_id: string; position: number }>;
}

function truncateAlt(text: string, max = 80): string {
  return text.length > max ? text.slice(0, max - 3) + "\u2026" : text;
}

export default function GalleryDetail({
  entry,
  entries,
  onBack,
  onNavigate,
  onRemix,
  onDelete,
  submitJob,
}: Props) {
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const currentIdx = entries.findIndex((e) => e.id === entry.id);
  const hasPrev = currentIdx > 0;
  const hasNext = currentIdx < entries.length - 1;
  const isActionPending = !!pendingAction;

  // Focus container on mount for immediate keyboard nav
  useEffect(() => {
    containerRef.current?.focus();
  }, [entry.id]);

  // Reset error/pending on navigation
  useEffect(() => {
    setSubmitError(null);
    setPendingAction(null);
  }, [entry.id]);

  // Keyboard navigation
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onBack();
      } else if (e.key === "ArrowLeft" && hasPrev) {
        e.preventDefault();
        onNavigate(entries[currentIdx - 1]);
      } else if (e.key === "ArrowRight" && hasNext) {
        e.preventDefault();
        onNavigate(entries[currentIdx + 1]);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onBack, onNavigate, entries, currentIdx, hasPrev, hasNext]);

  // --- Post-processing handlers ---

  const handleUpscale = async (scale: number) => {
    if (!submitJob || pendingAction) return;
    setSubmitError(null);
    setPendingAction(`upscale-${scale}`);
    try {
      await submitJob("upscale", { gallery_id: entry.id, scale, model: "realesrgan-x4plus" });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue upscale");
    } finally {
      setPendingAction(null);
    }
  };

  const handleFaceRestore = async () => {
    if (!submitJob || pendingAction) return;
    setSubmitError(null);
    setPendingAction("face-restore");
    try {
      await submitJob("face_restore", { gallery_id: entry.id, model: "gfpgan-v1.4" });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue face restore");
    } finally {
      setPendingAction(null);
    }
  };

  const handleEnhance = async () => {
    if (!submitJob || pendingAction) return;
    setSubmitError(null);
    setPendingAction("enhance");
    try {
      await submitJob("enhance", { gallery_id: entry.id, scale: 4 });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue enhance");
    } finally {
      setPendingAction(null);
    }
  };

  const handleDelete = () => {
    if (!window.confirm("Delete this image? This cannot be undone.")) return;
    onDelete(entry.id);
  };

  const handleCopySeed = () => {
    navigator.clipboard.writeText(String(entry.seed)).catch(() => {});
  };

  return (
    <article
      className="gallery-detail"
      ref={containerRef}
      tabIndex={-1}
      aria-label={`Image detail: ${truncateAlt(entry.prompt, 60)}`}
    >
      {/* Top nav bar */}
      <nav className="gallery-detail__nav">
        <button className="gallery-detail__back" onClick={onBack}>
          <span aria-hidden="true">&larr;</span> Back to Gallery
        </button>
        <span
          className="gallery-detail__position"
          aria-current="true"
          aria-label={`Image ${currentIdx + 1} of ${entries.length}`}
        >
          {currentIdx + 1} / {entries.length}
        </span>
        <div className="gallery-detail__nav-btns">
          <button
            className="gallery-detail__nav-btn"
            onClick={() => hasPrev && onNavigate(entries[currentIdx - 1])}
            disabled={!hasPrev}
            aria-label="Previous image"
          >
            &larr; Prev
          </button>
          <button
            className="gallery-detail__nav-btn"
            onClick={() => hasNext && onNavigate(entries[currentIdx + 1])}
            disabled={!hasNext}
            aria-label="Next image"
          >
            Next &rarr;
          </button>
        </div>
      </nav>

      {/* Main content */}
      <div className="gallery-detail__body">
        {/* Image area */}
        <div className="gallery-detail__image-area">
          <img
            src={api.getGalleryImageUrl(entry.id)}
            alt={truncateAlt(entry.prompt)}
            className="gallery-detail__img"
          />
        </div>

        {/* Info panel */}
        <div className="gallery-detail__panel">
          {/* Prompt */}
          <div className="gallery-detail__section">
            <label className="gallery-detail__label">Prompt</label>
            <p className="gallery-detail__prompt">{entry.prompt}</p>
          </div>
          {entry.negative_prompt && (
            <div className="gallery-detail__section">
              <label className="gallery-detail__label">Negative</label>
              <p className="gallery-detail__neg">{entry.negative_prompt}</p>
            </div>
          )}

          {/* Params grid */}
          <div className="gallery-detail__params">
            <div>
              <span className="gallery-detail__label">Model</span>
              <span className="gallery-detail__value">{entry.model_id.split("/").pop()}</span>
            </div>
            <div>
              <span className="gallery-detail__label">Size</span>
              <span className="gallery-detail__value">{entry.width}&times;{entry.height}</span>
            </div>
            <div>
              <span className="gallery-detail__label">Steps</span>
              <span className="gallery-detail__value">{entry.steps}</span>
            </div>
            <div>
              <span className="gallery-detail__label">CFG</span>
              <span className="gallery-detail__value">{entry.guidance_scale}</span>
            </div>
            <div>
              <span className="gallery-detail__label">Seed</span>
              <button className="gallery-detail__seed-copy" onClick={handleCopySeed} title="Copy seed">
                {entry.seed} &#x1F4CB;
              </button>
            </div>
            <div>
              <span className="gallery-detail__label">Time</span>
              <span className="gallery-detail__value">{entry.time_seconds}s</span>
            </div>
          </div>

          {/* Post-processing */}
          <div className="gallery-detail__section">
            <label className="gallery-detail__label">Post-Processing</label>
            <div className="gallery-detail__upscale-row">
              {[2, 4, 8].map((scale) => (
                <button
                  key={scale}
                  className={`gallery-detail__action-btn ${pendingAction === `upscale-${scale}` ? "gallery-detail__action-btn--pending" : ""}`}
                  onClick={() => handleUpscale(scale)}
                  disabled={!submitJob || isActionPending}
                  title={`Upscale ${scale}x with Real-ESRGAN`}
                >
                  {pendingAction === `upscale-${scale}` ? <><span className="gallery-detail__spinner" /> {scale}x</> : `${scale}x`}
                </button>
              ))}
              <button
                className={`gallery-detail__action-btn ${pendingAction === "face-restore" ? "gallery-detail__action-btn--pending" : ""}`}
                onClick={handleFaceRestore}
                disabled={!submitJob || isActionPending}
                title="Restore faces using GFPGAN"
              >
                {pendingAction === "face-restore" ? <><span className="gallery-detail__spinner" /> Fixing&hellip;</> : "Faces"}
              </button>
            </div>
            <button
              className={`gallery-detail__enhance-btn ${pendingAction === "enhance" ? "gallery-detail__action-btn--pending" : ""}`}
              onClick={handleEnhance}
              disabled={!submitJob || isActionPending}
              title="Fix faces + upscale 4x (optimal order)"
            >
              {pendingAction === "enhance" ? <><span className="gallery-detail__spinner" /> Enhancing&hellip;</> : "Enhance (Face + 4x)"}
            </button>
          </div>

          {/* Error display */}
          {submitError && (
            <div className="gallery-detail__error" role="alert">{submitError}</div>
          )}

          {/* Actions */}
          <div className="gallery-detail__actions">
            {onRemix && (
              <button className="gallery-detail__remix-btn" onClick={() => { onRemix(entry); onBack(); }}>
                Remix
              </button>
            )}
            <button className="gallery-detail__delete-btn" onClick={handleDelete}>
              Delete
            </button>
          </div>
        </div>
      </div>
    </article>
  );
}
```

- [ ] **Step 2: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 3: Commit**

```bash
git add src/components/GalleryDetail.tsx
git commit -m "feat(gallery): add GalleryDetail page takeover component"
```

---

### Task 4: Gallery.tsx Refactor — Wire Up Components

**Files:**
- Modify: `src/components/Gallery.tsx`

Replace the entire file. The new Gallery is a thin container: data loading, `selectedId` state, scroll position save/restore, and conditional render of MasonryGrid vs GalleryDetail.

- [ ] **Step 1: Rewrite Gallery.tsx**

```tsx
/**
 * Gallery — masonry grid of past generations with detail view.
 *
 * Container component: fetches entries, manages selectedId state,
 * swaps between MasonryGrid and GalleryDetail views.
 */

import { useState, useEffect, useRef, useCallback } from "react";
import { api, GalleryEntry } from "../lib/api";
import MasonryGrid from "./MasonryGrid";
import GalleryDetail from "./GalleryDetail";

interface Props {
  isOpen: boolean;
  refreshTrigger?: string | null;
  submitJob?: (
    type: "generate" | "upscale" | "face_restore" | "enhance",
    params: Record<string, unknown>,
    priority?: number,
  ) => Promise<{ job_id: string; position: number }>;
  onRemix?: (entry: GalleryEntry) => void;
}

export default function Gallery({ isOpen, refreshTrigger, submitJob, onRemix }: Props) {
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const scrollRef = useRef(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const clickedCardRef = useRef<HTMLButtonElement | null>(null);

  // --- Data loading ---

  const loadGallery = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    api.getGallery()
      .then(setEntries)
      .catch((err) => setLoadError(err instanceof Error ? err.message : "Failed to load gallery"))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    loadGallery();
  }, [isOpen, loadGallery]);

  useEffect(() => {
    if (!isOpen || !refreshTrigger) return;
    api.getGallery().then(setEntries).catch(() => {});
  }, [isOpen, refreshTrigger]);

  // --- Selection handlers ---

  const handleSelect = useCallback((entry: GalleryEntry) => {
    // Save scroll position before swapping to detail view
    if (containerRef.current) {
      scrollRef.current = containerRef.current.scrollTop;
    }
    setSelectedId(entry.id);
  }, []);

  const handleBack = useCallback(() => {
    const prevId = selectedId;
    setSelectedId(null);
    // Restore scroll position and focus after React renders the grid
    requestAnimationFrame(() => {
      if (containerRef.current) {
        containerRef.current.scrollTop = scrollRef.current;
      }
      // Try to restore focus to the clicked card
      if (prevId) {
        const card = containerRef.current?.querySelector(
          `[data-entry-id="${prevId}"]`
        ) as HTMLButtonElement | null;
        if (card) {
          card.focus();
        }
      }
    });
  }, [selectedId]);

  const handleNavigate = useCallback((entry: GalleryEntry) => {
    setSelectedId(entry.id);
  }, []);

  const handleDelete = useCallback(async (id: string) => {
    try {
      await api.deleteGalleryEntry(id);
      setEntries((prev) => {
        const updated = prev.filter((e) => e.id !== id);
        // If we deleted the current image, navigate to next/prev or back to grid
        if (selectedId === id) {
          const oldIdx = prev.findIndex((e) => e.id === id);
          if (updated.length === 0) {
            setSelectedId(null);
          } else if (oldIdx < updated.length) {
            setSelectedId(updated[oldIdx].id);
          } else {
            setSelectedId(updated[updated.length - 1].id);
          }
        }
        return updated;
      });
    } catch (err) {
      // Error handled inside GalleryDetail via submitError state
      console.error("Failed to delete:", err);
    }
  }, [selectedId]);

  // --- Render ---

  if (!isOpen) return null;

  if (loading) {
    return (
      <div className="gallery gallery--empty">
        <p>Loading gallery...</p>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="gallery gallery--empty">
        <span className="gallery__empty-icon">&#x25A6;</span>
        <p className="gallery__error-text">{loadError}</p>
        <button className="gallery__retry-btn" onClick={loadGallery}>
          Retry
        </button>
      </div>
    );
  }

  if (entries.length === 0) {
    return (
      <div className="gallery gallery--empty">
        <span className="gallery__empty-icon">&#x25A6;</span>
        <h2>Gallery</h2>
        <p>Your generations will appear here.</p>
        <p className="gallery__hint">Go to Generate and create something!</p>
      </div>
    );
  }

  const selectedEntry = selectedId ? entries.find((e) => e.id === selectedId) : null;

  return (
    <div className="gallery" ref={containerRef}>
      {selectedEntry ? (
        <GalleryDetail
          entry={selectedEntry}
          entries={entries}
          onBack={handleBack}
          onNavigate={handleNavigate}
          onRemix={onRemix}
          onDelete={handleDelete}
          submitJob={submitJob}
        />
      ) : (
        <MasonryGrid entries={entries} onSelect={handleSelect} />
      )}
    </div>
  );
}
```

- [ ] **Step 2: Add data-entry-id to GalleryCard for focus restoration**

In `src/components/GalleryCard.tsx`, add `data-entry-id` to the button for the focus restoration query selector used in `handleBack`:

Change the button element from:
```tsx
      <button
        className="masonry__card"
        onClick={() => onSelect(entry)}
        aria-label={truncatePrompt(entry.prompt, 60)}
      >
```

To:
```tsx
      <button
        className="masonry__card"
        onClick={() => onSelect(entry)}
        aria-label={truncatePrompt(entry.prompt, 60)}
        data-entry-id={entry.id}
      >
```

- [ ] **Step 3: Verify frontend builds**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 4: Commit**

```bash
git add src/components/Gallery.tsx src/components/GalleryCard.tsx
git commit -m "feat(gallery): refactor Gallery.tsx to swap between MasonryGrid and GalleryDetail"
```

---

### Task 5: CSS — Masonry Grid Styles

**Files:**
- Modify: `src/styles.css`

Add masonry grid CSS. Do NOT remove old CSS yet — that happens in Task 7 after everything works.

- [ ] **Step 1: Add masonry CSS at the end of styles.css (before any closing comments)**

Append to `src/styles.css`:

```css
/* ─── Masonry Grid ─── */

.masonry {
  position: relative;
  width: 100%;
}

.masonry__item {
  /* Positioned absolutely by JS — top/left/width set via style prop */
}

.masonry__card {
  display: block;
  width: 100%;
  padding: 0;
  border: none;
  background: var(--bg-secondary);
  border-radius: var(--radius-sm);
  overflow: hidden;
  cursor: pointer;
  position: relative;
  text-align: left;
}

.masonry__card:focus-visible {
  outline: 2px solid var(--accent, #6366f1);
  outline-offset: 2px;
}

.masonry__card:hover {
  filter: brightness(1.05);
}

.masonry__card-sizer {
  position: relative;
  width: 100%;
  /* paddingBottom set dynamically for aspect ratio */
}

.masonry__card-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.masonry__card-missing {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-tertiary);
  color: var(--text-muted);
  font-size: var(--font-sm);
}

/* Hover/focus overlay */
.masonry__overlay {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  padding: 8px 10px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.75));
  display: flex;
  flex-direction: column;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
  pointer-events: none;
}

.masonry__card:hover .masonry__overlay,
.masonry__card:focus-within .masonry__overlay {
  opacity: 1;
}

.masonry__overlay-prompt {
  font-size: var(--font-xs);
  color: rgba(255, 255, 255, 0.9);
  line-height: 1.3;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.masonry__overlay-meta {
  font-size: var(--font-xxs, 10px);
  color: rgba(255, 255, 255, 0.5);
}
```

- [ ] **Step 2: Verify build**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 3: Commit**

```bash
git add src/styles.css
git commit -m "feat(gallery): add masonry grid CSS"
```

---

### Task 6: CSS — Gallery Detail Styles

**Files:**
- Modify: `src/styles.css`

Add detail view CSS.

- [ ] **Step 1: Append gallery detail CSS to styles.css**

```css
/* ─── Gallery Detail (page takeover) ─── */

.gallery-detail {
  display: flex;
  flex-direction: column;
  height: 100%;
  outline: none;
}

.gallery-detail__nav {
  display: flex;
  align-items: center;
  padding: 8px 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  gap: 12px;
  flex-shrink: 0;
}

.gallery-detail__back {
  background: none;
  border: none;
  color: var(--text-secondary);
  font-size: var(--font-sm);
  cursor: pointer;
  padding: 4px 8px;
  border-radius: var(--radius-sm);
  display: flex;
  align-items: center;
  gap: 4px;
}

.gallery-detail__back:hover {
  color: var(--text-primary);
  background: rgba(255, 255, 255, 0.04);
}

.gallery-detail__position {
  font-size: var(--font-xs);
  color: var(--text-muted);
  margin-left: auto;
}

.gallery-detail__nav-btns {
  display: flex;
  gap: 4px;
}

.gallery-detail__nav-btn {
  background: rgba(255, 255, 255, 0.06);
  border: none;
  color: var(--text-secondary);
  font-size: var(--font-xs);
  padding: 4px 10px;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.gallery-detail__nav-btn:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.1);
  color: var(--text-primary);
}

.gallery-detail__nav-btn:disabled {
  opacity: 0.3;
  cursor: default;
}

.gallery-detail__body {
  display: flex;
  flex: 1;
  min-height: 0;
}

.gallery-detail__image-area {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #000;
  min-height: 0;
}

.gallery-detail__img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}

.gallery-detail__panel {
  width: 320px;
  min-width: 260px;
  max-width: 320px;
  border-left: 1px solid rgba(255, 255, 255, 0.06);
  padding: 16px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.gallery-detail__section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.gallery-detail__label {
  font-size: var(--font-xxs, 10px);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--text-muted);
}

.gallery-detail__prompt {
  font-size: var(--font-sm);
  line-height: 1.5;
  color: var(--text-secondary);
  margin: 0;
}

.gallery-detail__neg {
  font-size: var(--font-xs);
  line-height: 1.4;
  color: var(--text-muted);
  margin: 0;
}

.gallery-detail__value {
  font-size: var(--font-sm);
  color: var(--text-secondary);
}

.gallery-detail__params {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.gallery-detail__params > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.gallery-detail__seed-copy {
  background: none;
  border: none;
  color: var(--text-secondary);
  font-size: var(--font-sm);
  cursor: pointer;
  padding: 0;
  text-align: left;
}

.gallery-detail__seed-copy:hover {
  color: var(--accent, #6366f1);
}

.gallery-detail__upscale-row {
  display: flex;
  gap: 4px;
}

.gallery-detail__action-btn {
  flex: 1;
  padding: 6px;
  background: rgba(255, 255, 255, 0.06);
  border: none;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: var(--font-xs);
  cursor: pointer;
  text-align: center;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}

.gallery-detail__action-btn:hover:not(:disabled) {
  background: var(--accent, #6366f1);
  color: white;
}

.gallery-detail__action-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.gallery-detail__action-btn--pending {
  opacity: 0.7;
}

.gallery-detail__enhance-btn {
  width: 100%;
  padding: 7px;
  background: rgba(34, 197, 94, 0.12);
  border: 1px solid rgba(34, 197, 94, 0.25);
  border-radius: var(--radius-sm);
  color: #22c55e;
  font-size: var(--font-xs);
  cursor: pointer;
  text-align: center;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}

.gallery-detail__enhance-btn:hover:not(:disabled) {
  background: rgba(34, 197, 94, 0.25);
}

.gallery-detail__enhance-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.gallery-detail__error {
  font-size: var(--font-xs);
  color: #ef4444;
  padding: 6px 8px;
  background: rgba(239, 68, 68, 0.1);
  border-radius: var(--radius-sm);
}

.gallery-detail__actions {
  display: flex;
  gap: 4px;
  margin-top: auto;
}

.gallery-detail__remix-btn {
  flex: 1;
  padding: 6px;
  background: rgba(99, 102, 241, 0.12);
  border: 1px solid rgba(99, 102, 241, 0.25);
  border-radius: var(--radius-sm);
  color: #818cf8;
  font-size: var(--font-xs);
  cursor: pointer;
  text-align: center;
}

.gallery-detail__remix-btn:hover {
  background: rgba(99, 102, 241, 0.25);
}

.gallery-detail__delete-btn {
  flex: 1;
  padding: 6px;
  background: rgba(239, 68, 68, 0.08);
  border: 1px solid rgba(239, 68, 68, 0.2);
  border-radius: var(--radius-sm);
  color: #ef4444;
  font-size: var(--font-xs);
  cursor: pointer;
  text-align: center;
}

.gallery-detail__delete-btn:hover {
  background: rgba(239, 68, 68, 0.2);
}

.gallery-detail__spinner {
  width: 10px;
  height: 10px;
  border: 1.5px solid rgba(255, 255, 255, 0.3);
  border-top-color: white;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
  display: inline-block;
}

/* Narrow window: stack vertically */
@media (max-width: 700px) {
  .gallery-detail__body {
    flex-direction: column;
  }
  .gallery-detail__image-area {
    max-height: 50vh;
  }
  .gallery-detail__panel {
    width: 100%;
    max-width: none;
    min-width: 0;
    border-left: none;
    border-top: 1px solid rgba(255, 255, 255, 0.06);
  }
}
```

- [ ] **Step 2: Verify build**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 3: Commit**

```bash
git add src/styles.css
git commit -m "feat(gallery): add gallery detail CSS with responsive stacking"
```

---

### Task 7: CSS Cleanup — Remove Old Lightbox Styles

**Files:**
- Modify: `src/styles.css`

Remove the old gallery CSS classes that are no longer used. Keep the empty/loading/error states (`.gallery`, `.gallery--empty`, `.gallery__empty-icon`, `.gallery__hint`, `.gallery__error-text`, `.gallery__retry-btn`).

- [ ] **Step 1: Remove old CSS classes**

Delete these CSS blocks from `src/styles.css` (lines 2866-3211 approximately):

- `.gallery__grid` (the old CSS Grid layout)
- `.gallery__card`, `.gallery__card:hover`, `.gallery__card-img`, `.gallery__card-missing`
- `.gallery__card-info`, `.gallery__card-prompt`, `.gallery__card-meta`
- `.gallery__overlay`, `.gallery__detail`, `.gallery__detail-img-wrap`
- `.gallery__nav-btn`, `.gallery__nav-btn:hover`, `.gallery__nav-btn--prev`, `.gallery__nav-btn--next`
- `.gallery__detail-img`, `.gallery__img-toolbar`
- `.gallery__toolbar-btn`, `.gallery__toolbar-btn:hover`, `.gallery__toolbar-btn:disabled`
- `.gallery__toolbar-btn--enhance`, `.gallery__toolbar-btn--enhance:hover`
- `.gallery__toolbar-btn--pending`, `.gallery__toolbar-btn .gallery__spinner`
- `.gallery__position`, `.gallery__detail-meta`, `.gallery__detail-prompt`, `.gallery__detail-neg`
- `.gallery__detail-tags`, `.gallery__detail-tags span`, `.gallery__tag-copy`, `.gallery__tag-copy:hover`
- `.gallery__detail-actions`, `.gallery__spinner`
- `.gallery__result-info`, `.gallery__result-error`, `.gallery__detail-btns`
- `.gallery__remix-btn`, `.gallery__remix-btn:hover`
- `.gallery__delete-btn`, `.gallery__delete-btn:hover`
- `.gallery__close-btn`, `.gallery__close-btn:hover`

**Keep these** (still used by the new Gallery container for loading/empty/error states):
- `.gallery`
- `.gallery--empty`
- `.gallery__empty-icon`
- `.gallery__hint`
- `.gallery__error-text`
- `.gallery__retry-btn`, `.gallery__retry-btn:hover`

- [ ] **Step 2: Verify build and no missing class references**

Run: `npm run build`
Expected: Build succeeds

Run: `grep -r "gallery__card\|gallery__overlay\|gallery__detail\|gallery__nav-btn\|gallery__toolbar\|gallery__close-btn\|gallery__remix-btn\|gallery__delete-btn" src/components/ --include="*.tsx" --include="*.ts"`
Expected: No matches (all old class names removed from components)

- [ ] **Step 3: Commit**

```bash
git add src/styles.css
git commit -m "refactor(gallery): remove old lightbox and grid CSS"
```

---

### Task 8: Visual Verification and Polish

No new files — manual testing and fixes.

- [ ] **Step 1: Start the app**

Run: `npm run dev` (or `npm run tauri dev` if backend is running)

- [ ] **Step 2: Visual checks**

Verify in the browser:
1. Gallery grid shows masonry layout with varying image heights
2. Hovering a card shows the overlay (prompt + model/dims/steps)
3. Clicking a card swaps to the detail view (no modal overlay)
4. Detail view shows image left, info panel right
5. Back button returns to the grid at the same scroll position
6. Prev/Next buttons navigate between images
7. Keyboard: Escape goes back, ←/→ navigates
8. Upscale/Faces/Enhance buttons work (submit jobs)
9. Remix button switches to generate tab
10. Delete button removes image with confirmation
11. Window resize reflows the masonry grid
12. Focus ring visible when Tab-navigating grid cards

- [ ] **Step 3: Fix any visual issues found**

Common fixes:
- If images flash/jump on load: verify `paddingBottom` sizer technique is working
- If grid is too narrow: check container padding (`.gallery` has 16px padding)
- If detail panel is cramped: verify `min-width: 260px` on panel
- If overlay text is unreadable: adjust gradient opacity

- [ ] **Step 4: Commit any polish fixes**

```bash
git add -A
git commit -m "polish(gallery): visual fixes from manual testing"
```

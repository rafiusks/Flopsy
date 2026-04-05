/**
 * Gallery — grid of past generations with metadata.
 */

import { useState, useEffect, useRef, useCallback } from "react";
import { api, GalleryEntry } from "../lib/api";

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

function getFocusableElements(container: HTMLElement): HTMLElement[] {
  return Array.from(
    container.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )
  );
}

function truncateAlt(text: string, max = 80): string {
  return text.length > max ? text.slice(0, max - 3) + "\u2026" : text;
}

export default function Gallery({ isOpen, refreshTrigger, submitJob, onRemix }: Props) {
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [selected, setSelected] = useState<GalleryEntry | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);

  const dialogRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  // --- Data loading ---

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setLoadError(null);
    api.getGallery()
      .then(setEntries)
      .catch((err) => setLoadError(err instanceof Error ? err.message : "Failed to load gallery"))
      .finally(() => setLoading(false));
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen || !refreshTrigger) return;
    api.getGallery().then(setEntries).catch(() => {});
  }, [isOpen, refreshTrigger]);

  // --- Lightbox helpers ---

  const openLightbox = useCallback((entry: GalleryEntry, trigger?: HTMLElement) => {
    setSubmitError(null);
    setPendingAction(null);
    setSelected(entry);
    triggerRef.current = (trigger as HTMLButtonElement) ?? null;
  }, []);

  const closeLightbox = useCallback(() => {
    setSelected(null);
    setPendingAction(null);
    setSubmitError(null);
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  const navigateLightbox = useCallback((direction: 1 | -1) => {
    setSelected((prev) => {
      if (!prev) return null;
      const idx = entries.findIndex((e) => e.id === prev.id);
      if (idx < 0) return prev;
      const next = (idx + direction + entries.length) % entries.length;
      return entries[next];
    });
    setSubmitError(null);
    setPendingAction(null);
  }, [entries]);

  // Focus dialog on open
  useEffect(() => {
    if (selected && dialogRef.current) {
      dialogRef.current.focus();
    }
  }, [selected]);

  // Keyboard handler for lightbox
  useEffect(() => {
    if (!selected) return;

    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeLightbox();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        navigateLightbox(-1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        navigateLightbox(1);
      } else if (e.key === "Tab" && dialogRef.current) {
        const focusable = getFocusableElements(dialogRef.current);
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey) {
          if (document.activeElement === first || document.activeElement === dialogRef.current) {
            e.preventDefault();
            last.focus();
          }
        } else {
          if (document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [selected, closeLightbox, navigateLightbox]);

  // --- Post-processing handlers ---

  const handleUpscale = async (id: string, scale: number) => {
    if (!submitJob || pendingAction) return;
    setSubmitError(null);
    setPendingAction(`upscale-${scale}`);
    try {
      await submitJob("upscale", { gallery_id: id, scale, model: "realesrgan-x4plus" });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue upscale");
    } finally {
      setPendingAction(null);
    }
  };

  const handleFaceRestore = async (id: string) => {
    if (!submitJob || pendingAction) return;
    setSubmitError(null);
    setPendingAction("face-restore");
    try {
      await submitJob("face_restore", { gallery_id: id, model: "gfpgan-v1.4" });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue face restore");
    } finally {
      setPendingAction(null);
    }
  };

  const handleEnhance = async (id: string) => {
    if (!submitJob || pendingAction) return;
    setSubmitError(null);
    setPendingAction("enhance");
    try {
      await submitJob("enhance", { gallery_id: id, scale: 4 });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue enhance");
    } finally {
      setPendingAction(null);
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm("Delete this image? This cannot be undone.")) return;
    try {
      await api.deleteGalleryEntry(id);
      setEntries((prev) => prev.filter((e) => e.id !== id));
      if (selected?.id === id) closeLightbox();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to delete image");
    }
  };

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
        <span className="gallery__empty-icon">▦</span>
        <p className="gallery__error-text">{loadError}</p>
        <button
          className="gallery__retry-btn"
          onClick={() => {
            setLoadError(null);
            setLoading(true);
            api.getGallery()
              .then(setEntries)
              .catch((err) => setLoadError(err instanceof Error ? err.message : "Failed to load gallery"))
              .finally(() => setLoading(false));
          }}
        >
          Retry
        </button>
      </div>
    );
  }

  if (entries.length === 0) {
    return (
      <div className="gallery gallery--empty">
        <span className="gallery__empty-icon">▦</span>
        <h2>Gallery</h2>
        <p>Your generations will appear here.</p>
        <p className="gallery__hint">Go to Generate and create something!</p>
      </div>
    );
  }

  const selectedIdx = selected ? entries.findIndex((e) => e.id === selected.id) : -1;
  const isActionPending = !!pendingAction;

  return (
    <div className="gallery">
      {/* Detail overlay */}
      {selected && (
        <div className="gallery__overlay" role="presentation" onClick={closeLightbox}>
          <div
            className="gallery__detail"
            role="dialog"
            aria-modal="true"
            aria-label={`Image: ${truncateAlt(selected.prompt, 60)}`}
            ref={dialogRef}
            tabIndex={-1}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="gallery__detail-img-wrap">
              {entries.length > 1 && (
                <>
                  <button
                    className="gallery__nav-btn gallery__nav-btn--prev"
                    onClick={() => navigateLightbox(-1)}
                    aria-label="Previous image"
                  >
                    ‹
                  </button>
                  <button
                    className="gallery__nav-btn gallery__nav-btn--next"
                    onClick={() => navigateLightbox(1)}
                    aria-label="Next image"
                  >
                    ›
                  </button>
                </>
              )}
              <img
                src={api.getGalleryImageUrl(selected.id)}
                alt={truncateAlt(selected.prompt)}
                className="gallery__detail-img"
              />
              <div className="gallery__img-toolbar">
                <span className="gallery__position">
                  {selectedIdx + 1} / {entries.length}
                </span>
                <button
                  className={`gallery__toolbar-btn ${pendingAction === "upscale-2" ? "gallery__toolbar-btn--pending" : ""}`}
                  onClick={() => handleUpscale(selected.id, 2)}
                  disabled={!submitJob || isActionPending}
                  title="Upscale 2x with Real-ESRGAN"
                >
                  {pendingAction === "upscale-2" ? <><span className="gallery__spinner" /> 2x</> : "2x"}
                </button>
                <button
                  className={`gallery__toolbar-btn ${pendingAction === "upscale-4" ? "gallery__toolbar-btn--pending" : ""}`}
                  onClick={() => handleUpscale(selected.id, 4)}
                  disabled={!submitJob || isActionPending}
                  title="Upscale 4x with Real-ESRGAN"
                >
                  {pendingAction === "upscale-4" ? <><span className="gallery__spinner" /> 4x</> : "4x"}
                </button>
                <button
                  className={`gallery__toolbar-btn ${pendingAction === "upscale-8" ? "gallery__toolbar-btn--pending" : ""}`}
                  onClick={() => handleUpscale(selected.id, 8)}
                  disabled={!submitJob || isActionPending}
                  title="Upscale 8x with Real-ESRGAN"
                >
                  {pendingAction === "upscale-8" ? <><span className="gallery__spinner" /> 8x</> : "8x"}
                </button>
                <button
                  className={`gallery__toolbar-btn ${pendingAction === "face-restore" ? "gallery__toolbar-btn--pending" : ""}`}
                  onClick={() => handleFaceRestore(selected.id)}
                  disabled={!submitJob || isActionPending}
                  title="Restore faces using GFPGAN"
                >
                  {pendingAction === "face-restore" ? <><span className="gallery__spinner" /> Fixing…</> : "Fix Faces"}
                </button>
                <button
                  className={`gallery__toolbar-btn gallery__toolbar-btn--enhance ${pendingAction === "enhance" ? "gallery__toolbar-btn--pending" : ""}`}
                  onClick={() => handleEnhance(selected.id)}
                  disabled={!submitJob || isActionPending}
                  title="Fix faces + upscale 4x (optimal order)"
                >
                  {pendingAction === "enhance" ? <><span className="gallery__spinner" /> Enhancing…</> : "Enhance"}
                </button>
              </div>
            </div>
            <div className="gallery__detail-meta">
              <p className="gallery__detail-prompt">{selected.prompt}</p>
              {selected.negative_prompt && (
                <p className="gallery__detail-neg">Negative: {selected.negative_prompt}</p>
              )}
              <div className="gallery__detail-tags">
                <span>{selected.model_id.split("/").pop()}</span>
                <span>{selected.width}×{selected.height}</span>
                <span>{selected.steps} steps</span>
                <span>CFG {selected.guidance_scale}</span>
                <button
                  className="gallery__tag-copy"
                  onClick={() => navigator.clipboard.writeText(String(selected.seed)).catch(() => {})}
                  title="Copy seed to clipboard"
                >
                  Seed {selected.seed} 📋
                </button>
                <span>{selected.time_seconds}s</span>
              </div>
              <div className="gallery__detail-actions">
                {submitError && <div className="gallery__result-error" role="alert">{submitError}</div>}

                <div className="gallery__detail-btns">
                  {onRemix && (
                    <button
                      className="gallery__remix-btn"
                      onClick={() => { onRemix(selected); closeLightbox(); }}
                    >
                      Remix
                    </button>
                  )}
                  <button
                    className="gallery__delete-btn"
                    onClick={() => handleDelete(selected.id)}
                  >
                    Delete
                  </button>
                  <button
                    className="gallery__close-btn"
                    onClick={closeLightbox}
                  >
                    Close
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Grid */}
      <div className="gallery__grid">
        {entries.map((entry) => (
          <button
            key={entry.id}
            className="gallery__card"
            onClick={(e) => openLightbox(entry, e.currentTarget)}
          >
            {entry.has_image ? (
              <img
                src={api.getGalleryImageUrl(entry.id)}
                alt={truncateAlt(entry.prompt)}
                className="gallery__card-img"
                loading="lazy"
              />
            ) : (
              <div className="gallery__card-missing">No image</div>
            )}
            <div className="gallery__card-info">
              <span className="gallery__card-prompt">
                {entry.prompt.length > 60
                  ? entry.prompt.substring(0, 57) + "..."
                  : entry.prompt}
              </span>
              <span className="gallery__card-meta">
                {entry.model_id.split("/").pop()} · {entry.time_seconds}s
              </span>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

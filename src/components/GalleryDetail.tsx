/**
 * GalleryDetail — page takeover detail view.
 *
 * Replaces the grid when an image is selected. Shows full-size image
 * on the left, metadata + post-processing actions on the right.
 * Keyboard: Escape = back, ←/→ = navigate.
 */

import { useState, useEffect, useRef } from "react";
import { api, GalleryEntry } from "../lib/api";
import { truncate, modelBaseName } from "../lib/formatting";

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
  const [confirmDelete, setConfirmDelete] = useState(false);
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
    setConfirmDelete(false);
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
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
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
      aria-label={`Image detail: ${truncate(entry.prompt, 60)}`}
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
            alt={truncate(entry.prompt)}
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
              <span className="gallery-detail__value">{modelBaseName(entry.model_id)}</span>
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
            <button
              className={`gallery-detail__delete-btn ${confirmDelete ? "gallery-detail__delete-btn--confirm" : ""}`}
              onClick={handleDelete}
              onBlur={() => setConfirmDelete(false)}
            >
              {confirmDelete ? "Confirm?" : "Delete"}
            </button>
          </div>
        </div>
      </div>
    </article>
  );
}

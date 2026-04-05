/**
 * Gallery — grid of past generations with metadata.
 */

import { useState, useEffect } from "react";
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

export default function Gallery({ isOpen, refreshTrigger, submitJob, onRemix }: Props) {
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [selected, setSelected] = useState<GalleryEntry | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    api.getGallery()
      .then(setEntries)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [isOpen]);

  // Auto-refresh when a queue job completes (new gallery entries)
  useEffect(() => {
    if (!isOpen || !refreshTrigger) return;
    api.getGallery().then(setEntries).catch(() => {});
  }, [refreshTrigger]);

  const handleUpscale = async (id: string, scale: number) => {
    if (!submitJob) return;
    setSubmitError(null);
    try {
      await submitJob("upscale", { gallery_id: id, scale, model: "realesrgan-x4plus" });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue upscale");
    }
  };

  const handleFaceRestore = async (id: string) => {
    if (!submitJob) return;
    setSubmitError(null);
    try {
      await submitJob("face_restore", { gallery_id: id, model: "gfpgan-v1.4" });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue face restore");
    }
  };

  const handleEnhance = async (id: string) => {
    if (!submitJob) return;
    setSubmitError(null);
    try {
      await submitJob("enhance", { gallery_id: id, scale: 4 });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to queue enhance");
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm("Delete this image? This cannot be undone.")) return;
    try {
      await api.deleteGalleryEntry(id);
      setEntries((prev) => prev.filter((e) => e.id !== id));
      if (selected?.id === id) setSelected(null);
    } catch (e) {
      console.error("Delete failed:", e);
    }
  };

  if (!isOpen) return null;

  if (loading) {
    return (
      <div className="gallery gallery--empty">
        <p>Loading gallery...</p>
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

  return (
    <div className="gallery">
      {/* Detail overlay */}
      {selected && (
        <div className="gallery__overlay" onClick={() => setSelected(null)}>
          <div className="gallery__detail" onClick={(e) => e.stopPropagation()}>
            <div className="gallery__detail-img-wrap">
              <img
                src={api.getGalleryImageUrl(selected.id)}
                alt={selected.prompt}
                className="gallery__detail-img"
              />
              <div className="gallery__img-toolbar">
                <button
                  className="gallery__toolbar-btn"
                  onClick={() => handleUpscale(selected.id, 2)}
                  disabled={!submitJob}
                  title="Upscale 2x with Real-ESRGAN"
                >
                  2x
                </button>
                <button
                  className="gallery__toolbar-btn"
                  onClick={() => handleUpscale(selected.id, 4)}
                  disabled={!submitJob}
                  title="Upscale 4x with Real-ESRGAN"
                >
                  4x
                </button>
                <button
                  className="gallery__toolbar-btn"
                  onClick={() => handleUpscale(selected.id, 8)}
                  disabled={!submitJob}
                  title="Upscale 8x with Real-ESRGAN"
                >
                  8x
                </button>
                <button
                  className="gallery__toolbar-btn"
                  onClick={() => handleFaceRestore(selected.id)}
                  disabled={!submitJob}
                  title="Restore faces using GFPGAN"
                >
                  Fix Faces
                </button>
                <button
                  className="gallery__toolbar-btn gallery__toolbar-btn--enhance"
                  onClick={() => handleEnhance(selected.id)}
                  disabled={!submitJob}
                  title="Fix faces + upscale 4x (optimal order)"
                >
                  Enhance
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
                  onClick={() => navigator.clipboard.writeText(String(selected.seed))}
                  title="Copy seed to clipboard"
                >
                  Seed {selected.seed} 📋
                </button>
                <span>{selected.time_seconds}s</span>
              </div>
              <div className="gallery__detail-actions">
                {submitError && <div className="gallery__result-error">{submitError}</div>}

                <div className="gallery__detail-btns">
                  {onRemix && (
                    <button
                      className="gallery__remix-btn"
                      onClick={() => { onRemix(selected); setSelected(null); }}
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
                    onClick={() => setSelected(null)}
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
            onClick={() => { setSubmitError(null); setSelected(entry); }}
          >
            {entry.has_image ? (
              <img
                src={api.getGalleryImageUrl(entry.id)}
                alt={entry.prompt}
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

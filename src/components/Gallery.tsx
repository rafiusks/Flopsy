/**
 * Gallery — grid of past generations with metadata.
 */

import { useState, useEffect } from "react";
import { api, GalleryEntry } from "../lib/api";

interface Props {
  isOpen: boolean;
}

export default function Gallery({ isOpen }: Props) {
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [selected, setSelected] = useState<GalleryEntry | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    api.getGallery()
      .then(setEntries)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [isOpen]);

  const handleDelete = async (id: string) => {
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
            <img
              src={api.getGalleryImageUrl(selected.id)}
              alt={selected.prompt}
              className="gallery__detail-img"
            />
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
                <span>Seed {selected.seed}</span>
                <span>{selected.time_seconds}s</span>
              </div>
              <div className="gallery__detail-actions">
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
      )}

      {/* Grid */}
      <div className="gallery__grid">
        {entries.map((entry) => (
          <button
            key={entry.id}
            className="gallery__card"
            onClick={() => setSelected(entry)}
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

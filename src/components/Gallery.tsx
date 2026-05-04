/**
 * Gallery — masonry grid of past generations with detail view.
 *
 * Container component: fetches entries, manages selectedId state,
 * swaps between MasonryGrid and GalleryDetail views.
 */

import { useState, useEffect, useRef, useCallback } from "react";
import type { GalleryEntry } from "../lib/apiTypes";
import { galleryClient } from "../lib/apiClients/galleryClient";
import { getErrorMessage } from "../lib/formatting";
import MasonryGrid from "./MasonryGrid";
import GalleryDetail from "./GalleryDetail";

interface Props {
  refreshTrigger?: string | null;
  submitJob?: (
    type: "generate" | "upscale" | "face_restore" | "enhance",
    params: Record<string, unknown>,
    priority?: number,
  ) => Promise<{ job_id: string; position: number }>;
  onRemix?: (entry: GalleryEntry) => void;
}

export default function Gallery({ refreshTrigger, submitJob, onRemix }: Props) {
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const scrollRef = useRef(0);
  const containerRef = useRef<HTMLDivElement>(null);

  const loadGallery = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    galleryClient.getGallery()
      .then(setEntries)
      .catch((err) => setLoadError(getErrorMessage(err, "Failed to load gallery")))
      .finally(() => setLoading(false));
  }, []);

  // Load on mount
  useEffect(() => {
    loadGallery();
  }, [loadGallery]);

  // Refresh when a new generation completes (skip initial mount)
  const initialMount = useRef(true);
  useEffect(() => {
    if (initialMount.current) {
      initialMount.current = false;
      return;
    }
    if (!refreshTrigger) return;
    galleryClient.getGallery().then(setEntries).catch(() => {});
  }, [refreshTrigger]);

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
      await galleryClient.deleteGalleryEntry(id);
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

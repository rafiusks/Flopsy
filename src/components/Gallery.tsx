/**
 * Gallery — grid of past generations with metadata.
 */

import { useState, useEffect } from "react";
import {
  api,
  GalleryEntry,
  UpscaleResult,
  FaceRestoreResult,
  EnhanceResult,
} from "../lib/api";

interface Props {
  isOpen: boolean;
}

export default function Gallery({ isOpen }: Props) {
  const [entries, setEntries] = useState<GalleryEntry[]>([]);
  const [selected, setSelected] = useState<GalleryEntry | null>(null);
  const [loading, setLoading] = useState(true);

  // Post-processing state
  const [upscaling, setUpscaling] = useState(false);
  const [upscaleResult, setUpscaleResult] = useState<UpscaleResult | null>(null);
  const [upscaleError, setUpscaleError] = useState<string | null>(null);

  const [faceRestoring, setFaceRestoring] = useState(false);
  const [faceRestoreResult, setFaceRestoreResult] = useState<FaceRestoreResult | null>(null);
  const [faceRestoreError, setFaceRestoreError] = useState<string | null>(null);

  const [enhancing, setEnhancing] = useState(false);
  const [enhanceResult, setEnhanceResult] = useState<EnhanceResult | null>(null);
  const [enhanceError, setEnhanceError] = useState<string | null>(null);

  const refreshGallery = () => {
    api.getGallery().then(setEntries).catch(() => {});
  };

  const clearPostProcessState = () => {
    setUpscaleResult(null);
    setUpscaleError(null);
    setFaceRestoreResult(null);
    setFaceRestoreError(null);
    setEnhanceResult(null);
    setEnhanceError(null);
  };

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    api.getGallery()
      .then(setEntries)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [isOpen]);

  const handleUpscale = async (id: string, scale: number) => {
    setUpscaling(true);
    setUpscaleError(null);
    setUpscaleResult(null);
    try {
      const result = await api.upscaleImage(id, scale);
      setUpscaleResult(result);
      refreshGallery();
    } catch (err) {
      setUpscaleError(err instanceof Error ? err.message : "Upscale failed");
    } finally {
      setUpscaling(false);
    }
  };

  const handleFaceRestore = async (id: string) => {
    setFaceRestoring(true);
    setFaceRestoreError(null);
    setFaceRestoreResult(null);
    try {
      const result = await api.restoreFaces(id);
      setFaceRestoreResult(result);
      refreshGallery();
    } catch (err) {
      setFaceRestoreError(err instanceof Error ? err.message : "Face restore failed");
    } finally {
      setFaceRestoring(false);
    }
  };

  const handleEnhance = async (id: string) => {
    setEnhancing(true);
    setEnhanceError(null);
    setEnhanceResult(null);
    try {
      const result = await api.enhanceImage(id, 4);
      setEnhanceResult(result);
      refreshGallery();
    } catch (err) {
      setEnhanceError(err instanceof Error ? err.message : "Enhance failed");
    } finally {
      setEnhancing(false);
    }
  };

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
                <div className="gallery__post-process">
                  <button
                    className="gallery__action-btn"
                    onClick={() => handleUpscale(selected.id, 2)}
                    disabled={upscaling || faceRestoring || enhancing}
                    title="Upscale 2x with Real-ESRGAN"
                  >
                    2x
                  </button>
                  <button
                    className="gallery__action-btn"
                    onClick={() => handleUpscale(selected.id, 4)}
                    disabled={upscaling || faceRestoring || enhancing}
                    title="Upscale 4x with Real-ESRGAN"
                  >
                    4x
                  </button>
                  <button
                    className="gallery__action-btn"
                    onClick={() => handleFaceRestore(selected.id)}
                    disabled={upscaling || faceRestoring || enhancing}
                    title="Restore faces using GFPGAN"
                  >
                    Fix Faces
                  </button>
                  <button
                    className="gallery__action-btn gallery__action-btn--enhance"
                    onClick={() => handleEnhance(selected.id)}
                    disabled={upscaling || faceRestoring || enhancing}
                    title="Fix faces + upscale 4x (optimal order)"
                  >
                    Enhance
                  </button>
                  {(upscaling || faceRestoring || enhancing) && (
                    <span className="gallery__spinner" />
                  )}
                </div>

                {upscaleResult && (
                  <div className="gallery__result-info">
                    {upscaleResult.upscaled_size[0]}x{upscaleResult.upscaled_size[1]} &middot;
                    {upscaleResult.model} &middot; {upscaleResult.time_seconds}s
                  </div>
                )}
                {upscaleError && <div className="gallery__result-error">{upscaleError}</div>}

                {faceRestoreResult && (
                  <div className="gallery__result-info">
                    {faceRestoreResult.num_faces_restored} face{faceRestoreResult.num_faces_restored !== 1 ? "s" : ""} restored &middot;
                    {faceRestoreResult.model} &middot; {faceRestoreResult.time_seconds}s
                  </div>
                )}
                {faceRestoreResult?.num_faces_detected === 0 && (
                  <div className="gallery__result-info">No faces detected</div>
                )}
                {faceRestoreError && <div className="gallery__result-error">{faceRestoreError}</div>}

                {enhanceResult && (
                  <div className="gallery__result-info">
                    {enhanceResult.output_size[0]}x{enhanceResult.output_size[1]} &middot;
                    {enhanceResult.faces_restored} face{enhanceResult.faces_restored !== 1 ? "s" : ""} fixed &middot;
                    {enhanceResult.total_time}s
                  </div>
                )}
                {enhanceError && <div className="gallery__result-error">{enhanceError}</div>}

                <div className="gallery__detail-btns">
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
            onClick={() => { clearPostProcessState(); setSelected(entry); }}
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

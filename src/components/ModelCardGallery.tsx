/**
 * Example image carousel for the Model Card.
 * Keyboard nav: Left/Right arrows, Home/End. Click thumbnail to jump.
 * Falls back to single placeholder if `images` is empty.
 */

import { useEffect, useRef, useState } from "react";
import type { ExampleImage } from "../lib/apiTypes";

interface Props {
  images: ExampleImage[];
  modelName: string;
}

export default function ModelCardGallery({ images, modelName }: Props) {
  const [index, setIndex] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (index >= images.length) setIndex(0);
  }, [images.length, index]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const handler = (e: KeyboardEvent) => {
      // Only respond when focus is inside the gallery
      if (!el.contains(document.activeElement)) return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setIndex((i) => Math.max(0, i - 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setIndex((i) => Math.min(images.length - 1, i + 1));
      } else if (e.key === "Home") {
        e.preventDefault();
        setIndex(0);
      } else if (e.key === "End") {
        e.preventDefault();
        setIndex(Math.max(0, images.length - 1));
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [images.length]);

  if (images.length === 0) {
    return (
      <div className="model-card__gallery model-card__gallery--empty">
        <div className="model-card__gallery-placeholder">No example images</div>
      </div>
    );
  }

  const current = images[index];

  return (
    <div className="model-card__gallery" ref={containerRef} tabIndex={0} aria-label={`${modelName} example images`}>
      <div className="model-card__gallery-hero">
        <img
          src={current.url}
          alt={`${modelName} example ${index + 1}`}
          loading="lazy"
          onError={(e) => {
            (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
          }}
        />
      </div>
      {images.length > 1 && (
        <div className="model-card__gallery-thumbs" role="tablist">
          {images.map((img, i) => (
            <button
              key={img.url}
              type="button"
              role="tab"
              aria-selected={i === index}
              className={
                i === index
                  ? "model-card__gallery-thumb model-card__gallery-thumb--active"
                  : "model-card__gallery-thumb"
              }
              onClick={() => setIndex(i)}
            >
              <img src={img.thumbnail_url ?? img.url} alt="" loading="lazy" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

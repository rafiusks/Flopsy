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
        data-entry-id={entry.id}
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

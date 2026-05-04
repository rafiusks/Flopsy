/**
 * GalleryCard — single image card for the masonry grid.
 *
 * Renders the image at its native aspect ratio with a hover/focus
 * overlay showing truncated prompt + key params (model, dims, steps).
 */

import { memo } from "react";
import type { GalleryEntry } from "../lib/apiTypes";
import { galleryClient } from "../lib/apiClients/galleryClient";
import { truncate, modelBaseName } from "../lib/formatting";

interface Props {
  entry: GalleryEntry;
  top: number;
  left: number;
  width: number;
  onSelect: (entry: GalleryEntry) => void;
}

export default memo(function GalleryCard({ entry, top, left, width, onSelect }: Props) {
  const aspectHeight = entry.width > 0 && entry.height > 0
    ? `${(entry.height / entry.width) * 100}%`
    : "100%";

  return (
    <div
      role="listitem"
      style={{ position: "absolute", top, left, width }}
      className="masonry__item"
    >
      <button
        className="masonry__card"
        onClick={() => onSelect(entry)}
        aria-label={truncate(entry.prompt, 60)}
        data-entry-id={entry.id}
      >
        <div className="masonry__card-sizer" style={{ paddingBottom: aspectHeight }}>
          {entry.has_image ? (
            <img
              src={galleryClient.getGalleryImageUrl(entry.id)}
              alt={truncate(entry.prompt)}
              className="masonry__card-img"
              loading="lazy"
            />
          ) : (
            <div className="masonry__card-missing">No image</div>
          )}
        </div>
        <div className="masonry__overlay">
          <span className="masonry__overlay-prompt">
            {truncate(entry.prompt, 100)}
          </span>
          <span className="masonry__overlay-meta">
            {modelBaseName(entry.model_id)} &middot; {entry.width}&times;{entry.height} &middot; {entry.steps} steps
          </span>
        </div>
      </button>
    </div>
  );
});

/**
 * One card in the Library Grid.
 */

import type { LocalModelInfo } from "../lib/apiTypes";
import { formatMB, modelBaseName, archLabel, relativeUsed } from "../lib/formatting";

interface Props {
  model: LocalModelInfo;
  onClick: () => void;
}

export default function LibraryCard({ model, onClick }: Props) {
  return (
    <button type="button" className="library-card" onClick={onClick}>
      <div className="library-card__hero">
        {/* No preview image source for local-only entries; placeholder until
            we wire a thumbnail cache. */}
        <div className="library-card__hero-placeholder" aria-hidden="true">
          {modelBaseName(model.id).slice(0, 2).toUpperCase()}
        </div>
        {model.is_loaded && (
          <span className="library-card__loaded-badge">Loaded</span>
        )}
      </div>
      <div className="library-card__body">
        <div className="library-card__name">{modelBaseName(model.id)}</div>
        <div className="library-card__meta">
          <span className="library-card__arch">{archLabel(model.arch)}</span>
          <span className="library-card__sep">·</span>
          <span>{formatMB(model.size_mb)}</span>
          <span className="library-card__sep">·</span>
          <span>{relativeUsed(model.last_used_at)}</span>
        </div>
      </div>
    </button>
  );
}

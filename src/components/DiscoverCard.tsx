/**
 * One card in the Discover Grid.
 */

import { useState } from "react";
import type { RemoteModelInfo, DownloadTask } from "../lib/apiTypes";
import { formatMB, modelBaseName, compatibilityColor } from "../lib/formatting";

interface Props {
  model: RemoteModelInfo;
  download?: DownloadTask | null;
  isLocal?: boolean;
  onClick: () => void;
}

const SOURCE_LABELS: Record<string, string> = {
  featured: "Featured", huggingface: "HF", civitai: "Civitai",
};

export default function DiscoverCard({ model, download, isLocal, onClick }: Props) {
  const [broken, setBroken] = useState(false);
  const dotColor = compatibilityColor(model.compatibility);

  return (
    <button type="button" className="discover-card" onClick={onClick}>
      <div className="discover-card__hero">
        {broken || !model.preview_url ? (
          <div className="discover-card__hero-placeholder">{modelBaseName(model.id).slice(0, 2).toUpperCase()}</div>
        ) : (
          <img
            src={model.preview_url}
            alt=""
            loading="lazy"
            onError={() => setBroken(true)}
          />
        )}
        {isLocal && <span className="discover-card__local-badge">Local</span>}
        {download && (download.status === "downloading" || download.status === "queued") && (
          <div className="discover-card__progress-overlay">
            {Math.round(download.progress * 100)}%
          </div>
        )}
      </div>
      <div className="discover-card__body">
        <div className="discover-card__name">{modelBaseName(model.id)}</div>
        <div className="discover-card__meta">
          <span className="discover-card__source">{SOURCE_LABELS[model.source] ?? model.source}</span>
          {model.author && <><span className="discover-card__sep">·</span><span>{model.author}</span></>}
        </div>
        <div className="discover-card__meta">
          <span style={{ color: dotColor }}>●</span>
          <span>{formatMB(model.size_mb)}</span>
        </div>
      </div>
    </button>
  );
}

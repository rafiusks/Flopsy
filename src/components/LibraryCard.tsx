/**
 * One card in the Library Grid.
 */

import { LocalModelInfo } from "../lib/api";
import { formatMB, modelBaseName } from "../lib/formatting";

interface Props {
  model: LocalModelInfo;
  onClick: () => void;
}

function relativeUsed(ts: number | null): string {
  if (ts === null) return "Never";
  const sec = Date.now() / 1000 - ts;
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`;
  if (sec < 604800) return `${Math.floor(sec / 86400)}d`;
  if (sec < 2629800) return `${Math.floor(sec / 604800)}w`;
  if (sec < 31557600) return `${Math.floor(sec / 2629800)}mo`;
  return `${Math.floor(sec / 31557600)}y`;
}

const ARCH_LABELS: Record<string, string> = {
  sd15: "SD 1.5", sd21: "SD 2.1", sdxl: "SDXL",
  pony: "Pony", illustrious: "Illustrious", noob: "NoobAI",
  sd3: "SD 3", flux: "FLUX", "z-image": "Z-Image", other: "Other",
};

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
          <span className="library-card__arch">{ARCH_LABELS[model.arch] ?? model.arch}</span>
          <span className="library-card__sep">·</span>
          <span>{formatMB(model.size_mb)}</span>
          <span className="library-card__sep">·</span>
          <span>{relativeUsed(model.last_used_at)}</span>
        </div>
      </div>
    </button>
  );
}

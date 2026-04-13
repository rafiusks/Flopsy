/**
 * Library tab grid. Fetches /api/models/local on mount, groups by arch,
 * sorts each group by last_used_at DESC, renders LibraryCards.
 *
 * Default sort puts the currently-loaded model at the top of its group,
 * eliminating the need for a separate "currently loaded" strip behavior.
 *
 * Storage breakdown popover triggers /api/downloads/disk for totals.
 */

import { useEffect, useMemo, useState } from "react";
import { api, LocalModelInfo, DiskUsage } from "../lib/api";
import { formatMB } from "../lib/formatting";
import LibraryCard from "./LibraryCard";

interface Props {
  onSelectModel: (model: LocalModelInfo) => void;
  onBrowseDiscover: () => void;
}

const ARCH_ORDER = ["flux", "sd3", "z-image", "sdxl", "pony", "illustrious", "noob", "sd21", "sd15", "other"];
const ARCH_TITLES: Record<string, string> = {
  sd15: "Stable Diffusion 1.5",
  sd21: "Stable Diffusion 2.1",
  sdxl: "SDXL",
  pony: "Pony",
  illustrious: "Illustrious",
  noob: "NoobAI",
  sd3: "Stable Diffusion 3",
  flux: "FLUX",
  "z-image": "Z-Image",
  other: "Other",
};

export default function LibraryGrid({ onSelectModel, onBrowseDiscover }: Props) {
  const [models, setModels] = useState<LocalModelInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [disk, setDisk] = useState<DiskUsage | null>(null);
  const [showBreakdown, setShowBreakdown] = useState(false);

  const refresh = () => {
    setError(null);
    api.getLocalModels()
      .then(setModels)
      .catch((e) => setError(e.message ?? "Failed to load library"));
    api.getDiskUsage().then(setDisk).catch(() => {});
  };

  useEffect(refresh, []);

  const grouped = useMemo(() => {
    if (!models) return null;
    const byArch: Record<string, LocalModelInfo[]> = {};
    for (const m of models) {
      const k = m.arch || "other";
      (byArch[k] ??= []).push(m);
    }
    for (const arr of Object.values(byArch)) {
      arr.sort((a, b) => {
        // Loaded model sorts to the top.
        if (a.is_loaded !== b.is_loaded) return a.is_loaded ? -1 : 1;
        const at = a.last_used_at ?? 0;
        const bt = b.last_used_at ?? 0;
        return bt - at;
      });
    }
    return ARCH_ORDER
      .map((k) => ({ arch: k, items: byArch[k] ?? [] }))
      .filter((g) => g.items.length > 0);
  }, [models]);

  const totalCount = models?.length ?? 0;
  const totalMb = useMemo(() => {
    if (!models) return 0;
    return models.reduce((acc, m) => acc + m.size_mb, 0);
  }, [models]);

  if (error) {
    return (
      <div className="library-grid__error">
        <p>{error}</p>
        <button onClick={refresh}>Retry</button>
      </div>
    );
  }

  if (models === null) {
    return <div className="library-grid__loading">Loading library…</div>;
  }

  if (models.length === 0) {
    return (
      <div className="library-grid__empty">
        <p>No models installed yet.</p>
        <button className="library-grid__cta" onClick={onBrowseDiscover}>
          Browse Discover
        </button>
      </div>
    );
  }

  return (
    <div className="library-grid">
      <div className="library-grid__header">
        <div>
          <strong>{totalCount}</strong> models · <strong>{formatMB(totalMb)}</strong>
        </div>
        <button
          className="library-grid__breakdown-toggle"
          onClick={() => setShowBreakdown((s) => !s)}
        >
          Storage breakdown {showBreakdown ? "▴" : "▾"}
        </button>
      </div>

      {showBreakdown && (
        <div className="library-grid__breakdown">
          {grouped?.map((g) => {
            const groupMb = g.items.reduce((acc, m) => acc + m.size_mb, 0);
            return (
              <div key={g.arch} className="library-grid__breakdown-row">
                <span>{ARCH_TITLES[g.arch] ?? g.arch}</span>
                <span>{formatMB(groupMb)}</span>
              </div>
            );
          })}
          {disk && (
            <div className="library-grid__breakdown-row library-grid__breakdown-total">
              <span>Free disk</span>
              <span>{formatMB(disk.free_disk_mb)}</span>
            </div>
          )}
        </div>
      )}

      {grouped?.map((g) => (
        <section key={g.arch} className="library-grid__group">
          <h2 className="library-grid__group-title">{ARCH_TITLES[g.arch] ?? g.arch}</h2>
          <div className="library-grid__items">
            {g.items.map((m) => (
              <LibraryCard key={m.id} model={m} onClick={() => onSelectModel(m)} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

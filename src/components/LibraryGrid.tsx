/**
 * Library tab grid. Receives the canonical local-models list from the parent
 * (ModelsScreen), groups by arch, sorts each group by last_used_at DESC, and
 * renders LibraryCards.
 *
 * Default sort puts the currently-loaded model at the top of its group,
 * eliminating the need for a separate "currently loaded" strip behavior.
 *
 * Storage breakdown popover triggers /api/downloads/disk for totals.
 */

import { useEffect, useMemo, useState } from "react";
import { api, LocalModelInfo, DiskUsage } from "../lib/api";
import { formatMB, archLabel, ARCH_ORDER } from "../lib/formatting";
import LibraryCard from "./LibraryCard";

interface Props {
  models: LocalModelInfo[];
  onSelectModel: (model: LocalModelInfo) => void;
  onBrowseDiscover: () => void;
}

export default function LibraryGrid({ models, onSelectModel, onBrowseDiscover }: Props) {
  const [disk, setDisk] = useState<DiskUsage | null>(null);
  const [showBreakdown, setShowBreakdown] = useState(false);

  // Disk usage is independent of the local-models list (it counts free disk
  // space) so it stays owned by this component.
  useEffect(() => {
    api.getDiskUsage().then(setDisk).catch(() => {});
  }, []);

  const grouped = useMemo(() => {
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

  const totalCount = models.length;
  const totalMb = useMemo(
    () => models.reduce((acc, m) => acc + m.size_mb, 0),
    [models],
  );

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
          {grouped.map((g) => {
            const groupMb = g.items.reduce((acc, m) => acc + m.size_mb, 0);
            return (
              <div key={g.arch} className="library-grid__breakdown-row">
                <span>{archLabel(g.arch)}</span>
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

      {grouped.map((g) => (
        <section key={g.arch} className="library-grid__group">
          <h2 className="library-grid__group-title">{archLabel(g.arch)}</h2>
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

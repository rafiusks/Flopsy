/**
 * Discover tab grid. Browse-first with source as a filter.
 *
 * Data path A (no query): /api/sources/discover (cached merged list).
 * Data path B (query):    /api/sources/search/hf + /api/sources/search/civitai
 *                         + featured client-side filter.
 *
 * Filters and sort are client-side. Facet counts are computed in a single
 * useMemo([merged, activeFilters]) pass.
 *
 * Download polling is gated:
 *   (a) only runs if any visible card is in a downloading state, OR
 *   (b) at least one download is in flight for any tab
 *   (c) pauses on document.hidden, resumes on visibilitychange
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { api, RemoteModelInfo, DownloadTask, LocalModelInfo } from "../lib/api";
import { loadJSON, saveJSON } from "../lib/storage";
import { archLabel } from "../lib/formatting";
import DiscoverCard from "./DiscoverCard";

interface Props {
  onSelectModel: (model: RemoteModelInfo) => void;
  localModels: LocalModelInfo[];
}

interface Filters {
  sources: { featured: boolean; huggingface: boolean; civitai: boolean };
  archs: Set<string>;
  compatibility: "all" | "compatible";
}

interface PersistedFilters {
  sources: { featured: boolean; huggingface: boolean; civitai: boolean };
  archs: string[];
  compatibility: "all" | "compatible";
}

type SortKey = "popular" | "downloads" | "newest" | "size_asc" | "size_desc";

const FILTERS_STORAGE_KEY = "flopsy:discover-filters";
const POLL_INTERVAL_MS = 2000;

// Filter sidebar arch order — base families first, fine-tunes after.
const ARCHS = ["sdxl", "pony", "illustrious", "noob", "sd15", "sd21", "sd3", "flux", "z-image"];

function defaultFilters(): Filters {
  return {
    sources: { featured: true, huggingface: true, civitai: true },
    archs: new Set(),
    compatibility: "all",
  };
}

export default function DiscoverGrid({ onSelectModel, localModels }: Props) {
  const [merged, setMerged] = useState<RemoteModelInfo[] | null>(null);
  const [sourcesStatus, setSourcesStatus] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<RemoteModelInfo[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [filters, setFilters] = useState<Filters>(() => {
    const persisted = loadJSON<PersistedFilters>(FILTERS_STORAGE_KEY);
    if (!persisted) return defaultFilters();
    return {
      sources: persisted.sources ?? defaultFilters().sources,
      archs: new Set(persisted.archs ?? []),
      compatibility: persisted.compatibility ?? "all",
    };
  });
  const [sort, setSort] = useState<SortKey>("popular");
  const [downloads, setDownloads] = useState<DownloadTask[]>([]);

  // Local ids are safe-names (`org--repo`); remote ids are HF form (`org/repo`).
  const localIds = useMemo(() => new Set(localModels.map((m) => m.id)), [localModels]);
  const isLocalMatch = (remoteId: string) => localIds.has(remoteId.replace(/\//g, "--"));

  // Persist filters
  useEffect(() => {
    saveJSON(FILTERS_STORAGE_KEY, {
      sources: filters.sources,
      archs: Array.from(filters.archs),
      compatibility: filters.compatibility,
    });
  }, [filters]);

  // Initial merged fetch
  const refreshMerged = () => {
    setError(null);
    api.getDiscover()
      .then((r) => {
        setMerged(r.models);
        setSourcesStatus(r.sources_status);
      })
      .catch((e) => setError(e.message ?? "Failed to load Discover"));
  };
  useEffect(() => {
    refreshMerged();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Debounced search
  useEffect(() => {
    if (!query.trim()) {
      setSearchResults(null);
      return;
    }
    const handle = setTimeout(async () => {
      setSearching(true);
      try {
        const promises: Promise<RemoteModelInfo[]>[] = [];
        if (filters.sources.huggingface) promises.push(api.searchHuggingFace(query, 30));
        if (filters.sources.civitai) promises.push(api.searchCivitai(query, 30));
        const results = await Promise.all(promises);
        const combined = ([] as RemoteModelInfo[]).concat(...results);
        // Add featured matches client-side
        if (filters.sources.featured && merged) {
          const lc = query.toLowerCase();
          const featuredMatches = merged.filter(
            (m) => m.source === "featured" && (
              m.id.toLowerCase().includes(lc) ||
              m.name.toLowerCase().includes(lc)
            ),
          );
          combined.unshift(...featuredMatches);
        }
        // Dedupe by id
        const seen = new Set<string>();
        setSearchResults(combined.filter((m) => {
          if (seen.has(m.id)) return false;
          seen.add(m.id);
          return true;
        }));
      } catch (e: any) {
        setError(e.message ?? "Search failed");
      } finally {
        setSearching(false);
      }
    }, 400);
    return () => clearTimeout(handle);
  }, [query, filters.sources.huggingface, filters.sources.civitai, filters.sources.featured, merged]);

  // Source list comes from either merged or searchResults
  const baseList = searchResults ?? merged ?? [];

  const filtered = useMemo(() => {
    return baseList.filter((m) => {
      if (!filters.sources[m.source as keyof typeof filters.sources]) return false;
      if (filters.archs.size > 0 && !filters.archs.has(m.arch)) return false;
      if (filters.compatibility === "compatible" && m.compatibility === "incompatible") return false;
      return true;
    });
  }, [baseList, filters]);

  // Single-pass facet counts
  const facetCounts = useMemo(() => {
    const arch: Record<string, number> = {};
    const source: Record<string, number> = { featured: 0, huggingface: 0, civitai: 0 };
    for (const m of baseList) {
      if (m.arch) arch[m.arch] = (arch[m.arch] ?? 0) + 1;
      if (m.source in source) source[m.source]++;
    }
    return { arch, source };
  }, [baseList]);

  const sorted = useMemo(() => {
    const arr = [...filtered];
    switch (sort) {
      case "downloads": arr.sort((a, b) => b.downloads - a.downloads); break;
      case "size_asc":  arr.sort((a, b) => a.size_mb - b.size_mb); break;
      case "size_desc": arr.sort((a, b) => b.size_mb - a.size_mb); break;
      case "popular":   arr.sort((a, b) => b.likes - a.likes); break;
      // "newest" stays in source order since we don't have a created_at field
    }
    return arr;
  }, [filtered, sort]);

  // Gated download polling
  const visibleHasDownloading = useMemo(
    () => sorted.some((m) => downloads.some((d) =>
      d.model_id === m.id && (d.status === "downloading" || d.status === "queued")
    )),
    [sorted, downloads],
  );
  const anyInFlight = downloads.some((d) => d.status === "downloading" || d.status === "queued");

  // Change-detection guard: each poll returns a fresh array, so without this
  // every 2-second tick re-renders DiscoverGrid + every DiscoverCard even
  // when nothing actually moved. Compare by (id, status, progress) tuples
  // and bail out early if unchanged.
  const downloadsSnapshotRef = useRef<string>("");
  const updateDownloadsIfChanged = (list: DownloadTask[]) => {
    const snapshot = list
      .map((d) => `${d.model_id}:${d.status}:${d.progress}`)
      .join("|");
    if (snapshot === downloadsSnapshotRef.current) return;
    downloadsSnapshotRef.current = snapshot;
    setDownloads(list);
  };

  useEffect(() => {
    let timer: number | null = null;
    let cancelled = false;
    const tick = async () => {
      if (document.hidden) return;
      try {
        const list = await api.getDownloads();
        if (!cancelled) updateDownloadsIfChanged(list);
      } catch {
        // ignore poll errors
      }
    };
    const start = () => {
      tick();
      timer = window.setInterval(tick, POLL_INTERVAL_MS);
    };
    const stop = () => {
      if (timer !== null) { window.clearInterval(timer); timer = null; }
    };

    if (visibleHasDownloading || anyInFlight) start();

    const handleVisibility = () => {
      if (document.hidden) {
        stop();
      } else if (visibleHasDownloading || anyInFlight) {
        start();
      }
    };
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      cancelled = true;
      stop();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [visibleHasDownloading, anyInFlight]);

  const toggleArch = (a: string) => {
    setFilters((f) => {
      const next = new Set(f.archs);
      if (next.has(a)) next.delete(a); else next.add(a);
      return { ...f, archs: next };
    });
  };

  const toggleSource = (key: keyof Filters["sources"]) => {
    setFilters((f) => {
      const enabled = Object.entries(f.sources).filter(([, v]) => v).map(([k]) => k);
      // Refuse to disable the last enabled source
      if (f.sources[key] && enabled.length === 1) return f;
      return { ...f, sources: { ...f.sources, [key]: !f.sources[key] } };
    });
  };

  const resetFilters = () => setFilters(defaultFilters());

  if (error && !merged) {
    return (
      <div className="discover-grid__error">
        <p>{error}</p>
        <button onClick={refreshMerged}>Retry</button>
      </div>
    );
  }

  return (
    <div className="discover-grid">
      <aside className="discover-grid__filters">
        <input
          type="search"
          placeholder="Search models…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="discover-grid__search"
        />

        <fieldset>
          <legend>Source</legend>
          {(["featured", "huggingface", "civitai"] as const).map((s) => (
            <label key={s} className="discover-grid__filter-row">
              <input
                type="checkbox"
                checked={filters.sources[s]}
                onChange={() => toggleSource(s)}
              />
              <span>{s === "huggingface" ? "HuggingFace" : s.charAt(0).toUpperCase() + s.slice(1)}</span>
              <span className="discover-grid__filter-count">({facetCounts.source[s] ?? 0})</span>
            </label>
          ))}
        </fieldset>

        <fieldset>
          <legend>Architecture</legend>
          {ARCHS.map((a) => (
            <label key={a} className="discover-grid__filter-row">
              <input
                type="checkbox"
                checked={filters.archs.has(a)}
                onChange={() => toggleArch(a)}
              />
              <span>{archLabel(a)}</span>
              <span className="discover-grid__filter-count">({facetCounts.arch[a] ?? 0})</span>
            </label>
          ))}
        </fieldset>

        <fieldset>
          <legend>Compatibility</legend>
          <label className="discover-grid__filter-row">
            <input
              type="radio"
              name="compat"
              checked={filters.compatibility === "all"}
              onChange={() => setFilters((f) => ({ ...f, compatibility: "all" }))}
            />
            <span>All</span>
          </label>
          <label className="discover-grid__filter-row">
            <input
              type="radio"
              name="compat"
              checked={filters.compatibility === "compatible"}
              onChange={() => setFilters((f) => ({ ...f, compatibility: "compatible" }))}
            />
            <span>Compatible only</span>
          </label>
        </fieldset>
      </aside>

      <main className="discover-grid__results">
        <div className="discover-grid__toolbar">
          <div>
            {searching ? "Searching…" : `${sorted.length} models`}
          </div>
          <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            <option value="popular">Most liked</option>
            <option value="downloads">Most downloaded</option>
            <option value="size_asc">Size — small first</option>
            <option value="size_desc">Size — large first</option>
          </select>
        </div>

        {Object.entries(sourcesStatus).filter(([, v]) => v !== "ok").map(([k, v]) => (
          <div key={k} className="discover-grid__warning">
            {k === "civitai" && v.includes("region")
              ? "Civitai unavailable in your region"
              : `${k}: ${v}`}
          </div>
        ))}

        {sorted.length === 0 ? (
          <div className="discover-grid__empty">
            <p>No results.</p>
            <button onClick={resetFilters}>Reset filters</button>
          </div>
        ) : (
          <div className="discover-grid__items">
            {sorted.map((m) => (
              <DiscoverCard
                key={`${m.source}-${m.id}`}
                model={m}
                isLocal={isLocalMatch(m.id)}
                download={downloads.find((d) => d.model_id === m.id) ?? null}
                onClick={() => onSelectModel(m)}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

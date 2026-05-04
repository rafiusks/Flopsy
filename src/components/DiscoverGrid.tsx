/**
 * Discover tab grid. Browse-first with source as a filter.
 *
 * Data path A (no query): /api/sources/discover (cached merged list).
 * Data path B (query):    /api/sources/search/hf + /api/sources/search/civitai
 *                         + featured client-side filter.
 *
 * Backend discovery/search state is owned by the model catalog provider.
 * Filters and sort are client-side view preferences.
 *
 * Download state is supplied by the model catalog provider through
 * useDownloads(); polling is shared app-wide and pauses while hidden.
 */

import { useEffect, useMemo, useState } from "react";
import type { RemoteModelInfo, LocalModelInfo } from "../lib/apiTypes";
import { getOptionalPreference, preferenceKeys, setPreference } from "../lib/preferences";
import { archLabel } from "../lib/formatting";
import { useDownloads } from "../hooks/useDownloads";
import { useModelDiscovery } from "../hooks/useModelCatalog";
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
  const {
    discoverModels: merged,
    sourcesStatus,
    error,
    query,
    searchResults,
    searching,
    refresh: refreshDiscover,
    setQuery,
    setSearchSources,
  } = useModelDiscovery();
  const [filters, setFilters] = useState<Filters>(() => {
    const persisted = getOptionalPreference<PersistedFilters>(preferenceKeys.discoverFilters);
    if (!persisted) return defaultFilters();
    return {
      sources: persisted.sources ?? defaultFilters().sources,
      archs: new Set(persisted.archs ?? []),
      compatibility: persisted.compatibility ?? "all",
    };
  });
  const [sort, setSort] = useState<SortKey>("popular");
  const { tasks: downloads } = useDownloads();

  // Local ids are safe-names (`org--repo`); remote ids are HF form (`org/repo`).
  const localIds = useMemo(() => new Set(localModels.map((m) => m.id)), [localModels]);
  const isLocalMatch = (remoteId: string) => localIds.has(remoteId.replace(/\//g, "--"));

  // Persist filters
  useEffect(() => {
    setPreference(preferenceKeys.discoverFilters, {
      sources: filters.sources,
      archs: Array.from(filters.archs),
      compatibility: filters.compatibility,
    });
  }, [filters]);

  useEffect(() => {
    refreshDiscover();
    return () => setQuery("");
  }, [refreshDiscover, setQuery]);

  useEffect(() => {
    setSearchSources(filters.sources);
  }, [filters.sources, setSearchSources]);

  // Source list comes from either merged or searchResults
  const baseList = searchResults ?? merged ?? [];
  const initialLoading = !error && merged === null && searchResults === null && !query.trim();
  const searchPending = !!query.trim() && searchResults === null && !error;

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

  const downloadsById = useMemo(
    () => new Map(downloads.map((d) => [d.model_id, d])),
    [downloads],
  );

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
        <button onClick={refreshDiscover}>Retry</button>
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
            {initialLoading ? "Loading models…" : (searching || searchPending) ? "Searching…" : `${sorted.length} models`}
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

        {initialLoading || searchPending ? (
          <div className="discover-grid__loading" role="status" aria-live="polite">
            {searchPending ? "Searching model sources…" : "Loading model catalog…"}
          </div>
        ) : sorted.length === 0 ? (
          <div className="discover-grid__empty">
            <p>{query.trim() ? "No models match this search." : "No models match these filters."}</p>
            <button onClick={resetFilters}>Reset filters</button>
          </div>
        ) : (
          <div className="discover-grid__items">
            {sorted.map((m) => (
              <DiscoverCard
                key={`${m.source}-${m.id}`}
                model={m}
                isLocal={isLocalMatch(m.id)}
                download={downloadsById.get(m.id) ?? null}
                onClick={() => onSelectModel(m)}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

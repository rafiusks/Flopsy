/**
 * Grid of GGUF models from HuggingFace discover endpoint.
 *
 * Debounced search, client-side size filtering, compatibility dots
 * based on estimated Q4 RAM vs system RAM.
 */

import { useEffect, useRef, useState, useMemo, useCallback } from "react";
import { api, ChatDiscoverModel, SystemRAM } from "../lib/api";
import { formatNumber, modelBaseName } from "../lib/formatting";

interface Props {
  query: string;
  sizeFilter: string;
  systemRAM: SystemRAM | null;
  onSelect: (model: ChatDiscoverModel) => void;
}

/** Extract parameter count in billions from tags like "7b", "13B". */
function extractParamsB(tags: string[]): number | null {
  for (const tag of tags) {
    const m = tag.match(/(\d+(?:\.\d+)?)[bB]/);
    if (m) return parseFloat(m[1]);
  }
  return null;
}

/** Compatibility dot color: green/yellow/red/grey. */
function compatDot(paramsB: number | null, systemRAM: SystemRAM | null): string {
  if (paramsB === null) return "var(--text-muted)";
  if (!systemRAM) return "var(--text-muted)";
  const estimatedMB = paramsB * 0.6 * 1024;
  const headroom = systemRAM.total_ram_mb - 4096;
  if (estimatedMB <= headroom * 0.7) return "var(--green)";
  if (estimatedMB <= headroom) return "var(--yellow)";
  return "var(--red)";
}

/** Filter by size bucket. */
function matchesSizeFilter(paramsB: number | null, filter: string): boolean {
  if (filter === "all") return true;
  if (paramsB === null) return true; // unknown params pass through
  if (filter === "small") return paramsB <= 3;
  if (filter === "medium") return paramsB >= 4 && paramsB <= 9;
  if (filter === "large") return paramsB >= 10;
  return true;
}

export default function ChatModelGrid({ query, sizeFilter, systemRAM, onSelect }: Props) {
  const [models, setModels] = useState<ChatDiscoverModel[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  // Debounced discover fetch
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    const handle = setTimeout(async () => {
      try {
        const results = await api.chat.discover(query || undefined);
        if (!cancelled) setModels(results);
      } catch {
        if (!cancelled) setError("HuggingFace search failed — check your connection");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, query ? 500 : 0);
    return () => { cancelled = true; clearTimeout(handle); };
  }, [query]);

  const filtered = useMemo(() => {
    if (!models) return [];
    return models.filter((m) => {
      const paramsB = extractParamsB(m.tags);
      return matchesSizeFilter(paramsB, sizeFilter);
    });
  }, [models, sizeFilter]);

  const handleSelect = useCallback(
    (model: ChatDiscoverModel) => onSelect(model),
    [onSelect],
  );

  const handleRetry = useCallback(() => {
    setError(null);
    setLoading(true);
    api.chat.discover(query || undefined)
      .then((results) => { if (mountedRef.current) setModels(results); })
      .catch(() => { if (mountedRef.current) setError("HuggingFace search failed — check your connection"); })
      .finally(() => { if (mountedRef.current) setLoading(false); });
  }, [query]);

  // Loading state: skeleton cards
  if (loading) {
    return (
      <div className="chat-models__grid">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="chat-models__card chat-models__card--skeleton">
            <div className="chat-models__card-skeleton-line chat-models__card-skeleton-line--wide" />
            <div className="chat-models__card-skeleton-line" />
            <div className="chat-models__card-skeleton-line chat-models__card-skeleton-line--short" />
          </div>
        ))}
      </div>
    );
  }

  // Error state
  if (error) {
    return (
      <div className="chat-models__empty">
        <p>{error}</p>
        <button className="chat-models__retry-btn" onClick={handleRetry}>Retry</button>
      </div>
    );
  }

  // Empty results
  if (filtered.length === 0) {
    return (
      <div className="chat-models__empty">
        <p>{query ? `No GGUF models found for '${query}'` : "No GGUF models found"}</p>
      </div>
    );
  }

  return (
    <div className="chat-models__grid">
      {filtered.map((m) => {
        const paramsB = extractParamsB(m.tags);
        const dot = compatDot(paramsB, systemRAM);
        const repoName = modelBaseName(m.id);
        return (
          <button
            key={m.id}
            type="button"
            className="chat-models__card"
            onClick={() => handleSelect(m)}
          >
            <div className="chat-models__card-header">
              <span className="chat-models__card-name" title={repoName}>{repoName}</span>
              <span className="chat-models__card-dot" style={{ color: dot }}>●</span>
            </div>
            {m.author && <div className="chat-models__card-author">{m.author}</div>}
            <div className="chat-models__card-meta">
              {paramsB !== null && <span className="chat-models__card-tag">{paramsB}B</span>}
              {m.downloads != null && m.downloads > 0 && (
                <span>{formatNumber(m.downloads)} downloads</span>
              )}
              {m.likes != null && m.likes > 0 && (
                <span>{formatNumber(m.likes)} likes</span>
              )}
            </div>
          </button>
        );
      })}
    </div>
  );
}

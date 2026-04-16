/**
 * Compact list of GGUF models from HuggingFace discover endpoint.
 *
 * Debounced search, client-side size filtering + sorting,
 * compatibility dots, capability tags.
 */

import { useEffect, useRef, useState, useMemo, useCallback } from "react";
import { api, ChatDiscoverModel, SystemRAM } from "../lib/api";
import { formatNumber, modelBaseName } from "../lib/formatting";
import { SortKey } from "./ChatModelsTab";

interface Props {
  query: string;
  sizeFilter: string;
  sortKey: SortKey;
  systemRAM: SystemRAM | null;
  selectedId: string | null;
  onSelect: (model: ChatDiscoverModel) => void;
}

/** Known HuggingFace tags mapped to display labels. */
const TAG_MAP: Record<string, string> = {
  conversational: "Chat",
  "image-text-to-text": "Vision",
  "text-generation": "Text Gen",
  translation: "Translation",
};

/** CSS class suffix for each capability tag. */
const TAG_COLORS: Record<string, string> = {
  conversational: "blue",
  "image-text-to-text": "purple",
  "text-generation": "teal",
  translation: "orange",
};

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

/** Extract displayable capability tags from HF tags array. */
function capabilityTags(tags: string[]): { key: string; label: string; color: string }[] {
  const result: { key: string; label: string; color: string }[] = [];
  for (const tag of tags) {
    const label = TAG_MAP[tag];
    if (label) {
      result.push({ key: tag, label, color: TAG_COLORS[tag] ?? "blue" });
    }
  }
  return result;
}

/** Sort models by the chosen key. */
function sortModels(models: ChatDiscoverModel[], key: SortKey): ChatDiscoverModel[] {
  const sorted = [...models];
  switch (key) {
    case "downloads":
      sorted.sort((a, b) => (b.downloads ?? 0) - (a.downloads ?? 0));
      break;
    case "likes":
      sorted.sort((a, b) => (b.likes ?? 0) - (a.likes ?? 0));
      break;
    case "updated":
      sorted.sort((a, b) => (b.last_modified ?? "").localeCompare(a.last_modified ?? ""));
      break;
  }
  return sorted;
}

export default function ChatModelGrid({ query, sizeFilter, sortKey, systemRAM, selectedId, onSelect }: Props) {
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

  const processed = useMemo(() => {
    if (!models) return [];
    const filtered = models.filter((m) => {
      const paramsB = extractParamsB(m.tags);
      return matchesSizeFilter(paramsB, sizeFilter);
    });
    return sortModels(filtered, sortKey);
  }, [models, sizeFilter, sortKey]);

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

  // Loading state: skeleton rows
  if (loading) {
    return (
      <div className="chat-models__list">
        {Array.from({ length: 8 }).map((_, i) => (
          <div key={i} className="chat-models__row chat-models__row--skeleton">
            <div className="chat-models__row-skeleton-line chat-models__row-skeleton-line--wide" />
            <div className="chat-models__row-skeleton-line" />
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
  if (processed.length === 0) {
    return (
      <div className="chat-models__empty">
        <p>{query ? `No GGUF models found for '${query}'` : "No GGUF models found"}</p>
      </div>
    );
  }

  return (
    <div className="chat-models__list">
      {processed.map((m) => {
        const paramsB = extractParamsB(m.tags);
        const dot = compatDot(paramsB, systemRAM);
        const repoName = modelBaseName(m.id);
        const caps = capabilityTags(m.tags);
        const isActive = m.id === selectedId;
        return (
          <button
            key={m.id}
            type="button"
            className={`chat-models__row ${isActive ? "chat-models__row--active" : ""}`}
            onClick={() => handleSelect(m)}
          >
            <div className="chat-models__row-top">
              <span className="chat-models__row-name" title={m.id}>{repoName}</span>
              <span className="chat-models__row-dot" style={{ color: dot }}>●</span>
            </div>
            <div className="chat-models__row-bottom">
              {m.author && <span className="chat-models__row-author">{m.author}</span>}
              {paramsB !== null && <span className="chat-models__card-tag">{paramsB}B</span>}
              {caps.map((c) => (
                <span key={c.key} className={`chat-models__cap-tag chat-models__cap-tag--${c.color}`}>
                  {c.label}
                </span>
              ))}
              {m.downloads != null && m.downloads > 0 && (
                <span className="chat-models__row-stat">↓ {formatNumber(m.downloads)}</span>
              )}
            </div>
          </button>
        );
      })}
    </div>
  );
}

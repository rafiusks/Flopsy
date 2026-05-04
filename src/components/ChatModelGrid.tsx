/**
 * Compact list of GGUF models from HuggingFace discover endpoint.
 *
 * Debounced search, client-side size filtering + sorting,
 * compatibility dots, capability tags.
 */

import { useMemo, useCallback } from "react";
import type { ChatDiscoverModel, SystemRAM } from "../lib/apiTypes";
import { formatNumber, modelBaseName } from "../lib/formatting";
import {
  chatModelCapabilityTags,
  chatModelCompatibilityDot,
  ChatModelSizeFilter,
  ChatModelSortKey,
  extractChatModelParamsB,
  filterAndSortChatModels,
} from "../lib/chatModelDiscovery";
import { useChatModelDiscovery } from "../hooks/useChatModelDiscovery";

interface Props {
  query: string;
  sizeFilter: ChatModelSizeFilter;
  sortKey: ChatModelSortKey;
  systemRAM: SystemRAM | null;
  selectedId: string | null;
  onSelect: (model: ChatDiscoverModel) => void;
}

export default function ChatModelGrid({ query, sizeFilter, sortKey, systemRAM, selectedId, onSelect }: Props) {
  const { models, loading, error, retry } = useChatModelDiscovery(query);

  const processed = useMemo(() => {
    if (!models) return [];
    return filterAndSortChatModels(models, sizeFilter, sortKey);
  }, [models, sizeFilter, sortKey]);

  const handleSelect = useCallback(
    (model: ChatDiscoverModel) => onSelect(model),
    [onSelect],
  );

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
        <button className="chat-models__retry-btn" onClick={() => void retry()}>Retry</button>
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
        const paramsB = extractChatModelParamsB(m.tags);
        const dot = chatModelCompatibilityDot(paramsB, systemRAM);
        const repoName = modelBaseName(m.id);
        const caps = chatModelCapabilityTags(m.tags);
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

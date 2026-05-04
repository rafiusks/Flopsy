/**
 * Chat Models tab — two-column GGUF model browser/downloader.
 *
 * Left panel: local models, search, sort, size filter, compact model list.
 * Right panel: detail view for selected model or empty state.
 */

import { useState, useCallback } from "react";
import type { ChatDiscoverModel } from "../lib/apiTypes";
import {
  CHAT_MODEL_SIZE_FILTERS,
  CHAT_MODEL_SORT_OPTIONS,
  ChatModelSizeFilter,
  ChatModelSortKey,
} from "../lib/chatModelDiscovery";
import { formatMB } from "../lib/formatting";
import { useChatModelsCatalog } from "../hooks/useChatModelsCatalog";
import { AppSection } from "./IconRail";
import ChatModelGrid from "./ChatModelGrid";
import ChatModelDetail from "./ChatModelDetail";

interface Props {
  onNavigate?: (section: AppSection, params?: Record<string, unknown>) => void;
}

export default function ChatModelsTab({ onNavigate }: Props) {
  const { systemRAM, localModels, deleteLocalModel } = useChatModelsCatalog();
  const [selectedModel, setSelectedModel] = useState<ChatDiscoverModel | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [sizeFilter, setSizeFilter] = useState<ChatModelSizeFilter>("all");
  const [sortKey, setSortKey] = useState<ChatModelSortKey>("downloads");

  const handleLoadInChat = useCallback(
    (filename: string) => {
      onNavigate?.("chat", { loadModel: filename });
    },
    [onNavigate],
  );

  const handleDelete = useCallback(
    async (filename: string) => {
      const name = filename.replace(/\.gguf$/i, "");
      if (!window.confirm(`Delete ${name}? This cannot be undone.`)) return;
      try {
        await deleteLocalModel(filename);
      } catch {
        // silently fail — user can retry
      }
    },
    [deleteLocalModel],
  );

  const handleSelectModel = useCallback((model: ChatDiscoverModel) => {
    setSelectedModel(model);
  }, []);

  return (
    <div className="chat-models">
      {/* Left panel: sidebar */}
      <div className="chat-models__sidebar">
        {/* Local models section */}
        <section className="chat-models__local">
          <h3 className="chat-models__section-title">Downloaded Models</h3>
          {localModels.length === 0 ? (
            <p className="chat-models__local-empty">No chat models downloaded yet</p>
          ) : (
            <div className="chat-models__local-list">
              {localModels.map((entry) => {
                const name = entry.filename.replace(/\.gguf$/i, "");
                const sizeMB = Math.round(entry.size_bytes / (1024 * 1024));
                return (
                  <div key={entry.filename} className="chat-models__local-item">
                    <div className="chat-models__local-info">
                      <span className="chat-models__local-name">{name}</span>
                      <span className="chat-models__local-size">{formatMB(sizeMB)}</span>
                    </div>
                    <div className="chat-models__local-actions">
                      <button
                        className="chat-models__load-btn"
                        onClick={() => handleLoadInChat(entry.filename)}
                      >
                        Load in Chat →
                      </button>
                      <button
                        className="chat-models__delete-btn"
                        onClick={() => handleDelete(entry.filename)}
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Search bar */}
        <div className="chat-models__search-bar">
          <input
            type="search"
            className="chat-models__search"
            placeholder="Search GGUF models on HuggingFace..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>

        {/* Sort dropdown */}
        <div className="chat-models__sort-bar">
          <select
            className="chat-models__sort-select"
            value={sortKey}
            onChange={(e) => setSortKey(e.target.value as ChatModelSortKey)}
          >
            {CHAT_MODEL_SORT_OPTIONS.map(({ key, label }) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
        </div>

        {/* Size filter pills */}
        <div className="chat-models__filters">
          {CHAT_MODEL_SIZE_FILTERS.map(({ key, label }) => (
            <button
              key={key}
              className={`chat-models__filter-pill ${sizeFilter === key ? "chat-models__filter-pill--active" : ""}`}
              onClick={() => setSizeFilter(key)}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Model list */}
        <div className="chat-models__content">
          <ChatModelGrid
            query={searchQuery}
            sizeFilter={sizeFilter}
            sortKey={sortKey}
            systemRAM={systemRAM}
            selectedId={selectedModel?.id ?? null}
            onSelect={handleSelectModel}
          />
        </div>
      </div>

      {/* Right panel: detail or empty state */}
      <div className="chat-models__main">
        {selectedModel ? (
          <ChatModelDetail
            model={selectedModel}
            onNavigate={onNavigate}
          />
        ) : (
          <div className="chat-models__main-empty">
            <div className="chat-models__main-empty-icon">📦</div>
            <p className="chat-models__main-empty-title">Select a model</p>
            <p className="chat-models__main-empty-sub">
              Choose a model from the list to view details, download GGUF files, and load into Chat.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

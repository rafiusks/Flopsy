/**
 * Chat Models tab — GGUF model browser/downloader.
 *
 * Top: local models list with load/delete actions.
 * Below: search + size filter + grid/detail swap.
 */

import { useEffect, useState, useCallback } from "react";
import { api, ChatDiscoverModel, ChatModelEntry, SystemRAM } from "../lib/api";
import { formatMB } from "../lib/formatting";
import { AppSection } from "./IconRail";
import ChatModelGrid from "./ChatModelGrid";
import ChatModelDetail from "./ChatModelDetail";

interface Props {
  onNavigate?: (section: AppSection, params?: Record<string, unknown>) => void;
}

type SizeFilter = "all" | "small" | "medium" | "large";

const SIZE_FILTERS: { key: SizeFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "small", label: "Small (≤3B)" },
  { key: "medium", label: "Medium (4-9B)" },
  { key: "large", label: "Large (10B+)" },
];

export default function ChatModelsTab({ onNavigate }: Props) {
  const [systemRAM, setSystemRAM] = useState<SystemRAM | null>(null);
  const [localModels, setLocalModels] = useState<ChatModelEntry[]>([]);
  const [selectedModel, setSelectedModel] = useState<ChatDiscoverModel | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [sizeFilter, setSizeFilter] = useState<SizeFilter>("all");

  // Fetch system RAM once
  useEffect(() => {
    api.chat.getSystemRAM().then(setSystemRAM).catch(() => {});
  }, []);

  // Fetch local GGUF models
  const refreshLocal = useCallback(() => {
    api.chat.getModels().then(setLocalModels).catch(() => setLocalModels([]));
  }, []);
  useEffect(refreshLocal, [refreshLocal]);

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
        await api.chat.deleteModel(filename);
        refreshLocal();
      } catch {
        // silently fail — user can retry
      }
    },
    [refreshLocal],
  );

  const handleSelectModel = useCallback((model: ChatDiscoverModel) => {
    setSelectedModel(model);
  }, []);

  const handleBack = useCallback(() => {
    setSelectedModel(null);
  }, []);

  // If showing detail, render detail view
  if (selectedModel) {
    return (
      <ChatModelDetail
        model={selectedModel}
        onBack={handleBack}
        onNavigate={onNavigate}
      />
    );
  }

  return (
    <div className="chat-models">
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

      {/* Size filter pills */}
      <div className="chat-models__filters">
        {SIZE_FILTERS.map(({ key, label }) => (
          <button
            key={key}
            className={`chat-models__filter-pill ${sizeFilter === key ? "chat-models__filter-pill--active" : ""}`}
            onClick={() => setSizeFilter(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Grid */}
      <div className="chat-models__content">
        <ChatModelGrid
          query={searchQuery}
          sizeFilter={sizeFilter}
          systemRAM={systemRAM}
          onSelect={handleSelectModel}
        />
      </div>
    </div>
  );
}

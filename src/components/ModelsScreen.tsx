/**
 * Top-level Models screen. Owns:
 *   - tab state (library | discover) persisted to localStorage
 *   - selected model id (per tab) for grid <-> ModelCard swap
 *   - `[` / `]` keyboard shortcuts to flip tabs (input-focus guarded)
 *   - the canonical local-models list, shared with both LibraryGrid and
 *     DiscoverGrid so neither has to refetch on its own mount.
 *
 * The Model Card is a single shared component used by both tabs.
 */

import { useEffect, useState, useCallback } from "react";
import { api, ModelInfo, LocalModelInfo, RemoteModelInfo } from "../lib/api";
import { loadJSON, saveJSON } from "../lib/storage";
import LibraryGrid from "./LibraryGrid";
import DiscoverGrid from "./DiscoverGrid";
import ModelCard from "./ModelCard";

type Tab = "library" | "discover";
const TAB_STORAGE_KEY = "flopsy:models-tab";

interface Props {
  models: ModelInfo[];
  onSelectModel: (model: ModelInfo) => void;
}

export default function ModelsScreen({ models, onSelectModel }: Props) {
  const [tab, setTab] = useState<Tab>(() => loadJSON<Tab>(TAB_STORAGE_KEY) ?? "library");
  const [selectedRemote, setSelectedRemote] = useState<RemoteModelInfo | null>(null);
  const [selectedLocal, setSelectedLocal] = useState<LocalModelInfo | null>(null);
  const [localModels, setLocalModels] = useState<LocalModelInfo[]>([]);

  useEffect(() => {
    saveJSON(TAB_STORAGE_KEY, tab);
  }, [tab]);

  // Single source of truth for local models — both child grids consume this
  // via props rather than hitting /api/models/local on their own.
  const refreshLocal = useCallback(() => {
    api.getLocalModels().then(setLocalModels).catch(() => setLocalModels([]));
  }, []);
  useEffect(refreshLocal, [refreshLocal]);

  // Card-open / close handling
  const openLocalCard = (m: LocalModelInfo) => {
    setSelectedLocal(m);
    setSelectedRemote(null);
  };
  const openRemoteCard = (m: RemoteModelInfo) => {
    setSelectedRemote(m);
    // If this remote model is already local, supply the local row too.
    // Local ids use safe-name form (`org--repo`), remote ids use HF form
    // (`org/repo`), so we normalize before comparing.
    const safeRemoteId = m.id.replace(/\//g, "--");
    const local = localModels.find((l) => l.id === safeRemoteId) ?? null;
    setSelectedLocal(local);
  };
  const closeCard = () => {
    setSelectedRemote(null);
    setSelectedLocal(null);
  };

  // Keyboard tab switching — guarded against text inputs
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.isContentEditable
      )) return;
      if (e.key === "[" || e.key === "]") {
        e.preventDefault();
        setTab((t) => (t === "library" ? "discover" : "library"));
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const handleLoadFromCard = async () => {
    const id = selectedLocal?.id ?? selectedRemote?.id;
    if (!id) return;
    const matching = models.find((m) => m.id === id);
    if (matching) {
      onSelectModel(matching);
    }
    closeCard();
  };

  const handleDeleteFromCard = async () => {
    if (!selectedLocal) return;
    if (!confirm(`Delete ${selectedLocal.id} from disk?`)) return;
    try {
      await api.deleteLocalModel(selectedLocal.id);
      refreshLocal();
      closeCard();
    } catch (e) {
      console.error(e);
    }
  };

  const showCard = selectedLocal !== null || selectedRemote !== null;

  return (
    <div className="models-screen">
      {!showCard && (
        <div className="models-screen__tabs">
          <button
            className={tab === "library" ? "models-screen__tab models-screen__tab--active" : "models-screen__tab"}
            onClick={() => setTab("library")}
          >
            My Library
          </button>
          <button
            className={tab === "discover" ? "models-screen__tab models-screen__tab--active" : "models-screen__tab"}
            onClick={() => setTab("discover")}
          >
            Discover
          </button>
        </div>
      )}

      {showCard ? (
        <ModelCard
          remote={selectedRemote}
          local={selectedLocal}
          backLabel={tab === "library" ? "Back to Library" : "Back to Discover"}
          onBack={closeCard}
          onLoad={handleLoadFromCard}
          onDelete={handleDeleteFromCard}
        />
      ) : tab === "library" ? (
        <LibraryGrid
          models={localModels}
          onSelectModel={openLocalCard}
          onBrowseDiscover={() => setTab("discover")}
        />
      ) : (
        <DiscoverGrid
          onSelectModel={openRemoteCard}
          localModels={localModels}
        />
      )}
    </div>
  );
}

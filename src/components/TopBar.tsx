/**
 * TopBar — model-as-hero, always visible.
 *
 * Inspired by LM Studio: the loaded model sits dead center
 * as the single most prominent UI element. You always know
 * what you're running.
 */

import { ModelInfo } from "../lib/api";

interface Props {
  models: ModelInfo[];
  selectedModel: ModelInfo | null;
  onSelectModel: (model: ModelInfo) => void;
  onEject: () => void;
  onGetModels: () => void;
  modelLoaded: boolean;
}

function compatDot(level: string) {
  const colors: Record<string, string> = {
    full: "#22c55e",
    compatible: "#eab308",
    tight: "#f97316",
    incompatible: "#ef4444",
  };
  return (
    <span
      className="topbar__compat-dot"
      style={{ backgroundColor: colors[level] || "#6b7280" }}
    />
  );
}

export default function TopBar({ models, selectedModel, onSelectModel, onEject, onGetModels, modelLoaded }: Props) {
  return (
    <header className="topbar">
      <div className="topbar__brand">
        <span className="topbar__logo">🐰</span>
        <span className="topbar__name">Flopsy</span>
      </div>

      <div className="topbar__model-selector">
        <select
          className="topbar__select"
          value={selectedModel?.id ?? ""}
          onChange={(e) => {
            const model = models.find((m) => m.id === e.target.value);
            if (model) onSelectModel(model);
          }}
        >
          <option value="" disabled>
            Select a model...
          </option>
          {models.map((model) => (
            <option
              key={model.id}
              value={model.id}
              disabled={model.compatibility === "incompatible"}
            >
              {model.compatibility === "incompatible" ? "⛔ " : ""}
              {model.name}
              {model.compatibility === "full" ? " ✓" : ""}
            </option>
          ))}
        </select>

        <button className="topbar__get-models" onClick={onGetModels}>
          Get Models →
        </button>

        {selectedModel && (
          <div className="topbar__model-meta">
            {compatDot(selectedModel.compatibility)}
            <span className="topbar__model-id">{selectedModel.id}</span>
          </div>
        )}
      </div>

      <div className="topbar__actions">
        {modelLoaded && (
          <button className="topbar__eject" onClick={onEject} title="Unload model">
            ⏏
          </button>
        )}
      </div>
    </header>
  );
}

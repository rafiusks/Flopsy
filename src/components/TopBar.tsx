/**
 * TopBar — model-as-hero, always visible.
 *
 * Custom model dropdown (combobox), version badge, drag region.
 */

import { ModelInfo } from "../lib/api";
import ModelDropdown from "./ModelDropdown";

interface Props {
  models: ModelInfo[];
  selectedModel: ModelInfo | null;
  onSelectModel: (model: ModelInfo) => void;
  onEject: () => void;
  onGetModels: () => void;
  modelLoaded: boolean;
}

export default function TopBar({
  models,
  selectedModel,
  onSelectModel,
  onEject,
  onGetModels,
  modelLoaded,
}: Props) {
  return (
    <header className="topbar" data-tauri-drag-region>
      <div className="topbar__brand">
        <span className="topbar__logo">🐰</span>
        <span className="topbar__name">Flopsy</span>
        <span className="topbar__version">alpha</span>
      </div>

      <ModelDropdown
        models={models}
        selectedModel={selectedModel}
        onSelectModel={onSelectModel}
        onBrowseModels={onGetModels}
      />

      <div className="topbar__actions">
        {modelLoaded && (
          <button
            className="topbar__eject"
            onClick={onEject}
            data-tooltip="Unload model"
            aria-label="Unload model"
          >
            ⏏
          </button>
        )}
      </div>
    </header>
  );
}

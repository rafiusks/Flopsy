/**
 * SettingsPanel — left sidebar with generation parameters.
 *
 * Inspired by Draw Things: vertical stack of settings sections,
 * each with a title, description, and sensible defaults.
 * Progressive disclosure comes later (Basic/Advanced/All tabs).
 */

import { ModelInfo } from "../lib/api";

export interface GenerationSettings {
  width: number;
  height: number;
  steps: number;
  guidanceScale: number;
  seed: number | null;
}

interface Props {
  selectedModel: ModelInfo | null;
  settings: GenerationSettings;
  onSettingsChange: (settings: GenerationSettings) => void;
}

function SettingsSection({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="settings-section">
      <h3 className="settings-section__title">{title}</h3>
      {description && <p className="settings-section__desc">{description}</p>}
      <div className="settings-section__content">{children}</div>
    </div>
  );
}

// Resolution presets per architecture.
// max dimension per arch matches RESOLUTION_LIMITS in engine.py.
const RESOLUTION_PRESETS: Record<string, { label: string; w: number; h: number }[]> = {
  sd: [
    { label: "512 × 512", w: 512, h: 512 },
    { label: "512 × 768", w: 512, h: 768 },
    { label: "768 × 512", w: 768, h: 512 },
    { label: "768 × 768", w: 768, h: 768 },
  ],
  sdxl: [
    { label: "1024 × 1024", w: 1024, h: 1024 },
    { label: "1024 × 1280", w: 1024, h: 1280 },
    { label: "1280 × 1024", w: 1280, h: 1024 },
    { label: "768 × 1024", w: 768, h: 1024 },
    { label: "1024 × 768", w: 1024, h: 768 },
  ],
  sd3: [
    { label: "1024 × 1024", w: 1024, h: 1024 },
    { label: "1024 × 1280", w: 1024, h: 1280 },
    { label: "1280 × 1024", w: 1280, h: 1024 },
    { label: "768 × 1024", w: 768, h: 1024 },
    { label: "1024 × 768", w: 1024, h: 768 },
  ],
  flux: [
    { label: "1024 × 1024", w: 1024, h: 1024 },
    { label: "512 × 512", w: 512, h: 512 },
    { label: "768 × 1024", w: 768, h: 1024 },
    { label: "1024 × 768", w: 1024, h: 768 },
  ],
};

export default function SettingsPanel({ selectedModel, settings, onSettingsChange }: Props) {
  if (!selectedModel) {
    return (
      <aside className="settings-panel">
        <div className="settings-panel__empty">
          <p>Select a model to configure settings.</p>
        </div>
      </aside>
    );
  }

  return (
    <aside className="settings-panel">
      {/* Model info */}
      <SettingsSection title="Model">
        <div className="settings-panel__model-info">
          <span className="settings-panel__model-name">{selectedModel.name}</span>
          <p className="settings-panel__model-desc">{selectedModel.description}</p>
          <div className="settings-panel__model-meta">
            <span>Min: {(selectedModel.min_vram_mb / 1024).toFixed(1)} GB</span>
            <span>Rec: {(selectedModel.recommended_vram_mb / 1024).toFixed(1)} GB</span>
          </div>
        </div>
      </SettingsSection>

      {/* Resolution */}
      <SettingsSection
        title="Image Size"
        description={`Safe resolutions for ${selectedModel.arch?.toUpperCase() || "SD"} models.`}
      >
        <div className="settings-panel__res-grid">
          {(RESOLUTION_PRESETS[selectedModel.arch] || RESOLUTION_PRESETS.sd).map((res) => (
            <button
              key={res.label}
              className={`settings-panel__res-btn ${
                settings.width === res.w && settings.height === res.h
                  ? "settings-panel__res-btn--active"
                  : ""
              }`}
              onClick={() =>
                onSettingsChange({ ...settings, width: res.w, height: res.h })
              }
            >
              {res.label}
            </button>
          ))}
        </div>
      </SettingsSection>

      {/* Steps */}
      <SettingsSection
        title="Steps"
        description={selectedModel.fast_gen
          ? "Fast-gen model — uses distillation instead of many steps."
          : "More steps = higher quality but slower. Most models look good at 20-30."}
      >
        <div className="settings-panel__slider-row">
          <input
            type="range"
            min={selectedModel.min_steps ?? 1}
            max={selectedModel.max_steps ?? 100}
            value={settings.steps}
            onChange={(e) =>
              onSettingsChange({ ...settings, steps: +e.target.value })
            }
            className="settings-panel__slider"
          />
          <span className="settings-panel__slider-value">{settings.steps}</span>
        </div>
      </SettingsSection>

      {/* Guidance Scale — hidden for fast-gen models (they use guidance_scale=0) */}
      {!selectedModel.fast_gen && (
        <SettingsSection
          title="Guidance Scale"
          description="How closely the image follows your prompt. Higher = more literal, lower = more creative."
        >
          <div className="settings-panel__slider-row">
            <input
              type="range"
              min={1}
              max={30}
              step={0.5}
              value={settings.guidanceScale}
              onChange={(e) =>
                onSettingsChange({ ...settings, guidanceScale: +e.target.value })
              }
              className="settings-panel__slider"
            />
            <span className="settings-panel__slider-value">
              {settings.guidanceScale}
            </span>
          </div>
        </SettingsSection>
      )}

      {/* Seed */}
      <SettingsSection
        title="Seed"
        description="Use the same seed to reproduce an image. Leave as -1 for random."
      >
        <div className="settings-panel__seed-row">
          <input
            type="number"
            value={settings.seed ?? -1}
            onChange={(e) =>
              onSettingsChange({
                ...settings,
                seed: +e.target.value === -1 ? null : +e.target.value,
              })
            }
            className="settings-panel__input"
          />
          <button
            className="settings-panel__seed-random"
            onClick={() => onSettingsChange({ ...settings, seed: null })}
            title="Reset to random"
          >
            🎲
          </button>
        </div>
      </SettingsSection>
    </aside>
  );
}

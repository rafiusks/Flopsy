/**
 * SettingsPanel — left sidebar with generation parameters.
 *
 * Aspect ratio selector replaces the old flat resolution grid.
 * Users pick a ratio (1:1, 4:3, 3:2, 16:9) and toggle landscape/portrait.
 * Pixel dimensions are area-preserving per architecture.
 */

import { useState } from "react";
import type { ModelInfo } from "../lib/apiTypes";
import ModelDropdown from "./ModelDropdown";

/* ─── Types ─── */

export type Orientation = "landscape" | "portrait" | "square";

export function orientationFromDims(w: number, h: number): Orientation {
  if (w === h) return "square";
  return w > h ? "landscape" : "portrait";
}

export interface GenerationSettings {
  width: number;
  height: number;
  steps: number;
  guidanceScale: number;
  seed: number | null;
  iterations: number;
  selectedRatio: string | null;
  orientation: Orientation;
  sizeMultiplier: number;
}

interface AspectRatio {
  label: string;
  w: number;
  h: number;
}

interface Props {
  models: ModelInfo[];
  selectedModel: ModelInfo | null;
  onSelectModel: (model: ModelInfo) => void;
  onBrowseModels: () => void;
  modelLoaded: boolean;
  onEject: () => void;
  settings: GenerationSettings;
  onSettingsChange: (settings: GenerationSettings) => void;
  onReset: () => void;
}

/* ─── Constants ─── */

const ASPECT_RATIOS: AspectRatio[] = [
  { label: "1:1", w: 1, h: 1 },
  { label: "4:3", w: 4, h: 3 },
  { label: "3:2", w: 3, h: 2 },
  { label: "16:9", w: 16, h: 9 },
];

/** Native training resolution per architecture. */
const ARCH_BASE: Record<string, number> = {
  sd: 512,
  sdxl: 1024,
  sd3: 1024,
  flux: 1024,
  zimage: 1024,
};

/** Max dimension per side (matches RESOLUTION_LIMITS in engine.py). */
const ARCH_MAX: Record<string, number> = {
  sd: 768,
  sdxl: 1536,
  sd3: 1536,
  flux: 1536,
  zimage: 1536,
};

const UI_ARCH_TO_SIZING_ARCH: Record<string, string> = {
  sd15: "sd",
  sd21: "sd",
  pony: "sdxl",
  illustrious: "sdxl",
  noob: "sdxl",
  "z-image": "zimage",
};

const SIZE_MULTIPLIERS = [0.75, 1, 1.25, 1.5, 2];

/* ─── Resolution computation ─── */

function normalizeSizingArch(arch: string): string {
  return UI_ARCH_TO_SIZING_ARCH[arch] ?? arch;
}

function snapTo8(value: number): number {
  return Math.max(8, Math.round(value / 8) * 8);
}

function computeDimensions(
  ratio: AspectRatio,
  arch: string,
  orientation: Orientation,
  multiplier: number = 1,
): { width: number; height: number } {
  const sizingArch = normalizeSizingArch(arch);
  const base = (ARCH_BASE[sizingArch] ?? 1024) * multiplier;
  const targetArea = base * base;

  let rw = ratio.w;
  let rh = ratio.h;
  if (orientation === "portrait") {
    [rw, rh] = [rh, rw];
  }

  let width = Math.sqrt(targetArea * (rw / rh));
  let height = Math.sqrt(targetArea * (rh / rw));

  width = snapTo8(width);
  height = snapTo8(height);

  width = Math.max(128, width);
  height = Math.max(128, height);

  return { width, height };
}

/* ─── Sub-components ─── */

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

function RatioIcon({ w, h }: { w: number; h: number }) {
  const maxSize = 24;
  const aspect = w / h;
  let iconW: number;
  let iconH: number;

  if (aspect >= 1) {
    iconW = maxSize;
    iconH = Math.round(maxSize / aspect);
  } else {
    iconH = maxSize;
    iconW = Math.round(maxSize * aspect);
  }

  return (
    <div
      className="ratio-icon"
      style={{
        width: maxSize,
        height: maxSize,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <div
        className="ratio-icon__shape"
        style={{
          width: iconW,
          height: iconH,
          border: "2px solid currentColor",
          borderRadius: 2,
        }}
      />
    </div>
  );
}

/* ─── Main component ─── */

export default function SettingsPanel({ models, selectedModel, onSelectModel, onBrowseModels, modelLoaded, onEject, settings, onSettingsChange, onReset }: Props) {
  const [showAdvanced, setShowAdvanced] = useState(false);

  if (!selectedModel) {
    return (
      <aside className="settings-panel">
        <SettingsSection title="Model">
          <div className="settings-panel__model-row">
            <ModelDropdown
              models={models}
              selectedModel={null}
              onSelectModel={onSelectModel}
              onBrowseModels={onBrowseModels}
            />
          </div>
        </SettingsSection>
      </aside>
    );
  }

  const arch = selectedModel.arch ?? "sdxl";
  const sizingArch = normalizeSizingArch(arch);
  const maxDimension = ARCH_MAX[sizingArch] ?? 1536;

  function handleRatioSelect(ratio: AspectRatio) {
    const isSquare = ratio.w === ratio.h;
    const orientation: Orientation = isSquare
      ? "square"
      : settings.orientation === "square"
        ? "landscape"
        : settings.orientation;

    const { width, height } = computeDimensions(ratio, arch, orientation, settings.sizeMultiplier);

    onSettingsChange({
      ...settings,
      width,
      height,
      selectedRatio: ratio.label,
      orientation,
    });
  }

  function handleOrientationToggle() {
    const newOrientation: Orientation =
      settings.orientation === "landscape" ? "portrait" : "landscape";

    const ratio = ASPECT_RATIOS.find((r) => r.label === settings.selectedRatio);
    if (!ratio) return;

    const { width, height } = computeDimensions(ratio, arch, newOrientation, settings.sizeMultiplier);

    onSettingsChange({
      ...settings,
      width,
      height,
      orientation: newOrientation,
    });
  }

  function handleMultiplierChange(multiplier: number) {
    const ratio = ASPECT_RATIOS.find((r) => r.label === settings.selectedRatio);
    if (!ratio) {
      // No ratio selected — just update the multiplier state
      onSettingsChange({ ...settings, sizeMultiplier: multiplier });
      return;
    }

    const { width, height } = computeDimensions(ratio, arch, settings.orientation, multiplier);

    onSettingsChange({
      ...settings,
      width,
      height,
      sizeMultiplier: multiplier,
    });
  }

  function handleManualDimensionChange(field: "width" | "height", value: number) {
    onSettingsChange({
      ...settings,
      [field]: snapTo8(value),
      selectedRatio: null,
    });
  }

  return (
    <aside className="settings-panel">
      {/* Model selector */}
      <SettingsSection title="Model">
        <div className="settings-panel__model-row">
          <ModelDropdown
            models={models}
            selectedModel={selectedModel}
            onSelectModel={onSelectModel}
            onBrowseModels={onBrowseModels}
          />
          {modelLoaded && (
            <button
              className="btn-eject"
              onClick={onEject}
              data-tooltip="Unload model"
              aria-label="Unload model"
            >
              ⏏
            </button>
          )}
        </div>
      </SettingsSection>

      {/* Aspect Ratio */}
      <SettingsSection title="Aspect Ratio">
        <div className="settings-panel__ratio-grid">
          {ASPECT_RATIOS.map((ratio) => {
            const isActive = settings.selectedRatio === ratio.label;
            return (
              <button
                key={ratio.label}
                className={`settings-panel__ratio-btn ${isActive ? "settings-panel__ratio-btn--active" : ""}`}
                onClick={() => handleRatioSelect(ratio)}
                title={`${ratio.label} aspect ratio`}
              >
                <RatioIcon w={ratio.w} h={ratio.h} />
                <span>{ratio.label}</span>
              </button>
            );
          })}
        </div>

        {/* Orientation toggle — hidden for square */}
        {settings.selectedRatio && settings.selectedRatio !== "1:1" && (
          <button
            className="settings-panel__orientation-toggle"
            onClick={handleOrientationToggle}
            title={`Switch to ${settings.orientation === "landscape" ? "portrait" : "landscape"}`}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M7 16V4m0 0L3 8m4-4l4 4M17 8v12m0 0l4-4m-4 4l-4-4" />
            </svg>
            <span>
              {settings.orientation === "landscape" ? "Landscape" : "Portrait"}
            </span>
          </button>
        )}

        {/* Size multiplier */}
        {settings.selectedRatio && (
          <div className="settings-panel__multiplier">
            <span className="settings-panel__multiplier-label">Size</span>
            <div className="settings-panel__multiplier-btns">
              {SIZE_MULTIPLIERS.map((m) => (
                <button
                  key={m}
                  className={`settings-panel__multiplier-btn ${settings.sizeMultiplier === m ? "settings-panel__multiplier-btn--active" : ""}`}
                  onClick={() => handleMultiplierChange(m)}
                  title={`${m}x base resolution`}
                >
                  {m}x
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Pixel dimensions display */}
        <div className="settings-panel__dimensions">
          <span className="settings-panel__dimensions-value">
            {settings.width} &times; {settings.height} px
          </span>
          <span className="settings-panel__dimensions-info">
            Recommended: {ARCH_BASE[arch] ?? 1024}px
          </span>
        </div>
      </SettingsSection>

      {/* Iterations (always visible) */}
      <SettingsSection
        title="Iterations"
        description="Queue this many jobs with the current settings. Each iteration uses a fresh seed (or seed+i if a seed is set)."
      >
        <input
          type="number"
          min={1}
          max={100}
          value={settings.iterations}
          onChange={(e) => {
            const n = Math.max(1, Math.min(100, Math.floor(+e.target.value) || 1));
            onSettingsChange({ ...settings, iterations: n });
          }}
          className="settings-panel__input"
          aria-label="Number of iterations"
        />
      </SettingsSection>

      {/* Advanced toggle */}
      <button
        className={`settings-panel__advanced-toggle ${showAdvanced ? "settings-panel__advanced-toggle--open" : ""}`}
        onClick={() => setShowAdvanced(!showAdvanced)}
        aria-expanded={showAdvanced}
      >
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
          <polyline points={showAdvanced ? "18 15 12 9 6 15" : "6 9 12 15 18 9"} />
        </svg>
        Advanced
      </button>

      {showAdvanced && (
        <>
          {/* Manual dimension overrides */}
          <SettingsSection
            title="Manual Size"
            description="Override ratio with exact dimensions."
          >
            <div className="settings-panel__manual-dims">
              <label className="settings-panel__dim-field">
                <span>W</span>
                <input
                  type="number"
                  min={128}
                  max={maxDimension}
                  step={8}
                  value={settings.width}
                  onChange={(e) => handleManualDimensionChange("width", +e.target.value)}
                  className="settings-panel__input"
                  aria-label="Width"
                />
              </label>
              <span className="settings-panel__dim-x">&times;</span>
              <label className="settings-panel__dim-field">
                <span>H</span>
                <input
                  type="number"
                  min={128}
                  max={maxDimension}
                  step={8}
                  value={settings.height}
                  onChange={(e) => handleManualDimensionChange("height", +e.target.value)}
                  className="settings-panel__input"
                  aria-label="Height"
                />
              </label>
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
                aria-label="Steps"
              />
              <span className="settings-panel__slider-value">{settings.steps}</span>
            </div>
          </SettingsSection>

          {/* Prompt Strength — hidden for fast-gen models */}
          {!selectedModel.fast_gen && (
            <SettingsSection
              title="Prompt Strength"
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
                  aria-label="Prompt strength"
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
                aria-label="Seed value"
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

        </>
      )}

      <button
        type="button"
        className="settings-panel__reset"
        onClick={onReset}
        title="Restore this model's recommended generation settings"
      >
        Reset to recommended
      </button>
    </aside>
  );
}

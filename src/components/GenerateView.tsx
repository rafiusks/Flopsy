/**
 * GenerateView — prompt form + canvas showing the latest result.
 *
 * Includes model selector (dropdown + eject) at the top.
 * Submits to the job queue (non-blocking). Progress is shown in QueuePanel.
 * The canvas displays the most recent completed generation.
 */

import { useState, useEffect } from "react";
import { ModelInfo, GalleryEntry, BASE_URL } from "../lib/api";
import { QueueJob } from "@/hooks/useJobQueue";
import ModelDropdown from "./ModelDropdown";

interface Props {
  models: ModelInfo[];
  selectedModel: ModelInfo | null;
  onSelectModel: (model: ModelInfo) => void;
  onGenerate: (prompt: string, negativePrompt: string) => void;
  onEject: () => void;
  onGetModels: () => void;
  modelLoaded: boolean;
  lastCompleted: QueueJob | null;
  runningJob?: QueueJob | null;
  remixEntry?: GalleryEntry | null;
  onRemixConsumed?: () => void;
}

function formatBackendName(name: unknown): string {
  const s = String(name);
  if (s.startsWith("mflux")) return "MLX";
  if (s.includes("cuda")) return "CUDA";
  if (s.includes("mps")) return "MPS";
  return s;
}

export default function GenerateView({
  models,
  selectedModel,
  onSelectModel,
  onGenerate,
  onEject,
  onGetModels,
  modelLoaded,
  lastCompleted,
  runningJob,
  remixEntry,
  onRemixConsumed,
}: Props) {
  const [prompt, setPrompt] = useState("");
  const [negativePrompt, setNegativePrompt] = useState("ugly, deformed, noisy, blurry, low contrast");
  const [showNegative, setShowNegative] = useState(false);

  useEffect(() => {
    if (remixEntry) {
      setPrompt(remixEntry.prompt);
      if (remixEntry.negative_prompt) {
        setNegativePrompt(remixEntry.negative_prompt);
        setShowNegative(true);
      }
      onRemixConsumed?.();
    }
  }, [remixEntry]);

  // Show latest completed generation result on the canvas
  const lastResult = lastCompleted?.type === "generate" ? lastCompleted.result : null;
  const isGenerating = runningJob?.type === "generate" && runningJob.status === "running";

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim() || !selectedModel) return;
    onGenerate(prompt, negativePrompt);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      if (prompt.trim() && selectedModel) {
        onGenerate(prompt, negativePrompt);
      }
    }
  };

  return (
    <div className="generate-view">
      {/* Model bar — dropdown + eject */}
      <div className="generate-view__model-bar">
        <ModelDropdown
          models={models}
          selectedModel={selectedModel}
          onSelectModel={onSelectModel}
          onBrowseModels={onGetModels}
        />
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

      {/* Canvas */}
      <div className="generate-view__canvas">
        {!selectedModel && (
          <div className="generate-view__placeholder">
            <span className="generate-view__rabbit">🐰</span>
            <h2>Welcome to Flopsy</h2>
            <p>Select a model to get started.</p>
          </div>
        )}

        {selectedModel && !lastResult && !isGenerating && (
          <div className="generate-view__placeholder">
            <span className="generate-view__rabbit">🐰</span>
            <p>Type a prompt and hit Generate.</p>
            <div className="generate-view__examples">
              {["A sunset over mountains, oil painting", "An astronaut riding a horse on Mars", "A cozy cabin in a snowy forest"].map((ex) => (
                <button
                  key={ex}
                  className="generate-view__example-btn"
                  onClick={() => setPrompt(ex)}
                >
                  {ex}
                </button>
              ))}
            </div>
            <span className="generate-view__shortcut">⌘ + Enter</span>
          </div>
        )}

        {isGenerating && runningJob && (
          <div className="generate-view__progress">
            {runningJob.preview_b64 ? (
              <img
                src={`data:image/jpeg;base64,${runningJob.preview_b64}`}
                alt="Generation preview"
                className="generate-view__preview-img"
              />
            ) : (
              <div className="generate-view__progress-spinner" />
            )}
            <div className="generate-view__progress-info">
              <div className="generate-view__progress-bar-track">
                <div
                  className="generate-view__progress-bar-fill"
                  style={{ width: `${runningJob.total_steps > 0 ? (runningJob.current_step / runningJob.total_steps) * 100 : 0}%` }}
                />
              </div>
              <span className="generate-view__progress-text">
                Step {runningJob.current_step} / {runningJob.total_steps}
              </span>
            </div>
          </div>
        )}

        {lastResult && !isGenerating && (
          <div className="generate-view__result">
            <img
              src={`${BASE_URL}${lastResult.image_url}`}
              alt="Generated image"
              className="generate-view__image"
            />
            <div className="gen__metrics">
              <span className="gen__metric">Seed: {String(lastResult.seed_used)}</span>
              <span className="gen__metric">{String(lastResult.time_seconds)}s</span>
              <span className="gen__metric">
                {Number(lastResult.iterations_per_second) > 0.1
                  ? `${Number(lastResult.iterations_per_second).toFixed(1)} it/s`
                  : ""}
              </span>
              <span className="gen__metric gen__metric--backend">
                {formatBackendName(lastResult.backend_name)}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Prompt bar */}
      <form className="prompt-bar" onSubmit={handleSubmit}>
        {/* Fast-gen badge */}
        {selectedModel?.fast_gen && (
          <div className="prompt-bar__fast-badge">
            Fast generation — {selectedModel.default_steps} steps, no negative prompt
          </div>
        )}

        {/* Negative prompt (collapsible) — hidden for fast-gen models */}
        {!selectedModel?.fast_gen && showNegative && (
          <div className="prompt-bar__negative">
            <input
              type="text"
              className="prompt-bar__neg-input"
              value={negativePrompt}
              onChange={(e) => setNegativePrompt(e.target.value)}
              placeholder="Negative prompt — what to avoid..."
            />
          </div>
        )}

        <div className="prompt-bar__main">
          {!selectedModel?.fast_gen && (
            <button
              type="button"
              className={`prompt-bar__neg-toggle ${showNegative ? "prompt-bar__neg-toggle--active" : ""}`}
              onClick={() => setShowNegative(!showNegative)}
              title="Toggle negative prompt"
              aria-label={showNegative ? "Hide negative prompt" : "Show negative prompt"}
              aria-expanded={showNegative}
            >
              {"\u2296"}
            </button>
          )}

          <textarea
            className="prompt-bar__input"
            placeholder={selectedModel ? "Describe what you want to see..." : "Select a model first..."}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={2}
            disabled={!selectedModel}
          />

          <button
            type="submit"
            className="prompt-bar__generate"
            disabled={!prompt.trim() || !selectedModel}
            title={!selectedModel ? "Select a model first" : !prompt.trim() ? "Enter a prompt to generate" : undefined}
          >
            Generate
          </button>
        </div>
      </form>
    </div>
  );
}

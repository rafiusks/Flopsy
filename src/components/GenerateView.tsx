/**
 * GenerateView — canvas + prompt bar only.
 *
 * Settings have moved to the SettingsPanel sidebar.
 * This component is now focused: canvas on top, prompt at bottom.
 */

import { useState, useCallback } from "react";
import { ModelInfo } from "../lib/api";
import { GenerateResult } from "../hooks/useGenerate";

interface Props {
  selectedModel: ModelInfo | null;
  generating: boolean;
  loading: boolean;
  loadingMessage: string | null;
  result: GenerateResult | null;
  error: string | null;
  progress: { step: number; total: number };
  preview: string | null;
  onGenerate: (prompt: string, negativePrompt: string) => void;
  onCancel: () => void;
}

export default function GenerateView({ selectedModel, generating, loading, loadingMessage, result, error, progress, preview, onGenerate, onCancel }: Props) {
  const [prompt, setPrompt] = useState("");
  const [negativePrompt, setNegativePrompt] = useState("ugly, deformed, noisy, blurry, low contrast");
  const [showNegative, setShowNegative] = useState(false);
  const [copied, setCopied] = useState(false);

  const copyMetadata = useCallback(() => {
    if (!result) return;
    const meta = {
      seed: result.seed_used,
      model: selectedModel?.id,
      resolution: `${selectedModel?.default_width ?? "?"}x${selectedModel?.default_height ?? "?"}`,
      time_seconds: result.time_seconds,
      iterations_per_second: result.iterations_per_second,
      peak_memory_mb: result.peak_memory_mb,
      backend: result.backend_name,
      gallery_id: result.gallery_id,
    };
    navigator.clipboard.writeText(JSON.stringify(meta, null, 2));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }, [result, selectedModel]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim() || !selectedModel || generating || loading) return;
    onGenerate(prompt, negativePrompt);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      if (prompt.trim() && selectedModel && !generating && !loading) {
        onGenerate(prompt, negativePrompt);
      }
    }
  };

  return (
    <div className="generate-view">
      {/* Canvas */}
      <div className="generate-view__canvas">
        {!selectedModel && (
          <div className="generate-view__placeholder">
            <span className="generate-view__rabbit">🐰</span>
            <h2>Welcome to Flopsy</h2>
            <p>Select a model from the top bar to get started.</p>
          </div>
        )}

        {selectedModel && !generating && !result && (
          <div className="generate-view__placeholder">
            <span className="generate-view__rabbit">🐰</span>
            <p>Type a prompt and hit Generate.</p>
            <span className="generate-view__shortcut">⌘ + Enter</span>
          </div>
        )}

        {loading && (
          <div className="gen__loading">
            <div className="gen__loading-spinner" />
            <div className="gen__loading-message">{loadingMessage || "Loading model..."}</div>
          </div>
        )}

        {generating && (
          <div className="gen__progress">
            <div className="gen__progress-bar">
              <div
                className="gen__progress-fill"
                style={{ width: `${progress.total > 0 ? (progress.step / progress.total) * 100 : 0}%` }}
              />
            </div>
            <div className="gen__progress-label">
              Step {progress.step}/{progress.total}
            </div>
            {preview && (
              <img className="gen__preview" src={preview} alt="Generation preview" />
            )}
            <button className="gen__cancel-btn" onClick={onCancel}>
              Cancel
            </button>
          </div>
        )}

        {!generating && result && (
          <div className="generate-view__result">
            <img
              src={`http://127.0.0.1:18423${result.image_url}`}
              alt="Generated image"
              className="generate-view__image"
            />
            <div className="gen__metrics">
              <span className="gen__metric">Seed: {result.seed_used}</span>
              <span className="gen__metric">{result.time_seconds}s</span>
              <span className="gen__metric">
                {result.iterations_per_second > 0.1
                  ? `${result.iterations_per_second.toFixed(1)} it/s`
                  : `${(result.time_seconds / (result.iterations_per_second > 0 ? result.time_seconds * result.iterations_per_second : 1)).toFixed(1)}s/it`}
              </span>
              {result.peak_memory_mb > 0 && (
                <span className="gen__metric">
                  {(result.peak_memory_mb / 1024).toFixed(1)} GB peak
                </span>
              )}
              <span className="gen__metric gen__metric--backend">
                {result.backend_name.startsWith("mflux") ? "MLX" :
                 result.backend_name.includes("cuda") ? "CUDA" :
                 result.backend_name.includes("mps") ? "MPS" : result.backend_name}
              </span>
              <button className="gen__copy-btn" onClick={copyMetadata} title="Copy metadata">
                {copied ? "Copied!" : "Copy"}
              </button>
            </div>
          </div>
        )}

        {error && (
          <div className="generate-view__error">
            <strong>Generation failed</strong>
            <p>{error}</p>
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
            >
              ⊖
            </button>
          )}

          <textarea
            className="prompt-bar__input"
            placeholder={selectedModel ? "Describe what you want to see..." : "Select a model first..."}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={2}
            disabled={!selectedModel || generating}
          />

          <button
            type="submit"
            className="prompt-bar__generate"
            disabled={!prompt.trim() || !selectedModel || generating}
          >
            {generating ? (
              <span className="prompt-bar__generate-spinner" />
            ) : (
              "Generate"
            )}
          </button>
        </div>
      </form>
    </div>
  );
}

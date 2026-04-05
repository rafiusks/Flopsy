/**
 * GenerateView — prompt form + canvas showing the latest result.
 *
 * Submits to the job queue (non-blocking). Progress is shown in QueuePanel.
 * The canvas displays the most recent completed generation.
 */

import { useState, useEffect } from "react";
import { ModelInfo, GalleryEntry } from "../lib/api";
import { QueueJob } from "@/hooks/useJobQueue";

interface Props {
  selectedModel: ModelInfo | null;
  onGenerate: (prompt: string, negativePrompt: string) => void;
  lastCompleted: QueueJob | null;
  remixEntry?: GalleryEntry | null;
}

export default function GenerateView({ selectedModel, onGenerate, lastCompleted, remixEntry }: Props) {
  const [prompt, setPrompt] = useState("");
  const [negativePrompt, setNegativePrompt] = useState("ugly, deformed, noisy, blurry, low contrast");
  const [showNegative, setShowNegative] = useState(false);

  // Apply remix data when it arrives
  useEffect(() => {
    if (remixEntry) {
      setPrompt(remixEntry.prompt);
      if (remixEntry.negative_prompt) {
        setNegativePrompt(remixEntry.negative_prompt);
        setShowNegative(true);
      }
    }
  }, [remixEntry]);

  // Show latest completed generation result on the canvas
  const lastResult = lastCompleted?.type === "generate" ? lastCompleted.result : null;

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
      {/* Canvas */}
      <div className="generate-view__canvas">
        {!selectedModel && (
          <div className="generate-view__placeholder">
            <span className="generate-view__rabbit">🐰</span>
            <h2>Welcome to Flopsy</h2>
            <p>Select a model from the top bar to get started.</p>
          </div>
        )}

        {selectedModel && !lastResult && (
          <div className="generate-view__placeholder">
            <span className="generate-view__rabbit">🐰</span>
            <p>Type a prompt and hit Generate.</p>
            <span className="generate-view__shortcut">⌘ + Enter</span>
          </div>
        )}

        {lastResult && (
          <div className="generate-view__result">
            <img
              src={`http://127.0.0.1:18423${lastResult.image_url}`}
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
                {String(lastResult.backend_name).startsWith("mflux") ? "MLX" :
                 String(lastResult.backend_name).includes("cuda") ? "CUDA" :
                 String(lastResult.backend_name).includes("mps") ? "MPS" :
                 String(lastResult.backend_name)}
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
          >
            Generate
          </button>
        </div>
      </form>
    </div>
  );
}

/**
 * GenerateView — prompt form + canvas showing the latest result.
 *
 * Includes model selector (dropdown + eject) at the top.
 * Submits to the job queue (non-blocking). Progress is shown in QueuePanel.
 * The canvas displays the most recent completed generation.
 */

import { useState, useEffect, useRef } from "react";
import type { ModelInfo, GalleryEntry } from "../lib/apiTypes";
import { BASE_URL } from "../lib/apiRequest";
import { QueueJob } from "@/hooks/useJobQueue";
import PromptAutocomplete, { AutocompleteItem } from "./PromptAutocomplete";
import { useLibrary } from "../hooks/useLibrary";
import { getStringPreference, preferenceKeys, setStringPreference } from "../lib/preferences";
import { truncate } from "../lib/formatting";

interface Props {
  selectedModel: ModelInfo | null;
  onGenerate: (prompt: string, negativePrompt: string) => void;
  onSavePreset?: (title: string, prompt: string, negativePrompt: string) => Promise<void>;
  lastCompleted: QueueJob | null;
  lastFailed?: QueueJob | null;
  runningJob?: QueueJob | null;
  activeJobs?: QueueJob[];
  onCancelJob?: (jobId: string) => void;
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

function jobPrompt(job: QueueJob): string {
  const prompt = job.params.prompt;
  return typeof prompt === "string" && prompt.trim()
    ? prompt
    : "Untitled prompt";
}

function GenerationQueueStatus({
  jobs,
  lastFailed,
  dismissedFailureId,
  onDismissFailure,
  onCancelJob,
}: {
  jobs: QueueJob[];
  lastFailed: QueueJob | null;
  dismissedFailureId: string | null;
  onDismissFailure: (jobId: string) => void;
  onCancelJob?: (jobId: string) => void;
}) {
  const generationJobs = jobs.filter((job) =>
    job.type === "generate" && (job.status === "queued" || job.status === "running")
  );
  const focusedJob = generationJobs.find((job) => job.status === "running") ?? generationJobs[0] ?? null;

  if (focusedJob) {
    const progress = focusedJob.total_steps > 0
      ? Math.round((focusedJob.current_step / focusedJob.total_steps) * 100)
      : 0;
    const queuedAhead = generationJobs.findIndex((job) => job.id === focusedJob.id);
    const label = focusedJob.status === "running"
      ? `Generating · Step ${focusedJob.current_step}/${focusedJob.total_steps || "?"}`
      : `Queued${queuedAhead >= 0 ? ` · #${queuedAhead + 1}` : ""}`;

    return (
      <div className="prompt-bar__queue-status" role="status" aria-live="polite">
        <div className="prompt-bar__queue-copy">
          <strong>{label}</strong>
          <span>{truncate(jobPrompt(focusedJob), 72)}</span>
        </div>
        <div className="prompt-bar__queue-meter" aria-hidden="true">
          <div style={{ width: `${progress}%` }} />
        </div>
        <span className="prompt-bar__queue-count">
          {generationJobs.length > 1 ? `${generationJobs.length} active` : "Active"}
        </span>
        {onCancelJob && (
          <button
            type="button"
            className="prompt-bar__queue-cancel"
            onClick={() => onCancelJob(focusedJob.id)}
          >
            Cancel
          </button>
        )}
      </div>
    );
  }

  if (lastFailed && dismissedFailureId !== lastFailed.id) {
    return (
      <div className="prompt-bar__queue-status prompt-bar__queue-status--error" role="alert">
        <div className="prompt-bar__queue-copy">
          <strong>Generation failed</strong>
          <span>{truncate(lastFailed.error ?? "Unknown backend error", 96)}</span>
        </div>
        <button
          type="button"
          className="prompt-bar__queue-cancel"
          onClick={() => onDismissFailure(lastFailed.id)}
        >
          Dismiss
        </button>
      </div>
    );
  }

  return null;
}

export default function GenerateView({
  selectedModel,
  onGenerate,
  onSavePreset,
  lastCompleted,
  lastFailed,
  runningJob,
  activeJobs = [],
  onCancelJob,
  remixEntry,
  onRemixConsumed,
}: Props) {
  const [prompt, setPrompt] = useState(
    () => getStringPreference(preferenceKeys.prompt),
  );
  const [negativePrompt, setNegativePrompt] = useState(
    () => getStringPreference(preferenceKeys.negativePrompt, "ugly, deformed, noisy, blurry, low contrast"),
  );
  const [showNegative, setShowNegative] = useState(
    () => getStringPreference(preferenceKeys.showNegative) === "true",
  );

  const { variables } = useLibrary();
  const positivePromptRef = useRef<HTMLTextAreaElement | null>(null);
  const [autocompleteOpen, setAutocompleteOpen] = useState(false);
  const [autocompleteQuery, setAutocompleteQuery] = useState("");
  const [autocompleteTarget, setAutocompleteTarget] =
    useState<HTMLTextAreaElement | null>(null);
  const [autocompleteCtx, setAutocompleteCtx] = useState<
    { mode: "variable" } | { mode: "pin"; pinName: string }
  >({ mode: "variable" });
  const [savePopoverOpen, setSavePopoverOpen] = useState(false);
  const [saveTitle, setSaveTitle] = useState("");
  const [saving, setSaving] = useState(false);
  const [dismissedFailureId, setDismissedFailureId] = useState<string | null>(null);
  const incompatible = selectedModel?.compatibility === "incompatible";
  const canGenerate = Boolean(prompt.trim() && selectedModel && !incompatible);

  const autocompleteItems: AutocompleteItem[] =
    autocompleteCtx.mode === "pin"
      ? (variables.find((v) => v.name === autocompleteCtx.pinName)?.values ?? []).map(
          (val, i) => ({ id: `pin_${i}`, label: val, description: "" }),
        )
      : variables.map((v) => ({
          id: v.id,
          label: v.name,
          description: `${v.values.length} values`,
        }));

  useEffect(() => {
    setStringPreference(preferenceKeys.prompt, prompt);
  }, [prompt]);
  useEffect(() => {
    setStringPreference(preferenceKeys.negativePrompt, negativePrompt);
  }, [negativePrompt]);
  useEffect(() => {
    setStringPreference(preferenceKeys.showNegative, String(showNegative));
  }, [showNegative]);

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
    if (!canGenerate) return;
    onGenerate(prompt, negativePrompt);
  };

  const updateAutocomplete = (textarea: HTMLTextAreaElement) => {
    const before = textarea.value.substring(0, textarea.selectionStart);
    // Pin mode: $name=partial
    const pinMatch = before.match(/\$([a-z][a-z0-9_]*)=([^$\n{]*)$/);
    if (pinMatch && variables.some((v) => v.name === pinMatch[1])) {
      setAutocompleteOpen(true);
      setAutocompleteCtx({ mode: "pin", pinName: pinMatch[1] });
      setAutocompleteQuery(pinMatch[2].trim());
      setAutocompleteTarget(textarea);
      return;
    }
    // Variable mode: $partial
    const match = before.match(/\$([a-z][a-z0-9_]*)?$/);
    if (match) {
      setAutocompleteOpen(true);
      setAutocompleteCtx({ mode: "variable" });
      setAutocompleteQuery(match[1] ?? "");
      setAutocompleteTarget(textarea);
    } else {
      setAutocompleteOpen(false);
    }
  };

  const handleAutocompleteSelect = (item: AutocompleteItem) => {
    const ta = autocompleteTarget;
    if (!ta) return;
    const before = ta.value.substring(0, ta.selectionStart);
    const after = ta.value.substring(ta.selectionStart);

    let regex: RegExp;
    let buildReplacement: (m: RegExpMatchArray) => string;
    if (autocompleteCtx.mode === "pin") {
      regex = /\$([a-z][a-z0-9_]*)=([^$\n{]*)$/;
      buildReplacement = (m) => `$${m[1]}=${item.label}`;
    } else {
      regex = /\$([a-z][a-z0-9_]*)?$/;
      buildReplacement = () => `$${item.label}`;
    }

    const m = before.match(regex);
    if (!m) return;
    const start = before.length - m[0].length;
    const replacement = buildReplacement(m);
    setPrompt(`${ta.value.substring(0, start)}${replacement}${after}`);
    const cursorPos = start + replacement.length;
    queueMicrotask(() => {
      ta.setSelectionRange(cursorPos, cursorPos);
      ta.focus();
    });
    setAutocompleteOpen(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      if (canGenerate) {
        onGenerate(prompt, negativePrompt);
      }
    }
  };

  const handleSaveSubmit = () => {
    if (!onSavePreset || !saveTitle.trim() || saving) return;
    setSaving(true);
    onSavePreset(saveTitle.trim(), prompt, negativePrompt)
      .then(() => setSavePopoverOpen(false))
      .catch(console.error)
      .finally(() => setSaving(false));
  };

  return (
    <div className="generate-view">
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

      <PromptAutocomplete
        textarea={autocompleteTarget}
        items={autocompleteItems}
        open={autocompleteOpen}
        query={autocompleteQuery}
        onSelect={handleAutocompleteSelect}
        onClose={() => setAutocompleteOpen(false)}
      />

      {/* Prompt bar */}
      <form className="prompt-bar" onSubmit={handleSubmit}>
        {/* Fast-gen badge */}
        {selectedModel?.fast_gen && (
          <div className="prompt-bar__fast-badge">
            Fast generation — {selectedModel.default_steps} steps, no negative prompt
          </div>
        )}

        <GenerationQueueStatus
          jobs={activeJobs}
          lastFailed={lastFailed?.type === "generate" ? lastFailed : null}
          dismissedFailureId={dismissedFailureId}
          onDismissFailure={setDismissedFailureId}
          onCancelJob={onCancelJob}
        />

        {/* Negative prompt (collapsible) — hidden for fast-gen models.
            No autocomplete wire-up: the caret-position mirror-div only
            produces correct coordinates for <textarea>. */}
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

          {variables.length > 0 && (
            <button
              type="button"
              className="prompt-bar__var-pill"
              title="Insert variable (⌘4 to manage)"
              onClick={() => {
                const ta = positivePromptRef.current;
                if (!ta) return;
                const start = ta.selectionStart;
                const newValue = `${ta.value.substring(0, start)}$${ta.value.substring(start)}`;
                setPrompt(newValue);
                queueMicrotask(() => {
                  ta.setSelectionRange(start + 1, start + 1);
                  ta.focus();
                  updateAutocomplete(ta);
                });
              }}
            >
              $
            </button>
          )}

          <textarea
            ref={positivePromptRef}
            id="positive-prompt-ta"
            className="prompt-bar__input"
            placeholder={
              !selectedModel
                ? "Select a model first..."
                : incompatible
                  ? "Selected model is not compatible with this backend..."
                : variables.length > 0
                  ? "Describe what you want to see... (type $ to use variables)"
                  : "Describe what you want to see..."
            }
            value={prompt}
            onChange={(e) => {
              setPrompt(e.target.value);
              updateAutocomplete(e.target);
            }}
            onKeyUp={(e) => updateAutocomplete(e.currentTarget)}
            onKeyDown={handleKeyDown}
            rows={2}
            disabled={!selectedModel || incompatible}
          />

          <button
            type="submit"
            className="prompt-bar__generate"
            disabled={!canGenerate}
            title={
              !selectedModel
                ? "Select a model first"
                : incompatible
                  ? "Selected model is not compatible with this backend"
                  : !prompt.trim()
                    ? "Enter a prompt to generate"
                    : undefined
            }
          >
            Generate
          </button>

          {onSavePreset && (
            <div className="prompt-bar__save-wrap">
              <button
                type="button"
                className="prompt-bar__save"
                disabled={!prompt.trim() || !selectedModel || incompatible}
                title="Save as preset"
                onClick={() => {
                  setSaveTitle(`Preset ${new Date().toLocaleDateString()}`);
                  setSavePopoverOpen(true);
                }}
              >
                &#x2606;
              </button>
              {savePopoverOpen && (
                <div className="prompt-bar__save-popover">
                  <input
                    autoFocus
                    className="prompt-bar__save-title"
                    value={saveTitle}
                    onChange={(e) => setSaveTitle(e.target.value)}
                    placeholder="Preset title..."
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setSavePopoverOpen(false);
                      if (e.key === "Enter" && saveTitle.trim()) {
                        e.preventDefault();
                        handleSaveSubmit();
                      }
                    }}
                  />
                  <div className="prompt-bar__save-actions">
                    <button
                      type="button"
                      onClick={() => setSavePopoverOpen(false)}
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={!saveTitle.trim() || saving}
                      onClick={handleSaveSubmit}
                    >
                      {saving ? "Saving..." : "Save"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </form>
    </div>
  );
}

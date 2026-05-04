/**
 * Onboarding — first-run wizard inspired by LM Studio.
 *
 * Flow:
 * 1. Welcome — mascot, tagline, single CTA
 * 2. Hardware detected — show what we found, build confidence
 * 3. Your first model — curated pick based on hardware, download size shown
 * 4. Done → into the app
 *
 * Only shown on first launch (persisted via localStorage... or later, a config file).
 */

import { useEffect, useMemo, useState } from "react";
import type { DownloadTask, HardwareProfile, ModelInfo, RemoteModelInfo } from "../lib/apiTypes";
import { formatMB, acceleratorEmoji } from "../lib/formatting";
import { isActiveDownload } from "../lib/modelDownloads";

interface Props {
  hardware: HardwareProfile | null;
  models: ModelInfo[];
  remoteModels: RemoteModelInfo[] | null;
  remoteError?: string | null;
  downloadTasks: DownloadTask[];
  onComplete: () => void;
  onUseLocalModel: (model: ModelInfo) => void;
  onDownloadModel: (model: RemoteModelInfo) => Promise<void>;
  onLoadRemoteModels: () => Promise<void>;
  onRefreshModels: () => Promise<void>;
}

type Step = "welcome" | "hardware" | "first-model";
type RecommendedModel =
  | { kind: "local"; model: ModelInfo }
  | { kind: "remote"; model: RemoteModelInfo };

function hardwareVerdict(hw: HardwareProfile): { emoji: string; text: string } {
  const vram = hw.best_vram_mb;
  if (vram >= 12_000) return { emoji: "🟢", text: "Your hardware is great for image generation!" };
  if (vram >= 6_000) return { emoji: "🟡", text: "Your hardware can run most models well." };
  if (vram > 0) return { emoji: "🟠", text: "Your hardware can run smaller models." };
  return { emoji: "🔴", text: "No GPU detected — generation will be slow." };
}

function StepDots({ current, total }: { current: number; total: number }) {
  return (
    <div className="onboarding__dots">
      {Array.from({ length: total }, (_, i) => (
        <span key={i} className={`onboarding__dot ${i + 1 === current ? "onboarding__dot--active" : ""}`} />
      ))}
    </div>
  );
}

function isCompatible(value: { compatibility: string }): boolean {
  return value.compatibility === "full" ||
    value.compatibility === "compatible" ||
    value.compatibility === "tight" ||
    value.compatibility === "unknown";
}

function safeModelId(modelId: string): string {
  return modelId.replace(/\//g, "--");
}

function chooseRecommendedModel(
  models: ModelInfo[],
  remoteModels: RemoteModelInfo[] | null,
  hardware: HardwareProfile | null,
): RecommendedModel | null {
  const local = models.find(isCompatible);
  if (local) return { kind: "local", model: local };

  const bestVram = hardware?.best_vram_mb ?? 0;
  const remote = (remoteModels ?? [])
    .filter((m) => m.model_type === "checkpoint" && isCompatible(m))
    .sort((a, b) => {
      const aFits = bestVram <= 0 || a.recommended_vram_mb <= bestVram;
      const bFits = bestVram <= 0 || b.recommended_vram_mb <= bestVram;
      if (aFits !== bFits) return aFits ? -1 : 1;
      if (a.is_featured !== b.is_featured) return a.is_featured ? -1 : 1;
      return a.size_mb - b.size_mb;
    })[0];

  return remote ? { kind: "remote", model: remote } : null;
}

function findDownload(model: RemoteModelInfo, tasks: DownloadTask[]): DownloadTask | null {
  const id = model.id;
  const safeId = safeModelId(id);
  return tasks.find((task) => task.model_id === id || task.model_id === safeId) ?? null;
}

export default function Onboarding({
  hardware,
  models,
  remoteModels,
  remoteError,
  downloadTasks,
  onComplete,
  onUseLocalModel,
  onDownloadModel,
  onLoadRemoteModels,
  onRefreshModels,
}: Props) {
  const [step, setStep] = useState<Step>("welcome");
  const [startingDownload, setStartingDownload] = useState(false);
  const [downloadStartedId, setDownloadStartedId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  useEffect(() => {
    if (step === "first-model" && remoteModels === null) {
      void onLoadRemoteModels();
    }
  }, [onLoadRemoteModels, remoteModels, step]);

  const recommendedModel = useMemo(
    () => chooseRecommendedModel(models, remoteModels, hardware),
    [hardware, models, remoteModels],
  );
  const download = recommendedModel?.kind === "remote"
    ? findDownload(recommendedModel.model, downloadTasks)
    : null;
  const downloadStarted = recommendedModel?.kind === "remote" &&
    (downloadStartedId === recommendedModel.model.id || !!download);
  const downloadActive = !!download && isActiveDownload(download);
  const downloadComplete = download?.status === "completed";
  const downloadFailed = download?.status === "failed";

  const handlePrimaryAction = async () => {
    if (!recommendedModel) return;
    setDownloadError(null);

    if (recommendedModel.kind === "local") {
      onUseLocalModel(recommendedModel.model);
      onComplete();
      return;
    }

    if (downloadComplete) {
      await onRefreshModels();
      onComplete();
      return;
    }

    setStartingDownload(true);
    try {
      await onDownloadModel(recommendedModel.model);
      setDownloadStartedId(recommendedModel.model.id);
    } catch (error) {
      setDownloadError(error instanceof Error ? error.message : "Download failed");
    } finally {
      setStartingDownload(false);
    }
  };

  const handleContinueInBackground = async () => {
    await onRefreshModels();
    onComplete();
  };

  const remoteModelsLoading = remoteModels === null && !remoteError;
  const modelName = recommendedModel?.model.name ?? "";
  const modelDescription = recommendedModel?.model.description ?? "";
  const modelCompatibility = recommendedModel?.model.compatibility ?? "";
  const primaryLabel = recommendedModel?.kind === "local"
    ? "Use this model \u2192"
    : downloadComplete
      ? "Start generating \u2192"
      : downloadActive
        ? `Downloading ${Math.round((download?.progress ?? 0) * 100)}%`
        : startingDownload
          ? "Starting download..."
          : "Download model";

  return (
    <div className="onboarding">
      <div className="onboarding__card">
        {/* Step 1: Welcome */}
        {step === "welcome" && (
          <div className="onboarding__step">
            <span className="onboarding__mascot">🐰</span>
            <h1 className="onboarding__title">Flopsy</h1>
            <p className="onboarding__tagline">
              Local AI image generation on your computer.
            </p>
            <button
              className="onboarding__cta"
              onClick={() => setStep("hardware")}
            >
              Get Started →
            </button>
            <StepDots current={1} total={3} />
          </div>
        )}

        {/* Step 2: Hardware detected */}
        {step === "hardware" && (
          <div className="onboarding__step">
            <span className="onboarding__mascot">🐰</span>
            <h1 className="onboarding__title">Your hardware</h1>

            {hardware ? (() => {
              const verdict = hardwareVerdict(hardware);
              return <>
                <p className="onboarding__verdict">
                  {verdict.emoji} {verdict.text}
                </p>

                <details className="onboarding__hw-details">
                  <summary className="onboarding__hw-summary">Details</summary>
                  <div className="onboarding__hw-card">
                    {hardware.gpus.length > 0 ? (
                      <div className="onboarding__hw-row onboarding__hw-row--highlight">
                        <span className="onboarding__hw-label">
                          {acceleratorEmoji(hardware.recommended_accelerator)} GPU
                        </span>
                        <span className="onboarding__hw-value">{hardware.gpus[0].name}</span>
                      </div>
                    ) : (
                      <div className="onboarding__hw-row">
                        <span className="onboarding__hw-label">⚪ GPU</span>
                        <span className="onboarding__hw-value onboarding__hw-value--muted">
                          None detected
                        </span>
                      </div>
                    )}
                    {hardware.gpus.length > 0 && (
                      <div className="onboarding__hw-row">
                        <span className="onboarding__hw-label">Memory</span>
                        <span className="onboarding__hw-value">
                          {formatMB(hardware.best_vram_mb)}
                        </span>
                      </div>
                    )}
                    <div className="onboarding__hw-row">
                      <span className="onboarding__hw-label">System RAM</span>
                      <span className="onboarding__hw-value">{formatMB(hardware.ram_mb)}</span>
                    </div>
                  </div>
                </details>
              </>;
            })() : (
              <div className="onboarding__hw-card">
                <p className="onboarding__hw-detecting">Detecting hardware...</p>
              </div>
            )}

            <div className="onboarding__actions">
              <button className="onboarding__back" onClick={() => setStep("welcome")}>
                ← Back
              </button>
              <button
                className="onboarding__cta"
                onClick={() => setStep("first-model")}
                disabled={!hardware}
              >
                Continue →
              </button>
            </div>
            <StepDots current={2} total={3} />
          </div>
        )}

        {/* Step 3: Your first model */}
        {step === "first-model" && (
          <div className="onboarding__step">
            <span className="onboarding__mascot">🐰</span>
            <h1 className="onboarding__title">Your first model</h1>
            <p className="onboarding__subtitle">
              {recommendedModel?.kind === "local"
                ? "You already have a compatible image model installed."
                : "Download a starter image model before generating."}
              {recommendedModel ? " We picked one that works with your hardware." : ""}
            </p>

            {remoteModelsLoading && !recommendedModel ? (
              <div className="onboarding__model-card">
                <p className="onboarding__hw-detecting">Loading recommended models...</p>
              </div>
            ) : recommendedModel ? (
              <div className="onboarding__model-card">
                <div className="onboarding__model-header">
                  <span className="onboarding__model-name">{modelName}</span>
                  <span className="onboarding__model-compat">
                    {hardware && modelCompatibility === "full"
                      ? `✓ Runs great on ${hardware.gpus[0]?.name ?? "your hardware"}`
                      : "✓ Compatible"}
                  </span>
                </div>
                <p className="onboarding__model-desc">
                  {modelName === "DreamShaper 8"
                    ? "Great for photorealistic images and artistic styles. A perfect starting point."
                    : modelDescription}
                </p>
                <div className="onboarding__model-meta">
                  {recommendedModel.kind === "local" ? (
                    <span>Installed locally</span>
                  ) : (
                    <>
                      <span>{formatMB(recommendedModel.model.size_mb)} download</span>
                      <span>{formatMB(recommendedModel.model.recommended_vram_mb)} recommended memory</span>
                    </>
                  )}
                </div>
                {recommendedModel.kind === "remote" && downloadStarted && (
                  <div className="onboarding__download-progress" role="status" aria-live="polite">
                    <div className="onboarding__download-progress-row">
                      <span>
                        {downloadComplete
                          ? "Download complete"
                          : downloadFailed
                            ? "Download failed"
                            : "Downloading"}
                      </span>
                      <span>{Math.round((download?.progress ?? 0) * 100)}%</span>
                    </div>
                    <progress max={100} value={Math.round((download?.progress ?? 0) * 100)} />
                    {download && (
                      <div className="onboarding__download-meta">
                        {formatMB(download.downloaded_mb)} of {formatMB(download.total_mb)}
                        {download.speed_mbps > 0 ? ` · ${download.speed_mbps.toFixed(1)} MB/s` : ""}
                      </div>
                    )}
                  </div>
                )}
                {(downloadError || (downloadFailed && download?.error)) && (
                  <div className="onboarding__error" role="alert">
                    {downloadError || download?.error}
                  </div>
                )}
              </div>
            ) : (
              <div className="onboarding__model-card">
                <p className="onboarding__hw-detecting">
                  {remoteError ?? "No compatible models found for your hardware."}
                </p>
                {remoteError && (
                  <button className="onboarding__back" onClick={() => void onLoadRemoteModels()}>
                    Retry
                  </button>
                )}
              </div>
            )}

            <div className="onboarding__actions">
              <button className="onboarding__back" onClick={() => setStep("hardware")}>
                ← Back
              </button>
              {recommendedModel && (
                <button
                  className="onboarding__cta onboarding__cta--download"
                  onClick={() => void handlePrimaryAction()}
                  disabled={startingDownload || downloadActive}
                >
                  {primaryLabel}
                </button>
              )}
            </div>
            {recommendedModel?.kind === "remote" && downloadStarted && !downloadComplete && (
              <button className="onboarding__skip" onClick={() => void handleContinueInBackground()}>
                Continue while it downloads
              </button>
            )}
            <button className="onboarding__skip" onClick={onComplete}>
              Skip for now
            </button>
            <StepDots current={3} total={3} />
          </div>
        )}
      </div>
    </div>
  );
}

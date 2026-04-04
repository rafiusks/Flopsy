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

import { useState } from "react";
import { HardwareProfile, ModelInfo } from "../lib/api";

interface Props {
  hardware: HardwareProfile | null;
  models: ModelInfo[];
  onComplete: () => void;
  onDownloadModel: (model: ModelInfo) => void;
}

type Step = "welcome" | "hardware" | "first-model";

function formatMB(mb: number): string {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb} MB`;
}

function acceleratorLabel(acc: string): string {
  const labels: Record<string, string> = {
    cuda: "NVIDIA CUDA",
    mps: "Apple Metal",
    rocm: "AMD ROCm",
    directml: "DirectML",
    cpu: "CPU",
  };
  return labels[acc] || acc;
}

function acceleratorEmoji(acc: string): string {
  const emojis: Record<string, string> = {
    cuda: "🟢",
    mps: "🟣",
    rocm: "🔴",
    directml: "🔵",
    cpu: "⚪",
  };
  return emojis[acc] || "⚪";
}

export default function Onboarding({ hardware, models, onComplete, onDownloadModel }: Props) {
  const [step, setStep] = useState<Step>("welcome");
  // Find the best model for first-time setup
  const recommendedModel = models.find(
    (m) => m.compatibility === "full" || m.compatibility === "compatible"
  );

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
            <p className="onboarding__version">Version 0.1.0</p>
          </div>
        )}

        {/* Step 2: Hardware detected */}
        {step === "hardware" && (
          <div className="onboarding__step">
            <span className="onboarding__mascot">🐰</span>
            <h1 className="onboarding__title">Your hardware</h1>
            <p className="onboarding__subtitle">
              Here's what Flopsy detected. This determines which models you can run.
            </p>

            {hardware ? (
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
                      None detected — CPU mode
                    </span>
                  </div>
                )}
                {hardware.gpus.length > 0 && (
                  <div className="onboarding__hw-row">
                    <span className="onboarding__hw-label">VRAM</span>
                    <span className="onboarding__hw-value">
                      {formatMB(hardware.best_vram_mb)}
                    </span>
                  </div>
                )}
                <div className="onboarding__hw-row">
                  <span className="onboarding__hw-label">RAM</span>
                  <span className="onboarding__hw-value">{formatMB(hardware.ram_mb)}</span>
                </div>
                <div className="onboarding__hw-row">
                  <span className="onboarding__hw-label">Backend</span>
                  <span className="onboarding__hw-value">
                    {acceleratorLabel(hardware.recommended_accelerator)}
                  </span>
                </div>
              </div>
            ) : (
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
          </div>
        )}

        {/* Step 3: Your first model */}
        {step === "first-model" && (
          <div className="onboarding__step">
            <span className="onboarding__mascot">🐰</span>
            <h1 className="onboarding__title">Your first model</h1>
            <p className="onboarding__subtitle">
              Let's download your first image generation model.
              {recommendedModel
                ? " We picked one that works great with your hardware."
                : ""}
            </p>

            {recommendedModel ? (
              <div className="onboarding__model-card">
                <div className="onboarding__model-header">
                  <span className="onboarding__model-name">{recommendedModel.name}</span>
                  <span className="onboarding__model-compat">
                    {recommendedModel.compatibility === "full"
                      ? "✓ Full GPU Offload"
                      : "Compatible"}
                  </span>
                </div>
                <p className="onboarding__model-desc">{recommendedModel.description}</p>
                <div className="onboarding__model-meta">
                  <span>
                    {recommendedModel.default_width}×{recommendedModel.default_height}
                  </span>
                  <span>Min: {formatMB(recommendedModel.min_vram_mb)}</span>
                  <span>Rec: {formatMB(recommendedModel.recommended_vram_mb)}</span>
                </div>
              </div>
            ) : (
              <div className="onboarding__model-card">
                <p className="onboarding__hw-detecting">
                  No compatible models found for your hardware.
                </p>
              </div>
            )}

            <div className="onboarding__actions">
              <button className="onboarding__back" onClick={() => setStep("hardware")}>
                ← Back
              </button>
              {recommendedModel && (
                <button
                  className="onboarding__cta onboarding__cta--download"
                  onClick={() => {
                    onDownloadModel(recommendedModel);
                    onComplete();
                  }}
                >
                  Download & Start →
                </button>
              )}
            </div>
            <button className="onboarding__skip" onClick={onComplete}>
              Skip for now
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

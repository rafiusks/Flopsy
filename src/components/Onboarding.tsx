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
import { formatMB } from "../lib/formatting";

interface Props {
  hardware: HardwareProfile | null;
  models: ModelInfo[];
  onComplete: () => void;
  onDownloadModel: (model: ModelInfo) => void;
}

type Step = "welcome" | "hardware" | "first-model";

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
            <StepDots current={1} total={3} />
          </div>
        )}

        {/* Step 2: Hardware detected */}
        {step === "hardware" && (
          <div className="onboarding__step">
            <span className="onboarding__mascot">🐰</span>
            <h1 className="onboarding__title">Your hardware</h1>

            {hardware ? (
              <>
                <p className="onboarding__verdict">
                  {hardwareVerdict(hardware).emoji} {hardwareVerdict(hardware).text}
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
              </>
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
            <StepDots current={2} total={3} />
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
                    {hardware && recommendedModel.compatibility === "full"
                      ? `✓ Runs great on ${hardware.gpus[0]?.name ?? "your hardware"}`
                      : "✓ Compatible"}
                  </span>
                </div>
                <p className="onboarding__model-desc">
                  {recommendedModel.name === "DreamShaper 8"
                    ? "Great for photorealistic images and artistic styles. A perfect starting point."
                    : recommendedModel.description}
                </p>
                <div className="onboarding__model-meta">
                  <span>{formatMB(recommendedModel.min_vram_mb)} download</span>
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
            <StepDots current={3} total={3} />
          </div>
        )}
      </div>
    </div>
  );
}

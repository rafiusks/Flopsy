import { GenerationSettings, orientationFromDims } from "../components/SettingsPanel";
import type { ModelInfo } from "./apiTypes";
import { preferenceKeys } from "./preferences";

export const defaultGenerationSettings: GenerationSettings = {
  width: 1024,
  height: 1024,
  steps: 25,
  guidanceScale: 7.5,
  seed: null,
  iterations: 1,
  selectedRatio: "1:1",
  orientation: "square",
  sizeMultiplier: 1,
};

export function generationSettingsKey(modelId: string): string {
  return preferenceKeys.generationSettings(modelId);
}

export function buildRecommendedSettings(model: ModelInfo): GenerationSettings {
  const orientation = orientationFromDims(model.default_width, model.default_height);
  return {
    width: model.default_width,
    height: model.default_height,
    steps: model.default_steps,
    guidanceScale: model.default_guidance_scale,
    seed: null,
    iterations: 1,
    selectedRatio: orientation === "square" ? "1:1" : null,
    orientation,
    sizeMultiplier: 1,
  };
}

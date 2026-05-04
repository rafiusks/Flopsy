import { describe, expect, it } from "vitest";
import type { ModelInfo } from "./apiTypes";
import {
  buildRecommendedSettings,
  defaultGenerationSettings,
  generationSettingsKey,
} from "./generationSettings";

function model(overrides: Partial<ModelInfo> = {}): ModelInfo {
  return {
    id: "test/model",
    name: "Test Model",
    description: "",
    category: "general",
    arch: "sdxl",
    min_vram_mb: 6000,
    recommended_vram_mb: 8000,
    compatibility: "compatible",
    default_width: 1344,
    default_height: 768,
    default_steps: 28,
    fast_gen: false,
    default_guidance_scale: 5.5,
    min_steps: 1,
    max_steps: 150,
    ...overrides,
  };
}

describe("generation settings helpers", () => {
  it("builds recommended settings from model defaults", () => {
    expect(buildRecommendedSettings(model())).toEqual({
      width: 1344,
      height: 768,
      steps: 28,
      guidanceScale: 5.5,
      seed: null,
      iterations: 1,
      selectedRatio: null,
      orientation: "landscape",
      sizeMultiplier: 1,
    });
  });

  it("uses the shared preference key namespace", () => {
    expect(generationSettingsKey("org/model")).toBe("flopsy:settings:org/model");
  });

  it("keeps default settings explicit", () => {
    expect(defaultGenerationSettings).toMatchObject({
      width: 1024,
      height: 1024,
      selectedRatio: "1:1",
      orientation: "square",
    });
  });
});

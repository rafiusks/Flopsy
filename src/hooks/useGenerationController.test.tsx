import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ModelInfo } from "../lib/apiTypes";
import { generationSettingsKey } from "../lib/generationSettings";
import { QueueJob } from "./useJobQueue";
import { useGenerationController } from "./useGenerationController";
import { AddToast } from "./useToasts";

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
    default_width: 1024,
    default_height: 1024,
    default_steps: 25,
    fast_gen: false,
    default_guidance_scale: 6,
    min_steps: 1,
    max_steps: 150,
    ...overrides,
  };
}

function failedJob(overrides: Partial<QueueJob> = {}): QueueJob {
  return {
    id: "failed-job",
    type: "generate",
    status: "failed",
    params: {},
    result: null,
    error: "backend exploded",
    created_at: "",
    started_at: null,
    completed_at: null,
    current_step: 0,
    total_steps: 0,
    preview_b64: null,
    priority: 10,
    time_seconds: null,
    ...overrides,
  };
}

function renderController({
  models = [model()],
  submitJob = vi.fn().mockResolvedValue({ job_id: "job-1", position: 0 }),
  addToast = vi.fn(() => "t1") as AddToast,
  navigate = vi.fn(),
  showOnboarding = false,
  lastFailed = null as QueueJob | null,
} = {}) {
  const rendered = renderHook(() =>
    useGenerationController({
      models,
      showOnboarding,
      submitJob,
      addToast,
      navigate,
      lastFailed,
    }),
  );

  return { ...rendered, submitJob, addToast, navigate };
}

describe("useGenerationController", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("auto-selects the first compatible model and loads persisted settings", async () => {
    localStorage.setItem(
      generationSettingsKey("test/model"),
      JSON.stringify({
        width: 768,
        height: 512,
        steps: 18,
        guidanceScale: 7,
        seed: 42,
        iterations: 3,
        selectedRatio: null,
        orientation: "landscape",
        sizeMultiplier: 1,
      }),
    );

    const { result } = renderController({
      models: [
        model({ id: "bad/model", compatibility: "incompatible" }),
        model({ id: "test/model" }),
      ],
    });

    await waitFor(() => {
      expect(result.current.selectedModel?.id).toBe("test/model");
      expect(result.current.settings.width).toBe(768);
    });
  });

  it("submits one generate job per requested iteration", async () => {
    const { result, submitJob, addToast } = renderController();

    await waitFor(() => {
      expect(result.current.selectedModel?.id).toBe("test/model");
    });

    act(() => {
      result.current.updateSettings({
        ...result.current.settings,
        width: 640,
        height: 768,
        iterations: 2,
        seed: 100,
      });
    });

    await act(async () => {
      await result.current.handleGenerate("a $style=oil $subject=cat", "$bad=blur");
    });

    expect(submitJob).toHaveBeenCalledTimes(2);
    expect(submitJob).toHaveBeenNthCalledWith(1, "generate", {
      model_id: "test/model",
      prompt: "a $style$subject",
      negative_prompt: "$bad",
      width: 640,
      height: 768,
      steps: 25,
      guidance_scale: 6,
      seed: 100,
      pins: { style: "oil", subject: "cat", bad: "blur" },
    });
    expect(submitJob).toHaveBeenNthCalledWith(2, "generate", expect.objectContaining({
      seed: 101,
    }));
    expect(addToast).toHaveBeenCalledWith(expect.objectContaining({
      type: "info",
      title: "Queued 2 jobs",
    }));
  });

  it("surfaces queue submission failures as toasts", async () => {
    const submitJob = vi.fn().mockRejectedValue(new Error("backend down"));
    const { result, addToast } = renderController({ submitJob });

    await waitFor(() => {
      expect(result.current.selectedModel?.id).toBe("test/model");
    });

    await act(async () => {
      await result.current.handleGenerate("prompt", "");
    });

    expect(addToast).toHaveBeenCalledWith(expect.objectContaining({
      type: "error",
      title: "Queue error",
      message: "backend down",
    }));
  });

  it("reacts to failed queue jobs", async () => {
    let lastFailed: QueueJob | null = null;
    const addToast = vi.fn(() => "t1") as AddToast;
    const rendered = renderHook(() =>
      useGenerationController({
        models: [model()],
        showOnboarding: false,
        submitJob: vi.fn().mockResolvedValue({ job_id: "job-1", position: 0 }),
        addToast,
        navigate: vi.fn(),
        lastFailed,
      }),
    );

    await waitFor(() => {
      expect(rendered.result.current.selectedModel?.id).toBe("test/model");
    });

    lastFailed = failedJob();
    rendered.rerender();

    await waitFor(() => {
      expect(addToast).toHaveBeenCalledWith(expect.objectContaining({
        type: "error",
        title: "Generation failed",
        message: "backend exploded",
      }));
    });
  });
});

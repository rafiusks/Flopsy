import { useCallback, useEffect, useState } from "react";
import { AppSection } from "../components/IconRail";
import { GenerationSettings, orientationFromDims } from "../components/SettingsPanel";
import { QueueJob } from "./useJobQueue";
import { AddToast } from "./useToasts";
import type { GalleryEntry, ModelInfo, SavedPrompt } from "../lib/apiTypes";
import { libraryClient } from "../lib/apiClients/libraryClient";
import { modelClient } from "../lib/apiClients/modelClient";
import { getErrorMessage, truncate } from "../lib/formatting";
import {
  buildRecommendedSettings,
  defaultGenerationSettings,
  generationSettingsKey,
} from "../lib/generationSettings";
import { getOptionalPreference, setPreference } from "../lib/preferences";
import { parsePins } from "../lib/parsePins";

type SubmitJob = (
  type: QueueJob["type"],
  params: Record<string, unknown>,
  priority?: number,
) => Promise<{ job_id: string; position: number }>;

type Navigate = (section: AppSection, params?: Record<string, unknown>) => void;

export function useGenerationController({
  models,
  showOnboarding,
  submitJob,
  addToast,
  navigate,
  lastFailed,
}: {
  models: ModelInfo[];
  showOnboarding: boolean;
  submitJob: SubmitJob;
  addToast: AddToast;
  navigate: Navigate;
  lastFailed: QueueJob | null;
}) {
  const [selectedModel, setSelectedModel] = useState<ModelInfo | null>(null);
  const [modelLoaded, setModelLoaded] = useState(false);
  const [remixEntry, setRemixEntry] = useState<GalleryEntry | null>(null);
  const [settings, setSettings] = useState<GenerationSettings>(defaultGenerationSettings);

  useEffect(() => {
    if (!selectedModel) return;
    const persisted = getOptionalPreference<GenerationSettings>(
      generationSettingsKey(selectedModel.id),
    );
    setSettings(persisted ?? buildRecommendedSettings(selectedModel));
    setModelLoaded(false);
  }, [selectedModel?.id]);

  useEffect(() => {
    if (showOnboarding || selectedModel || models.length === 0) return;
    const best = models.find(
      (m) => m.compatibility === "full" || m.compatibility === "compatible"
    );
    if (best) setSelectedModel(best);
  }, [models, selectedModel, showOnboarding]);

  useEffect(() => {
    if (!lastFailed) return;
    if (lastFailed.type === "generate") setModelLoaded(false);
    addToast({
      type: "error",
      title: lastFailed.type === "generate" ? "Generation failed" : "Queue job failed",
      message: truncate(lastFailed.error ?? "Unknown backend error", 120),
      autoDismiss: 8000,
    });
  }, [addToast, lastFailed]);

  const selectedModelId = selectedModel?.id;
  const updateSettings = useCallback((next: GenerationSettings) => {
    setSettings(next);
    if (selectedModelId) setPreference(generationSettingsKey(selectedModelId), next);
  }, [selectedModelId]);

  const handleResetSettings = useCallback(() => {
    if (!selectedModel) return;
    updateSettings(buildRecommendedSettings(selectedModel));
  }, [selectedModel, updateSettings]);

  const handleGenerate = useCallback(async (prompt: string, negativePrompt: string) => {
    if (!selectedModel) return;
    setModelLoaded(true);
    const count = Math.max(1, settings.iterations);
    const posParsed = parsePins(prompt);
    const negParsed = parsePins(negativePrompt);
    const pins = { ...posParsed.pins, ...negParsed.pins };

    try {
      await Promise.all(
        Array.from({ length: count }, (_, i) =>
          submitJob("generate", {
            model_id: selectedModel.id,
            prompt: posParsed.cleanPrompt,
            negative_prompt: negParsed.cleanPrompt,
            width: settings.width,
            height: settings.height,
            steps: settings.steps,
            guidance_scale: settings.guidanceScale,
            seed: settings.seed === null ? null : settings.seed + i,
            ...(Object.keys(pins).length > 0 ? { pins } : {}),
          }),
        ),
      );
      addToast({
        type: "info",
        title: count > 1 ? `Queued ${count} jobs` : "Added to queue",
        message: `Generating "${truncate(prompt, 40)}"`,
        autoDismiss: 3000,
      });
    } catch (e) {
      addToast({
        type: "error",
        title: "Queue error",
        message: getErrorMessage(e, "Failed to submit job"),
        autoDismiss: 5000,
      });
    }
  }, [addToast, selectedModel, settings, submitJob]);

  const handleEject = useCallback(async () => {
    try {
      await modelClient.unloadModel();
      setModelLoaded(false);
      addToast({
        type: "info",
        title: "Model Unloaded",
        message: "GPU memory freed.",
        autoDismiss: 3000,
      });
    } catch (e) {
      console.error("Failed to eject model:", e);
    }
  }, [addToast]);

  const handleOnboardingDownload = useCallback((model: ModelInfo) => {
    setSelectedModel(model);
    addToast({
      type: "success",
      title: "Model Selected",
      message: `${model.name} is ready. It will download on first generation.`,
      autoDismiss: 5000,
    });
  }, [addToast]);

  const applySettingsAndNavigate = useCallback((
    model: ModelInfo,
    genSettings: GenerationSettings,
    entry: GalleryEntry,
  ) => {
    setPreference(generationSettingsKey(model.id), genSettings);
    if (model.id !== selectedModelId) {
      setSelectedModel(model);
    } else {
      setSettings(genSettings);
    }
    setRemixEntry(entry);
    navigate("generate");
  }, [navigate, selectedModelId]);

  const handleRemix = useCallback((entry: GalleryEntry) => {
    const model = models.find((m) => m.id === entry.model_id) ?? selectedModel;
    if (!model) return;

    const orientation = orientationFromDims(entry.width, entry.height);
    applySettingsAndNavigate(model, {
      width: entry.width,
      height: entry.height,
      steps: entry.steps,
      guidanceScale: entry.guidance_scale,
      seed: entry.seed,
      iterations: 1,
      selectedRatio: orientation === "square" ? "1:1" : null,
      orientation,
      sizeMultiplier: 1,
    }, entry);
  }, [applySettingsAndNavigate, models, selectedModel]);

  const handleLoadPreset = useCallback((preset: SavedPrompt) => {
    const model = models.find((m) => m.id === preset.model_id) ?? selectedModel;
    if (!model) {
      addToast({
        type: "error",
        title: "Model not found",
        message: `Model ${preset.model_id} is not available locally.`,
        autoDismiss: 5000,
      });
      return;
    }

    applySettingsAndNavigate(model, {
      width: preset.settings.width,
      height: preset.settings.height,
      steps: preset.settings.steps,
      guidanceScale: preset.settings.guidance_scale,
      seed: preset.settings.seed,
      iterations: 1,
      selectedRatio: null,
      orientation: orientationFromDims(preset.settings.width, preset.settings.height),
      sizeMultiplier: 1,
    }, {
      id: "",
      prompt: preset.prompt,
      negative_prompt: preset.negative_prompt,
      model_id: model.id,
      width: preset.settings.width,
      height: preset.settings.height,
      steps: preset.settings.steps,
      guidance_scale: preset.settings.guidance_scale,
      seed: preset.settings.seed ?? 0,
      time_seconds: 0,
      created_at: "",
      has_image: false,
    });
  }, [addToast, applySettingsAndNavigate, models, selectedModel]);

  const handleSavePreset = useCallback(async (title: string, prompt: string, negativePrompt: string) => {
    if (!selectedModel) return;

    try {
      await libraryClient.prompts.create({
        title,
        prompt,
        negative_prompt: negativePrompt,
        model_id: selectedModel.id,
        settings: {
          width: settings.width,
          height: settings.height,
          steps: settings.steps,
          guidance_scale: settings.guidanceScale,
          seed: settings.seed,
        },
      });
      addToast({
        type: "success",
        title: "Preset saved",
        message: `"${truncate(title, 30)}" saved to library.`,
        autoDismiss: 3000,
      });
    } catch (e) {
      addToast({
        type: "error",
        title: "Save failed",
        message: getErrorMessage(e, "Failed to save preset"),
        autoDismiss: 5000,
      });
      throw e;
    }
  }, [addToast, selectedModel, settings]);

  const handleModelSelectFromBrowser = useCallback((model: ModelInfo) => {
    setSelectedModel(model);
    navigate("generate");
  }, [navigate]);

  return {
    selectedModel,
    modelLoaded,
    settings,
    remixEntry,
    setSelectedModel,
    setRemixEntry,
    updateSettings,
    handleResetSettings,
    handleGenerate,
    handleEject,
    handleOnboardingDownload,
    handleRemix,
    handleLoadPreset,
    handleSavePreset,
    handleModelSelectFromBrowser,
  };
}

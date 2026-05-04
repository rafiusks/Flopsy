import { useCallback, useEffect, useRef, useState } from "react";
import { chatClient } from "../lib/apiClients/chatClient";
import type { ChatModelEntry } from "../lib/apiTypes";

interface UseChatModelRuntimeArgs {
  loadModel?: string;
  onModelLoaded?: () => void;
  maxLoadPolls?: number;
  loadPollDelayMs?: number;
}

const sleep = (ms: number) =>
  ms > 0 ? new Promise((resolve) => setTimeout(resolve, ms)) : Promise.resolve();

export function useChatModelRuntime({
  loadModel,
  onModelLoaded,
  maxLoadPolls = 60,
  loadPollDelayMs = 1000,
}: UseChatModelRuntimeArgs = {}) {
  const [selectedModel, setSelectedModel] = useState<string | null>(null);
  const [availableModels, setAvailableModels] = useState<ChatModelEntry[]>([]);
  const [chatAvailable, setChatAvailable] = useState(true);
  const [loadedModel, setLoadedModel] = useState<string | null>(null);
  const [isModelLoading, setIsModelLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refreshAvailableModels = useCallback(async () => {
    try {
      const models = await chatClient.getModels();
      const safeModels = Array.isArray(models) ? models : [];
      if (mountedRef.current) setAvailableModels(safeModels);
      return safeModels;
    } catch {
      return [];
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const status = await chatClient.getStatus();
        if (!mountedRef.current) return;
        setChatAvailable(status.available);
        setLoadedModel(status.loaded_model);
        if (status.loaded_model) setSelectedModel(status.loaded_model);
      } catch {
        /* backend not running */
      }

      await refreshAvailableModels();
    })();
  }, [refreshAvailableModels]);

  const loadModelByFilename = useCallback(async (filename: string) => {
    setSelectedModel(filename);
    setIsModelLoading(true);
    setError(null);
    try {
      await chatClient.loadModel(filename);
      void refreshAvailableModels();
      for (let i = 0; i < maxLoadPolls; i++) {
        await sleep(loadPollDelayMs);
        if (!mountedRef.current) return;
        const status = await chatClient.getStatus();
        if (!mountedRef.current) return;
        if (status.health === "ok" && status.loaded_model) {
          setLoadedModel(status.loaded_model);
          setIsModelLoading(false);
          onModelLoaded?.();
          return;
        }
        if (status.health === "error") {
          throw new Error("Model failed to load");
        }
      }
      throw new Error("Model loading timed out");
    } catch (caught) {
      if (!mountedRef.current) return;
      setError(caught instanceof Error ? caught.message : "Failed to load model");
      setIsModelLoading(false);
    }
  }, [loadPollDelayMs, maxLoadPolls, onModelLoaded, refreshAvailableModels]);

  const pendingLoadModel = useRef(loadModel);
  const loadModelTriggered = useRef<string | null>(null);
  useEffect(() => {
    if (loadModel) pendingLoadModel.current = loadModel;
    const target = pendingLoadModel.current;
    if (target && loadModelTriggered.current !== target) {
      loadModelTriggered.current = target;
      void loadModelByFilename(target);
    }
  }, [loadModel, loadModelByFilename]);

  const unloadModel = useCallback(async () => {
    try {
      await chatClient.unloadModel();
      setLoadedModel(null);
    } catch {
      /* ignore */
    }
  }, []);

  return {
    selectedModel,
    setSelectedModel,
    availableModels,
    chatAvailable,
    loadedModel,
    isModelLoading,
    error,
    loadModel: loadModelByFilename,
    unloadModel,
  };
}

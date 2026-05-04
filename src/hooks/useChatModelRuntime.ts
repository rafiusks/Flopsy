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

      try {
        const models = await chatClient.getModels();
        if (mountedRef.current) setAvailableModels(Array.isArray(models) ? models : []);
      } catch {
        /* ignore */
      }
    })();
  }, []);

  const loadModelByFilename = useCallback(async (filename: string) => {
    setSelectedModel(filename);
    setIsModelLoading(true);
    setError(null);
    try {
      await chatClient.loadModel(filename);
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
  }, [loadPollDelayMs, maxLoadPolls, onModelLoaded]);

  const pendingLoadModel = useRef(loadModel);
  const loadModelTriggered = useRef(false);
  useEffect(() => {
    const target = pendingLoadModel.current;
    if (target && !loadModelTriggered.current && availableModels.length > 0) {
      loadModelTriggered.current = true;
      void loadModelByFilename(target);
    }
  }, [availableModels, loadModelByFilename]);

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

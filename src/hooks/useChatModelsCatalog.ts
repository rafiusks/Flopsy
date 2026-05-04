import { useCallback, useEffect, useState } from "react";
import { chatClient } from "../lib/apiClients/chatClient";
import type { ChatModelEntry, SystemRAM } from "../lib/apiTypes";

export function useChatModelsCatalog() {
  const [systemRAM, setSystemRAM] = useState<SystemRAM | null>(null);
  const [localModels, setLocalModels] = useState<ChatModelEntry[]>([]);

  useEffect(() => {
    chatClient.getSystemRAM().then(setSystemRAM).catch(() => {});
  }, []);

  const refreshLocalModels = useCallback(async () => {
    try {
      const models = await chatClient.getModels();
      setLocalModels(Array.isArray(models) ? models : []);
      return Array.isArray(models) ? models : [];
    } catch {
      setLocalModels([]);
      return [];
    }
  }, []);

  useEffect(() => {
    void refreshLocalModels();
  }, [refreshLocalModels]);

  const deleteLocalModel = useCallback(async (filename: string) => {
    await chatClient.deleteModel(filename);
    await refreshLocalModels();
  }, [refreshLocalModels]);

  return {
    systemRAM,
    localModels,
    refreshLocalModels,
    deleteLocalModel,
  };
}

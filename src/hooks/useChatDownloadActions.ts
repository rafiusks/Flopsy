import { useCallback, useState } from "react";
import { chatClient } from "../lib/apiClients/chatClient";

export type ChatDownloadAction = "pausing" | "cancelling" | null;

export function useChatDownloadActions(downloadId: string) {
  const [action, setAction] = useState<ChatDownloadAction>(null);

  const pauseDownload = useCallback(async () => {
    setAction("pausing");
    try {
      await chatClient.pauseDownload(downloadId);
    } catch {
      setAction(null);
    }
  }, [downloadId]);

  const cancelDownload = useCallback(async () => {
    setAction("cancelling");
    try {
      await chatClient.cancelDownload(downloadId);
    } catch {
      setAction(null);
    }
  }, [downloadId]);

  return {
    action,
    pauseDownload,
    cancelDownload,
  };
}

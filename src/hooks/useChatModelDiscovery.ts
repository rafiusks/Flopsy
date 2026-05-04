import { useCallback, useEffect, useRef, useState } from "react";
import { chatClient } from "../lib/apiClients/chatClient";
import type { ChatDiscoverModel } from "../lib/apiTypes";

export const CHAT_MODEL_DISCOVER_DEBOUNCE_MS = 500;

export function useChatModelDiscovery(query: string) {
  const [models, setModels] = useState<ChatDiscoverModel[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const results = await chatClient.discover(query || undefined);
      if (mountedRef.current) setModels(results);
    } catch {
      if (mountedRef.current) setError("HuggingFace search failed - check your connection");
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    const handle = setTimeout(() => {
      if (!cancelled) void load();
    }, query ? CHAT_MODEL_DISCOVER_DEBOUNCE_MS : 0);

    return () => {
      cancelled = true;
      clearTimeout(handle);
    };
  }, [load, query]);

  return {
    models,
    loading,
    error,
    retry: load,
  };
}

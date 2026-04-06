/**
 * React hooks for talking to the Flopsy backend.
 * Handles loading states, errors, and polling for backend readiness.
 */

import { useState, useEffect, useCallback } from "react";
import { api, HardwareProfile, ModelInfo, RemoteModelInfo } from "../lib/api";
import { getErrorMessage } from "../lib/formatting";

export function useBackendStatus() {
  const [connected, setConnected] = useState(false);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let cancelled = false;
    let interval: ReturnType<typeof setInterval>;

    const check = async () => {
      try {
        await api.health();
        if (!cancelled) {
          setConnected(true);
          setChecking(false);
          clearInterval(interval);
        }
      } catch {
        if (!cancelled) setConnected(false);
      }
    };

    // Poll every second until backend is ready
    check();
    interval = setInterval(check, 1000);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  return { connected, checking };
}

export function useHardware() {
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const hw = await api.getHardware();
      setHardware(hw);
      setError(null);
    } catch (e) {
      setError(getErrorMessage(e, "Failed to load hardware info"));
    } finally {
      setLoading(false);
    }
  }, []);

  return { hardware, loading, error, refresh };
}

export function remoteToModelInfo(r: RemoteModelInfo): ModelInfo {
  return {
    id: r.id,
    name: r.name,
    description: r.description,
    category: r.tags[0] || "general",
    arch: r.arch || "sd",
    min_vram_mb: r.min_vram_mb,
    recommended_vram_mb: r.recommended_vram_mb,
    compatibility: r.compatibility === "unknown" ? "compatible" : r.compatibility as ModelInfo["compatibility"],
    default_width: r.default_width,
    default_height: r.default_height,
    default_steps: r.default_steps,
    fast_gen: r.fast_gen ?? false,
    default_guidance_scale: r.default_guidance_scale ?? 7.5,
    min_steps: r.min_steps ?? 1,
    max_steps: r.max_steps ?? 150,
  };
}

export function useModels() {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const featured = await api.getFeaturedModels();
      setModels(featured.filter((m) => m.is_local).map(remoteToModelInfo));
      setError(null);
    } catch (e) {
      setError(getErrorMessage(e, "Failed to load models"));
    } finally {
      setLoading(false);
    }
  }, []);

  return { models, loading, error, refresh };
}


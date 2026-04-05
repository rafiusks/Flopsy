/**
 * React hooks for talking to the Flopsy backend.
 * Handles loading states, errors, and polling for backend readiness.
 */

import { useState, useEffect, useCallback } from "react";
import { api, HardwareProfile, ModelInfo, GenerateRequest, GenerateResponse, RemoteModelInfo } from "../lib/api";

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
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  return { hardware, loading, error, refresh };
}

function remoteToModelInfo(r: RemoteModelInfo): ModelInfo {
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
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  return { models, loading, error, refresh };
}

/**
 * @deprecated Use useGenerate from hooks/useGenerate.ts instead.
 * This REST-based hook doesn't support progress or cancel.
 * Kept for backward compatibility with POST /api/generate.
 */
export function useGenerate() {
  const [generating, setGenerating] = useState(false);
  const [result, setResult] = useState<GenerateResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const generate = useCallback(async (req: GenerateRequest) => {
    setGenerating(true);
    setError(null);
    try {
      const res = await api.generate(req);
      setResult(res);
      return res;
    } catch (e: any) {
      setError(e.message);
      return null;
    } finally {
      setGenerating(false);
    }
  }, []);

  const reset = useCallback(() => {
    setResult(null);
    setError(null);
  }, []);

  return { generating, result, error, generate, reset };
}

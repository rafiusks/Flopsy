/**
 * React hooks for talking to the Flopsy backend.
 * Handles loading states, errors, and polling for backend readiness.
 */

import { useState, useEffect, useCallback } from "react";
import { api, HardwareProfile, LocalModelInfo, ModelInfo, RemoteModelInfo } from "../lib/api";
import { getErrorMessage } from "../lib/formatting";

// Arch → pipeline-type defaults used to fill in generation settings for
// local models that aren't in the featured registry. Mirrors the backend
// RESOLUTION_LIMITS / fast_gen heuristics.
const ARCH_DEFAULTS: Record<string, {
  width: number; height: number; steps: number;
  guidance: number; fastGen: boolean;
  minSteps: number; maxSteps: number;
  minVram: number; recVram: number;
}> = {
  sd15:       { width: 512,  height: 512,  steps: 20, guidance: 7.5, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 3500,  recVram: 4000  },
  sd21:       { width: 768,  height: 768,  steps: 20, guidance: 7.5, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 4000,  recVram: 6000  },
  sdxl:       { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 6000,  recVram: 8000  },
  pony:       { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 6000,  recVram: 8000  },
  illustrious:{ width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 6000,  recVram: 8000  },
  noob:       { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 6000,  recVram: 8000  },
  sd3:        { width: 1024, height: 1024, steps: 28, guidance: 4.5, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 10000, recVram: 16000 },
  flux:       { width: 1024, height: 1024, steps: 20, guidance: 3.5, fastGen: false, minSteps: 1,  maxSteps: 50,  minVram: 16000, recVram: 32000 },
  "z-image":  { width: 1024, height: 1024, steps: 9,  guidance: 0.0, fastGen: true,  minSteps: 4,  maxSteps: 12,  minVram: 6000,  recVram: 16000 },
  other:      { width: 512,  height: 512,  steps: 20, guidance: 7.5, fastGen: false, minSteps: 1,  maxSteps: 150, minVram: 3500,  recVram: 4000  },
};

function prettyName(id: string): string {
  const tail = id.includes("--") ? id.split("--").pop()! : id.split("/").pop() ?? id;
  return tail;
}

function deriveCompat(
  minVram: number,
  recVram: number,
  availVram: number,
): ModelInfo["compatibility"] {
  if (availVram <= 0) return "compatible";
  if (availVram >= recVram * 2) return "full";
  if (availVram >= recVram) return "compatible";
  if (availVram >= minVram) return "tight";
  return "incompatible";
}

function localToModelInfo(l: LocalModelInfo, availVram: number): ModelInfo {
  const d = ARCH_DEFAULTS[l.arch] ?? ARCH_DEFAULTS.other;
  return {
    id: l.id,
    name: prettyName(l.id),
    description: "",
    category: "general",
    arch: l.arch,
    min_vram_mb: d.minVram,
    recommended_vram_mb: d.recVram,
    compatibility: deriveCompat(d.minVram, d.recVram, availVram),
    default_width: d.width,
    default_height: d.height,
    default_steps: d.steps,
    fast_gen: d.fastGen,
    default_guidance_scale: d.guidance,
    min_steps: d.minSteps,
    max_steps: d.maxSteps,
  };
}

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
      // Start from the full local set so user-installed (non-featured) models
      // like EpicRealism show up in the Generate dropdown. For entries that do
      // match a featured entry (by safe-name normalization), prefer the
      // featured metadata — it has hand-tuned VRAM thresholds, descriptions,
      // and scheduler defaults that the arch fallback can't match.
      const [locals, featured, hw] = await Promise.all([
        api.getLocalModels(),
        api.getFeaturedModels().catch(() => [] as RemoteModelInfo[]),
        api.getHardware().catch(() => null),
      ]);
      const availVram = hw?.best_vram_mb ?? 0;
      const featuredById = new Map(
        featured.map((r) => [r.id.replace(/\//g, "--"), r]),
      );
      const merged = locals.map((l) => {
        const match = featuredById.get(l.id);
        return match ? remoteToModelInfo(match) : localToModelInfo(l, availVram);
      });
      setModels(merged);
      setError(null);
    } catch (e) {
      setError(getErrorMessage(e, "Failed to load models"));
    } finally {
      setLoading(false);
    }
  }, []);

  return { models, loading, error, refresh };
}


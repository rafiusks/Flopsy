import type {
  HardwareProfile,
  LocalModelInfo,
  ModelInfo,
  RemoteModelInfo,
} from "./apiTypes";

const ARCH_DEFAULTS: Record<string, {
  width: number;
  height: number;
  steps: number;
  guidance: number;
  fastGen: boolean;
  minSteps: number;
  maxSteps: number;
  minVram: number;
  recVram: number;
}> = {
  sd15: { width: 512, height: 512, steps: 20, guidance: 7.5, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 3500, recVram: 4000 },
  sd21: { width: 768, height: 768, steps: 20, guidance: 7.5, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 4000, recVram: 6000 },
  sdxl: { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 6000, recVram: 8000 },
  pony: { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 6000, recVram: 8000 },
  illustrious: { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 6000, recVram: 8000 },
  noob: { width: 1024, height: 1024, steps: 25, guidance: 6.0, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 6000, recVram: 8000 },
  sd3: { width: 1024, height: 1024, steps: 28, guidance: 4.5, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 10000, recVram: 16000 },
  flux: { width: 1024, height: 1024, steps: 20, guidance: 3.5, fastGen: false, minSteps: 1, maxSteps: 50, minVram: 16000, recVram: 32000 },
  "z-image": { width: 1024, height: 1024, steps: 9, guidance: 0.0, fastGen: true, minSteps: 4, maxSteps: 12, minVram: 6000, recVram: 16000 },
  other: { width: 512, height: 512, steps: 20, guidance: 7.5, fastGen: false, minSteps: 1, maxSteps: 150, minVram: 3500, recVram: 4000 },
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

function requiresMlxBackend(id: string): boolean {
  const lower = id.toLowerCase();
  return lower.includes("mflux") || lower.includes("mlx");
}

function applyBackendAvailability(
  model: ModelInfo,
  availableBackends: string[],
): ModelInfo {
  if (requiresMlxBackend(model.id) && !availableBackends.includes("mlx")) {
    return {
      ...model,
      compatibility: "incompatible",
      description: model.description || "Requires the MLX/mflux backend.",
    };
  }
  return model;
}

function localToModelInfo(
  localModel: LocalModelInfo,
  availVram: number,
  availableBackends: string[] = [],
): ModelInfo {
  const defaults = ARCH_DEFAULTS[localModel.arch] ?? ARCH_DEFAULTS.other;
  return applyBackendAvailability({
    id: localModel.id,
    name: prettyName(localModel.id),
    description: "",
    category: "general",
    arch: localModel.arch,
    min_vram_mb: defaults.minVram,
    recommended_vram_mb: defaults.recVram,
    compatibility: deriveCompat(defaults.minVram, defaults.recVram, availVram),
    default_width: defaults.width,
    default_height: defaults.height,
    default_steps: defaults.steps,
    fast_gen: defaults.fastGen,
    default_guidance_scale: defaults.guidance,
    min_steps: defaults.minSteps,
    max_steps: defaults.maxSteps,
  }, availableBackends);
}

export function remoteToModelInfo(
  remoteModel: RemoteModelInfo,
  availableBackends: string[] = [],
): ModelInfo {
  return applyBackendAvailability({
    id: remoteModel.id,
    name: remoteModel.name,
    description: remoteModel.description,
    category: remoteModel.tags[0] || "general",
    arch: remoteModel.arch || "sd",
    min_vram_mb: remoteModel.min_vram_mb,
    recommended_vram_mb: remoteModel.recommended_vram_mb,
    compatibility: remoteModel.compatibility === "unknown"
      ? "compatible"
      : remoteModel.compatibility as ModelInfo["compatibility"],
    default_width: remoteModel.default_width,
    default_height: remoteModel.default_height,
    default_steps: remoteModel.default_steps,
    fast_gen: remoteModel.fast_gen ?? false,
    default_guidance_scale: remoteModel.default_guidance_scale ?? 7.5,
    min_steps: remoteModel.min_steps ?? 1,
    max_steps: remoteModel.max_steps ?? 150,
  }, availableBackends);
}

export function buildModelCatalog(
  localModels: LocalModelInfo[],
  featuredModels: RemoteModelInfo[],
  hardware: HardwareProfile | null,
): ModelInfo[] {
  const availVram = hardware?.best_vram_mb ?? 0;
  const availableBackends = hardware?.available_backends ?? [];
  const featuredById = new Map(
    featuredModels.map((remoteModel) => [remoteModel.id.replace(/\//g, "--"), remoteModel]),
  );

  return localModels.map((localModel) => {
    const match = featuredById.get(localModel.id);
    return match
      ? remoteToModelInfo(match, availableBackends)
      : localToModelInfo(localModel, availVram, availableBackends);
  });
}

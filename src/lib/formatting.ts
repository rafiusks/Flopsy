/** Shared formatting utilities. */

export function truncate(text: string, max = 80): string {
  return text.length > max ? text.slice(0, max - 3) + "\u2026" : text;
}

export function getErrorMessage(err: unknown, fallback = "An error occurred"): string {
  return err instanceof Error ? err.message : fallback;
}

export function formatNumber(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

export function modelBaseName(modelId: string): string {
  return modelId.split("/").pop() ?? modelId;
}

export function formatMB(mb: number): string {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  if (mb > 0) return `${mb} MB`;
  return "—";
}

export function acceleratorLabel(acc: string): string {
  const labels: Record<string, string> = {
    cuda: "NVIDIA CUDA",
    mps: "Apple Metal",
    rocm: "AMD ROCm",
    directml: "DirectML",
    cpu: "CPU Only",
  };
  return labels[acc] || acc;
}

export function acceleratorColor(acc: string): string {
  const colors: Record<string, string> = {
    cuda: "#76b900",
    mps: "#a855f7",
    rocm: "#ed1c24",
    directml: "#0078d4",
    cpu: "#6b7280",
  };
  return colors[acc] || "#6b7280";
}

export function compatibilityColor(level: string): string {
  const colors: Record<string, string> = {
    full: "#22c55e",
    compatible: "#eab308",
    tight: "#f97316",
    incompatible: "#ef4444",
  };
  return colors[level] || "#6b7280";
}

export function acceleratorEmoji(acc: string): string {
  const emojis: Record<string, string> = {
    cuda: "🟢",
    mps: "🟣",
    rocm: "🔴",
    directml: "🔵",
    cpu: "⚪",
  };
  return emojis[acc] || "⚪";
}

// Architecture taxonomy used across the Models screen. ARCH_ORDER drives
// grouping order; archLabel() is the canonical short label. SDXL fine-tune
// arches (pony/illustrious/noob) display as their family name — components
// that need to disambiguate from base SDXL can append "(SDXL)" themselves.
export const ARCH_ORDER = [
  "flux", "sd3", "z-image", "sdxl", "pony", "illustrious", "noob", "sd21", "sd15", "other",
] as const;

const ARCH_LABELS: Record<string, string> = {
  sd15: "SD 1.5",
  sd21: "SD 2.1",
  sdxl: "SDXL",
  pony: "Pony",
  illustrious: "Illustrious",
  noob: "NoobAI",
  sd3: "SD 3",
  flux: "FLUX",
  "z-image": "Z-Image",
  other: "Other",
};

export function archLabel(arch: string): string {
  return ARCH_LABELS[arch] ?? arch;
}

// Compact relative-time formatter for "last used" timestamps. Takes a unix
// epoch in seconds (as the backend serves it). Returns "Never" for null.
export function relativeUsed(ts: number | null | undefined): string {
  if (ts == null || !Number.isFinite(ts)) return "Never";
  const sec = Date.now() / 1000 - ts;
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`;
  if (sec < 604800) return `${Math.floor(sec / 86400)}d`;
  if (sec < 2629800) return `${Math.floor(sec / 604800)}w`;
  if (sec < 31557600) return `${Math.floor(sec / 2629800)}mo`;
  return `${Math.floor(sec / 31557600)}y`;
}

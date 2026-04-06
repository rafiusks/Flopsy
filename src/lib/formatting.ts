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

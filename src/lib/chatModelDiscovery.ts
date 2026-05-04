import type { ChatDiscoverModel, SystemRAM } from "./apiTypes";

export type ChatModelSizeFilter = "all" | "small" | "medium" | "large";
export type ChatModelSortKey = "downloads" | "likes" | "updated";

export const CHAT_MODEL_SIZE_FILTERS: { key: ChatModelSizeFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "small", label: "Small (\u22643B)" },
  { key: "medium", label: "Medium (4-9B)" },
  { key: "large", label: "Large (10B+)" },
];

export const CHAT_MODEL_SORT_OPTIONS: { key: ChatModelSortKey; label: string }[] = [
  { key: "downloads", label: "Most Downloaded" },
  { key: "likes", label: "Most Liked" },
  { key: "updated", label: "Recently Updated" },
];

const TAG_MAP: Record<string, string> = {
  conversational: "Chat",
  "image-text-to-text": "Vision",
  "text-generation": "Text Gen",
  translation: "Translation",
};

const TAG_COLORS: Record<string, string> = {
  conversational: "blue",
  "image-text-to-text": "purple",
  "text-generation": "teal",
  translation: "orange",
};

export function extractChatModelParamsB(tags: string[]): number | null {
  for (const tag of tags) {
    const match = tag.match(/(\d+(?:\.\d+)?)[bB]/);
    if (match) return parseFloat(match[1]);
  }
  return null;
}

export function chatModelCompatibilityDot(
  paramsB: number | null,
  systemRAM: SystemRAM | null,
): string {
  if (paramsB === null || !systemRAM) return "var(--text-muted)";
  const estimatedMB = paramsB * 0.6 * 1024;
  const headroom = systemRAM.total_ram_mb - 4096;
  if (estimatedMB <= headroom * 0.7) return "var(--green)";
  if (estimatedMB <= headroom) return "var(--yellow)";
  return "var(--red)";
}

export function matchesChatModelSizeFilter(
  paramsB: number | null,
  filter: ChatModelSizeFilter,
): boolean {
  if (filter === "all") return true;
  if (paramsB === null) return true;
  if (filter === "small") return paramsB <= 3;
  if (filter === "medium") return paramsB >= 4 && paramsB <= 9;
  if (filter === "large") return paramsB >= 10;
  return true;
}

export function chatModelCapabilityTags(
  tags: string[],
): { key: string; label: string; color: string }[] {
  const result: { key: string; label: string; color: string }[] = [];
  for (const tag of tags) {
    const label = TAG_MAP[tag];
    if (label) {
      result.push({ key: tag, label, color: TAG_COLORS[tag] ?? "blue" });
    }
  }
  return result;
}

export function sortChatModels(
  models: ChatDiscoverModel[],
  key: ChatModelSortKey,
): ChatDiscoverModel[] {
  const sorted = [...models];
  switch (key) {
    case "downloads":
      sorted.sort((a, b) => (b.downloads ?? 0) - (a.downloads ?? 0));
      break;
    case "likes":
      sorted.sort((a, b) => (b.likes ?? 0) - (a.likes ?? 0));
      break;
    case "updated":
      sorted.sort((a, b) => (b.last_modified ?? "").localeCompare(a.last_modified ?? ""));
      break;
  }
  return sorted;
}

export function filterAndSortChatModels(
  models: ChatDiscoverModel[],
  sizeFilter: ChatModelSizeFilter,
  sortKey: ChatModelSortKey,
): ChatDiscoverModel[] {
  return sortChatModels(
    models.filter((model) =>
      matchesChatModelSizeFilter(extractChatModelParamsB(model.tags), sizeFilter),
    ),
    sortKey,
  );
}

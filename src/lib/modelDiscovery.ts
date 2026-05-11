import type { RemoteModelInfo } from "./apiTypes";

export type DiscoverSortKey = "trending" | "popular" | "downloads" | "size_asc" | "size_desc";
export type HuggingFaceSearchSort = "trending" | "downloads" | "likes";

export interface DiscoverSourceSelection {
  featured: boolean;
  huggingface: boolean;
  civitai: boolean;
}

export const DEFAULT_DISCOVER_SOURCES: DiscoverSourceSelection = {
  featured: true,
  huggingface: true,
  civitai: true,
};

export const DISCOVER_SEARCH_DEBOUNCE_MS = 400;

export function sameDiscoverSources(
  left: DiscoverSourceSelection,
  right: DiscoverSourceSelection,
): boolean {
  return left.featured === right.featured &&
    left.huggingface === right.huggingface &&
    left.civitai === right.civitai;
}

function dedupeRemoteModels(modelsToDedupe: RemoteModelInfo[]): RemoteModelInfo[] {
  const seen = new Set<string>();
  return modelsToDedupe.filter((model) => {
    if (seen.has(model.id)) return false;
    seen.add(model.id);
    return true;
  });
}

export function mergeDiscoverSearchResults({
  query,
  sources,
  discoverModels,
  remoteResults,
}: {
  query: string;
  sources: DiscoverSourceSelection;
  discoverModels: RemoteModelInfo[] | null;
  remoteResults: RemoteModelInfo[][];
}): RemoteModelInfo[] {
  const combined = ([] as RemoteModelInfo[]).concat(...remoteResults);

  if (sources.featured && discoverModels) {
    const normalizedQuery = query.toLowerCase();
    const featuredMatches = discoverModels.filter(
      (model) => model.source === "featured" && (
        model.id.toLowerCase().includes(normalizedQuery) ||
        model.name.toLowerCase().includes(normalizedQuery)
      ),
    );
    combined.unshift(...featuredMatches);
  }

  return dedupeRemoteModels(combined);
}

export function sortDiscoverModels(
  models: RemoteModelInfo[],
  sort: DiscoverSortKey,
): RemoteModelInfo[] {
  const arr = [...models];
  switch (sort) {
    case "downloads":
      arr.sort((a, b) => b.downloads - a.downloads);
      break;
    case "size_asc":
      arr.sort((a, b) => a.size_mb - b.size_mb);
      break;
    case "size_desc":
      arr.sort((a, b) => b.size_mb - a.size_mb);
      break;
    case "popular":
      arr.sort((a, b) => b.likes - a.likes);
      break;
    case "trending":
      break;
  }
  return arr;
}

export function searchSortForDiscoverSort(sort: DiscoverSortKey): HuggingFaceSearchSort {
  switch (sort) {
    case "downloads":
      return "downloads";
    case "popular":
      return "likes";
    case "trending":
    case "size_asc":
    case "size_desc":
      return "trending";
  }
}

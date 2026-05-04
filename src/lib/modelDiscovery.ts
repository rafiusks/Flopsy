import type { RemoteModelInfo } from "./apiTypes";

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

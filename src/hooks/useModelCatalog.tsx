import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import type {
  DiskUsage,
  DownloadTask,
  DownloadVariant,
  ExampleImage,
  HardwareProfile,
  LocalModelInfo,
  ModelInfo,
  RemoteModelInfo,
} from "../lib/apiTypes";
import { modelClient } from "../lib/apiClients/modelClient";
import { systemClient } from "../lib/apiClients/systemClient";
import { getErrorMessage } from "../lib/formatting";
import { buildModelCatalog } from "../lib/modelCatalog";
import {
  DEFAULT_DISCOVER_SOURCES,
  DISCOVER_SEARCH_DEBOUNCE_MS,
  mergeDiscoverSearchResults,
  sameDiscoverSources,
  searchSortForDiscoverSort,
} from "../lib/modelDiscovery";
import type { DiscoverSortKey, DiscoverSourceSelection } from "../lib/modelDiscovery";
import {
  DOWNLOAD_POLL_INTERVAL_MS,
  downloadSnapshot,
} from "../lib/modelDownloads";

export { buildModelCatalog, remoteToModelInfo } from "../lib/modelCatalog";
export type { DiscoverSourceSelection } from "../lib/modelDiscovery";

interface ModelCatalogContextValue {
  hardware: HardwareProfile | null;
  hardwareLoading: boolean;
  hardwareError: string | null;
  models: ModelInfo[];
  modelsLoading: boolean;
  modelsError: string | null;
  localModels: LocalModelInfo[];
  localModelsLoading: boolean;
  localModelsError: string | null;
  diskUsage: DiskUsage | null;
  diskUsageError: string | null;
  downloadTasks: DownloadTask[];
  discoverModels: RemoteModelInfo[] | null;
  discoverSourcesStatus: Record<string, string>;
  discoverError: string | null;
  discoverQuery: string;
  discoverSearchResults: RemoteModelInfo[] | null;
  discoverSearching: boolean;
  refreshHardware: () => Promise<HardwareProfile | null>;
  refreshModels: () => Promise<void>;
  refreshLocalModels: () => Promise<LocalModelInfo[]>;
  refreshDiskUsage: () => Promise<DiskUsage | null>;
  refreshDownloads: () => Promise<void>;
  refreshDiscover: () => Promise<void>;
  setDiscoverQuery: (query: string) => void;
  setDiscoverSearchSources: (sources: DiscoverSourceSelection) => void;
  setDiscoverSearchSort: (sort: DiscoverSortKey) => void;
  getDownloadVariants: (modelId: string) => Promise<DownloadVariant[]>;
  getModelReadme: (modelId: string, source: string) => Promise<string | null>;
  getModelExamples: (modelId: string, source: string) => Promise<ExampleImage[]>;
  startModelDownload: (model: RemoteModelInfo, variantKey: string) => Promise<void>;
  cancelModelDownload: (modelId: string) => Promise<void>;
  deleteLocalModel: (modelId: string) => Promise<void>;
}

const ModelCatalogContext = createContext<ModelCatalogContextValue | null>(null);

export function ModelCatalogProvider({ children }: { children: ReactNode }) {
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [hardwareLoading, setHardwareLoading] = useState(true);
  const [hardwareError, setHardwareError] = useState<string | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [featuredModels, setFeaturedModels] = useState<RemoteModelInfo[]>([]);
  const [localModels, setLocalModels] = useState<LocalModelInfo[]>([]);
  const [localModelsLoading, setLocalModelsLoading] = useState(true);
  const [localModelsError, setLocalModelsError] = useState<string | null>(null);
  const [diskUsage, setDiskUsage] = useState<DiskUsage | null>(null);
  const [diskUsageError, setDiskUsageError] = useState<string | null>(null);
  const [downloadTasks, setDownloadTasks] = useState<DownloadTask[]>([]);
  const downloadSnapshotRef = useRef("");
  const [discoverModels, setDiscoverModels] = useState<RemoteModelInfo[] | null>(null);
  const [discoverSourcesStatus, setDiscoverSourcesStatus] = useState<Record<string, string>>({});
  const [discoverError, setDiscoverError] = useState<string | null>(null);
  const [discoverQuery, setDiscoverQueryState] = useState("");
  const [discoverSearchSources, setDiscoverSearchSourcesState] = useState<DiscoverSourceSelection>(
    DEFAULT_DISCOVER_SOURCES,
  );
  const [discoverSearchSort, setDiscoverSearchSortState] = useState<DiscoverSortKey>("trending");
  const [discoverSearchResults, setDiscoverSearchResults] = useState<RemoteModelInfo[] | null>(null);
  const [discoverSearching, setDiscoverSearching] = useState(false);

  const refreshHardware = useCallback(async () => {
    setHardwareLoading(true);
    try {
      const nextHardware = await systemClient.getHardware();
      setHardware(nextHardware);
      setHardwareError(null);
      setModels((currentModels) => {
        if (currentModels.length === 0) return currentModels;
        return buildModelCatalog(localModels, featuredModels, nextHardware);
      });
      return nextHardware;
    } catch (error) {
      setHardwareError(getErrorMessage(error, "Failed to load hardware info"));
      return null;
    } finally {
      setHardwareLoading(false);
    }
  }, [featuredModels, localModels]);

  const refreshModels = useCallback(async () => {
    setHardwareLoading(true);
    setLocalModelsLoading(true);
    setModelsLoading(true);
    setHardwareError(null);
    setLocalModelsError(null);
    setModelsError(null);

    const [hardwareResult, localResult, featuredResult] = await Promise.allSettled([
      systemClient.getHardware(),
      modelClient.getLocalModels(),
      modelClient.getFeaturedModels(),
    ]);

    const nextHardware = hardwareResult.status === "fulfilled" ? hardwareResult.value : null;
    const nextLocalModels = localResult.status === "fulfilled" ? localResult.value : [];
    const nextFeaturedModels = featuredResult.status === "fulfilled" ? featuredResult.value : [];

    setHardware(nextHardware);
    setLocalModels(nextLocalModels);
    setFeaturedModels(nextFeaturedModels);
    setModels(buildModelCatalog(nextLocalModels, nextFeaturedModels, nextHardware));

    if (hardwareResult.status === "rejected") {
      setHardwareError(getErrorMessage(hardwareResult.reason, "Failed to load hardware info"));
    }
    if (localResult.status === "rejected") {
      const message = getErrorMessage(localResult.reason, "Failed to load models");
      setLocalModelsError(message);
      setModelsError(message);
    }
    if (featuredResult.status === "rejected" && localResult.status === "fulfilled") {
      setModelsError(getErrorMessage(featuredResult.reason, "Failed to load featured metadata"));
    }

    setHardwareLoading(false);
    setLocalModelsLoading(false);
    setModelsLoading(false);
  }, []);

  const refreshLocalModels = useCallback(async () => {
    setLocalModelsLoading(true);
    try {
      const nextLocalModels = await modelClient.getLocalModels();
      setLocalModels(nextLocalModels);
      setModels(buildModelCatalog(nextLocalModels, featuredModels, hardware));
      setLocalModelsError(null);
      setModelsError(null);
      return nextLocalModels;
    } catch (error) {
      const message = getErrorMessage(error, "Failed to load models");
      setLocalModelsError(message);
      setModelsError(message);
      return [];
    } finally {
      setLocalModelsLoading(false);
    }
  }, [featuredModels, hardware]);

  const refreshDiskUsage = useCallback(async () => {
    try {
      const nextDiskUsage = await modelClient.getDiskUsage();
      setDiskUsage(nextDiskUsage);
      setDiskUsageError(null);
      return nextDiskUsage;
    } catch (error) {
      setDiskUsageError(getErrorMessage(error, "Failed to load disk usage"));
      return null;
    }
  }, []);

  const refreshDownloads = useCallback(async () => {
    if (typeof document !== "undefined" && document.hidden) return;
    try {
      const list = await modelClient.getDownloads();
      const snapshot = downloadSnapshot(list);
      if (snapshot === downloadSnapshotRef.current) return;
      downloadSnapshotRef.current = snapshot;
      setDownloadTasks(list);
    } catch {
      // Downloads are background state; transient poll failures should not
      // interrupt the rest of the UI.
    }
  }, []);

  const refreshDiscover = useCallback(async () => {
    setDiscoverError(null);
    try {
      const result = await modelClient.getDiscover();
      setDiscoverModels(result.models);
      setDiscoverSourcesStatus(result.sources_status);
    } catch (error) {
      setDiscoverError(getErrorMessage(error, "Failed to load Discover"));
    }
  }, []);

  const setDiscoverQuery = useCallback((query: string) => {
    setDiscoverQueryState(query);
  }, []);

  const setDiscoverSearchSources = useCallback((sources: DiscoverSourceSelection) => {
    setDiscoverSearchSourcesState((current) => {
      if (sameDiscoverSources(current, sources)) return current;
      return sources;
    });
  }, []);

  const setDiscoverSearchSort = useCallback((sort: DiscoverSortKey) => {
    setDiscoverSearchSortState(sort);
  }, []);

  const deleteLocalModel = useCallback(async (modelId: string) => {
    await modelClient.deleteLocalModel(modelId);
    await refreshLocalModels();
  }, [refreshLocalModels]);

  const getDownloadVariants = useCallback((modelId: string) =>
    modelClient.getVariants(modelId), []);

  const getModelReadme = useCallback(async (modelId: string, source: string) => {
    const response = await modelClient.getModelReadme(modelId, source);
    return response.readme;
  }, []);

  const getModelExamples = useCallback(async (modelId: string, source: string) => {
    const response = await modelClient.getModelExamples(modelId, source);
    return response.images;
  }, []);

  const startModelDownload = useCallback(async (
    model: RemoteModelInfo,
    variantKey: string,
  ) => {
    await modelClient.startDownload(
      model.id,
      model.source,
      model.name,
      model.download_url,
      variantKey,
    );
    await refreshDownloads();
  }, [refreshDownloads]);

  const cancelModelDownload = useCallback(async (modelId: string) => {
    await modelClient.cancelDownload(modelId);
    await refreshDownloads();
  }, [refreshDownloads]);

  useEffect(() => {
    void refreshModels();
  }, [refreshModels]);

  useEffect(() => {
    void refreshDownloads();
    const timer = setInterval(() => {
      void refreshDownloads();
    }, DOWNLOAD_POLL_INTERVAL_MS);

    const handleVisibility = () => {
      if (!document.hidden) void refreshDownloads();
    };
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [refreshDownloads]);

  useEffect(() => {
    const query = discoverQuery.trim();
    if (!query) {
      setDiscoverSearchResults(null);
      setDiscoverSearching(false);
      return;
    }

    let cancelled = false;
    const timer = setTimeout(() => {
      setDiscoverSearching(true);
      void (async () => {
        try {
          const remoteSearches: Promise<RemoteModelInfo[]>[] = [];
          if (discoverSearchSources.huggingface) {
            remoteSearches.push(
              modelClient.searchHuggingFace(query, 30, searchSortForDiscoverSort(discoverSearchSort)),
            );
          }
          if (discoverSearchSources.civitai) {
            remoteSearches.push(modelClient.searchCivitai(query, 30));
          }

          const remoteResults = await Promise.all(remoteSearches);

          if (!cancelled) {
            setDiscoverSearchResults(mergeDiscoverSearchResults({
              query,
              sources: discoverSearchSources,
              discoverModels,
              remoteResults,
            }));
            setDiscoverError(null);
          }
        } catch (error) {
          if (!cancelled) {
            setDiscoverError(getErrorMessage(error, "Search failed"));
          }
        } finally {
          if (!cancelled) {
            setDiscoverSearching(false);
          }
        }
      })();
    }, DISCOVER_SEARCH_DEBOUNCE_MS);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [
    discoverModels,
    discoverQuery,
    discoverSearchSort,
    discoverSearchSources.civitai,
    discoverSearchSources.featured,
    discoverSearchSources.huggingface,
  ]);

  const value = useMemo<ModelCatalogContextValue>(() => ({
    hardware,
    hardwareLoading,
    hardwareError,
    models,
    modelsLoading,
    modelsError,
    localModels,
    localModelsLoading,
    localModelsError,
    diskUsage,
    diskUsageError,
    downloadTasks,
    discoverModels,
    discoverSourcesStatus,
    discoverError,
    discoverQuery,
    discoverSearchResults,
    discoverSearching,
    refreshHardware,
    refreshModels,
    refreshLocalModels,
    refreshDiskUsage,
    refreshDownloads,
    refreshDiscover,
    setDiscoverQuery,
    setDiscoverSearchSources,
    setDiscoverSearchSort,
    getDownloadVariants,
    getModelReadme,
    getModelExamples,
    startModelDownload,
    cancelModelDownload,
    deleteLocalModel,
  }), [
    hardware,
    hardwareLoading,
    hardwareError,
    models,
    modelsLoading,
    modelsError,
    localModels,
    localModelsLoading,
    localModelsError,
    diskUsage,
    diskUsageError,
    downloadTasks,
    discoverModels,
    discoverSourcesStatus,
    discoverError,
    discoverQuery,
    discoverSearchResults,
    discoverSearching,
    refreshHardware,
    refreshModels,
    refreshLocalModels,
    refreshDiskUsage,
    refreshDownloads,
    refreshDiscover,
    setDiscoverQuery,
    setDiscoverSearchSources,
    setDiscoverSearchSort,
    getDownloadVariants,
    getModelReadme,
    getModelExamples,
    startModelDownload,
    cancelModelDownload,
    deleteLocalModel,
  ]);

  return (
    <ModelCatalogContext.Provider value={value}>
      {children}
    </ModelCatalogContext.Provider>
  );
}

export function useModelCatalog() {
  const context = useContext(ModelCatalogContext);
  if (!context) {
    throw new Error("useModelCatalog must be used within ModelCatalogProvider");
  }
  return context;
}

export function useModelDownloads() {
  const { downloadTasks, refreshDownloads } = useModelCatalog();
  return { tasks: downloadTasks, refresh: refreshDownloads };
}

export function useModelDiscovery() {
  const {
    discoverModels,
    discoverSourcesStatus,
    discoverError,
    discoverQuery,
    discoverSearchResults,
    discoverSearching,
    refreshDiscover,
    setDiscoverQuery,
    setDiscoverSearchSources,
    setDiscoverSearchSort,
  } = useModelCatalog();
  return {
    discoverModels,
    sourcesStatus: discoverSourcesStatus,
    error: discoverError,
    query: discoverQuery,
    searchResults: discoverSearchResults,
    searching: discoverSearching,
    refresh: refreshDiscover,
    setQuery: setDiscoverQuery,
    setSearchSources: setDiscoverSearchSources,
    setSearchSort: setDiscoverSearchSort,
  };
}

import { request } from "../apiRequest";
import type {
  DiscoverResponse,
  DiskUsage,
  DownloadTask,
  DownloadVariant,
  ExamplesResponse,
  LocalModelInfo,
  ModelStatus,
  ReadmeResponse,
  RemoteModelInfo,
} from "../apiTypes";
import type { HuggingFaceSearchSort } from "../modelDiscovery";

export const modelClient = {
  loadModel: (modelId: string) =>
    request<{ status: string }>(`/api/model/load?model_id=${encodeURIComponent(modelId)}`, {
      method: "POST",
    }),
  unloadModel: () =>
    request<{ status: string }>("/api/model/unload", { method: "POST" }),
  enableLCM: () =>
    request<{ status: string; model_id?: string }>("/api/model/lcm", { method: "POST" }),
  disableLCM: () =>
    request<{ status: string; model_id?: string }>("/api/model/lcm", { method: "DELETE" }),
  getModelStatus: () =>
    request<ModelStatus>("/api/model/status"),

  optimizeCoreML: (modelId: string) =>
    request<{ status: string }>(`/api/models/optimize-coreml?model_id=${encodeURIComponent(modelId)}`, {
      method: "POST",
    }),
  getCoreMLStatus: (modelId: string) =>
    request<{ status: string; progress: number; message: string }>(
      `/api/models/convert-coreml/status?model_id=${encodeURIComponent(modelId)}`,
    ),
  cancelCoreMLConversion: (modelId: string) =>
    request<{ status: string }>(`/api/models/convert-coreml?model_id=${encodeURIComponent(modelId)}`, {
      method: "DELETE",
    }),

  getFeaturedModels: () =>
    request<RemoteModelInfo[]>("/api/sources/featured"),
  searchHuggingFace: (query: string, limit = 20, sort?: HuggingFaceSearchSort) =>
    request<RemoteModelInfo[]>(
      `/api/sources/search/hf?q=${encodeURIComponent(query)}&limit=${limit}${sort ? `&sort=${encodeURIComponent(sort)}` : ""}`,
    ),
  searchCivitai: (query: string, limit = 20) =>
    request<RemoteModelInfo[]>(`/api/sources/search/civitai?q=${encodeURIComponent(query)}&limit=${limit}`),
  getDiscover: () =>
    request<DiscoverResponse>("/api/sources/discover"),
  getModelReadme: (modelId: string, source: string) =>
    request<ReadmeResponse>(
      `/api/models/readme?model_id=${encodeURIComponent(modelId)}&source=${encodeURIComponent(source)}`,
    ),
  getModelExamples: (modelId: string, source: string) =>
    request<ExamplesResponse>(
      `/api/models/examples?model_id=${encodeURIComponent(modelId)}&source=${encodeURIComponent(source)}`,
    ),
  getVariants: (modelId: string) =>
    request<DownloadVariant[]>(`/api/sources/variants?model_id=${encodeURIComponent(modelId)}`),

  startDownload: (
    modelId: string,
    source = "huggingface",
    modelName = "",
    downloadUrl = "",
    variant = "fp16_safetensors",
  ) =>
    request<{ status: string }>(
      `/api/downloads/start?model_id=${encodeURIComponent(modelId)}&source=${source}&model_name=${encodeURIComponent(modelName)}&download_url=${encodeURIComponent(downloadUrl)}&variant=${variant}`,
      { method: "POST" },
    ),
  getDownloads: () =>
    request<DownloadTask[]>("/api/downloads"),
  cancelDownload: (modelId: string) =>
    request<{ status: string }>(`/api/downloads/cancel?model_id=${encodeURIComponent(modelId)}`, {
      method: "POST",
    }),
  getDiskUsage: () =>
    request<DiskUsage>("/api/downloads/disk"),

  getLocalModels: () =>
    request<LocalModelInfo[]>("/api/models/local"),
  getModelDiskUsage: (modelId: string) =>
    request<{ model_id: string; flopsy_mb: number; hf_cache_mb: number; total_mb: number }>(
      `/api/models/local/usage?model_id=${encodeURIComponent(modelId)}`,
    ),
  deleteLocalModel: (modelId: string) =>
    request<{ status: string }>(`/api/models/local?model_id=${encodeURIComponent(modelId)}`, {
      method: "DELETE",
    }),
};

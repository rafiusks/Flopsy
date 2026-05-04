import { request } from "../apiRequest";
import type {
  ChatDiscoverModel,
  ChatModelEntry,
  ChatStatus,
  GGUFFilesResponse,
  SystemRAM,
} from "../apiTypes";

export const chatClient = {
  getStatus: () =>
    request<ChatStatus>("/api/chat/status"),
  getModels: () =>
    request<ChatModelEntry[]>("/api/chat/models"),
  loadModel: (filename: string) =>
    request<{ status: string; model: string }>("/api/chat/models/load", {
      method: "POST",
      body: JSON.stringify({ filename }),
    }),
  unloadModel: () =>
    request<{ status: string }>("/api/chat/models/unload", {
      method: "POST",
    }),
  getGGUFFiles: (modelId: string) =>
    request<GGUFFilesResponse>(`/api/chat/gguf-files?model_id=${encodeURIComponent(modelId)}`),
  download: (repoId: string, filename: string) =>
    request<{ download_id: string; status: string; filename: string }>("/api/chat/download", {
      method: "POST",
      body: JSON.stringify({ repo_id: repoId, filename }),
    }),
  discover: (query?: string) =>
    request<ChatDiscoverModel[]>(`/api/chat/discover${query ? `?q=${encodeURIComponent(query)}` : ""}`),
  getSystemRAM: () =>
    request<SystemRAM>("/api/chat/system-ram"),
  deleteModel: (filename: string) =>
    request<{ status: string }>(`/api/chat/models/${encodeURIComponent(filename)}`, {
      method: "DELETE",
    }),
  cancelDownload: (downloadId: string) =>
    request<{ status: string }>(`/api/chat/download/${encodeURIComponent(downloadId)}`, {
      method: "DELETE",
    }),
  pauseDownload: (downloadId: string) =>
    request<{ status: string }>(`/api/chat/download/${encodeURIComponent(downloadId)}?pause=true`, {
      method: "DELETE",
    }),
};

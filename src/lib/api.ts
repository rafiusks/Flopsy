/**
 * API client for the Flopsy Python backend.
 * All communication goes through localhost HTTP.
 */

export const BASE_URL = "http://127.0.0.1:18423";
export const WS_BASE_URL = "ws://127.0.0.1:18423";

export interface GPUInfo {
  name: string;
  vram_mb: number;
  accelerator: string;
  compute_capability: string | null;
}

export interface HardwareProfile {
  os: string;
  arch: string;
  ram_mb: number;
  gpus: GPUInfo[];
  recommended_accelerator: string;
  has_gpu: boolean;
  best_vram_mb: number;
  available_backends: string[];
}

export interface ModelInfo {
  id: string;
  name: string;
  description: string;
  category: string;
  arch: string;
  min_vram_mb: number;
  recommended_vram_mb: number;
  compatibility: "full" | "compatible" | "tight" | "incompatible";
  default_width: number;
  default_height: number;
  default_steps: number;
  fast_gen: boolean;
  default_guidance_scale: number;
  min_steps: number;
  max_steps: number;
}

export interface GenerateRequest {
  model_id: string;
  prompt: string;
  negative_prompt?: string;
  width?: number;
  height?: number;
  steps?: number;
  guidance_scale?: number;
  seed?: number | null;
  pins?: Record<string, string>;
}

export interface GenerateResponse {
  gallery_id: string;
  image_url: string;
  seed_used: number;
  time_seconds: number;
  model_id: string;
  iterations_per_second: number;  // NEW
  peak_memory_mb: number;         // NEW
  backend_name: string;           // NEW
}

export interface GalleryEntry {
  id: string;
  prompt: string;
  negative_prompt: string;
  model_id: string;
  width: number;
  height: number;
  steps: number;
  guidance_scale: number;
  seed: number;
  time_seconds: number;
  created_at: string;
  has_image: boolean;
}

// ── Library ─────────────────────────────────────────────────────

export interface Variable {
  id: string;
  name: string;
  values: string[];
  created_at: number;
  updated_at: number;
}

export interface VariableListResponse {
  variables: Variable[];
}

export interface VariableCreateRequest {
  name: string;
  values: string[];
}

export interface VariableUpdateRequest {
  name?: string;
  values?: string[];
}

export interface RenameResult {
  variable_id: string;
  old_name: string;
  new_name: string;
  updated_prompt_ids: string[];
}

export interface ImportConflict {
  kind: string;
  original_name: string;
  renamed_to: string;
  reason: string;
}

export interface ImportResult {
  imported_variables: number;
  imported_prompts: number;
  conflicts: ImportConflict[];
}

export interface SavedPromptSettings {
  width: number;
  height: number;
  steps: number;
  guidance_scale: number;
  seed: number | null;
}

export interface SavedPrompt {
  id: string;
  title: string;
  prompt: string;
  negative_prompt: string;
  model_id: string;
  settings: SavedPromptSettings;
  created_at: number;
  updated_at: number;
}

export interface SavedPromptListResponse {
  prompts: SavedPrompt[];
}

export interface SavedPromptCreateRequest {
  title: string;
  prompt: string;
  negative_prompt: string;
  model_id: string;
  settings: SavedPromptSettings;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail || `Request failed: ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

// ── Model sources ────────────────────────────────────────────────

export interface RemoteModelInfo {
  id: string;
  name: string;
  description: string;
  source: "featured" | "huggingface" | "civitai" | "local";
  author: string;
  likes: number;
  downloads: number;
  tags: string[];
  min_vram_mb: number;
  recommended_vram_mb: number;
  default_width: number;
  default_height: number;
  default_steps: number;
  size_mb: number;
  is_local: boolean;
  is_featured: boolean;
  featured_badge: string;
  preview_url: string;
  download_url: string;
  compatibility: "full" | "compatible" | "tight" | "incompatible" | "unknown";
  arch: string;
  fast_gen: boolean;
  default_guidance_scale: number;
  min_steps: number;
  max_steps: number;
  license: string | null;
  trigger_words: string[];
  model_type: "checkpoint" | "lora" | "vae" | "controlnet" | "other";
  format: string | null;
  base_model: string | null;
}

export interface LocalModelInfo {
  id: string;
  path: string;
  size_mb: number;
  arch: string;
  model_type: "checkpoint" | "lora" | "vae" | "controlnet" | "other";
  format: string | null;
  is_loaded: boolean;
  last_used_at: number | null;
}

export interface DiscoverResponse {
  models: RemoteModelInfo[];
  sources_status: Record<string, string>;
}

export interface ReadmeResponse {
  readme: string | null;
  source: string;
  cached: boolean;
}

export interface ExampleImage {
  url: string;
  thumbnail_url: string | null;
}

export interface ExamplesResponse {
  images: ExampleImage[];
}

export interface ModelStatus {
  model_id: string | null;
  backend: string | null;
  lcm_active: boolean;
  pipeline_type: "sd" | "sdxl" | "sd3" | "flux" | null;
  optimizations: string[];
}

export interface FileProgress {
  filename: string;
  size_mb: number;
  status: "pending" | "downloading" | "completed";
}

export interface DownloadTask {
  model_id: string;
  model_name: string;
  source: string;
  status: "queued" | "downloading" | "completed" | "cancelled" | "failed";
  progress: number;
  downloaded_mb: number;
  total_mb: number;
  speed_mbps: number;
  error: string;
  current_file: string;
  files: FileProgress[];
}

export interface DownloadVariant {
  key: string;
  precision: "fp16" | "fp32";
  format: "safetensors" | "bin";
  total_size_mb: number;
  file_count: number;
  label: string;
  is_recommended: boolean;
  compatibility: "recommended" | "compatible" | "no_space";
}

export interface DiskUsage {
  models_count: number;
  total_mb: number;
  free_disk_mb: number;
}

// ── Upscale / Face Restore / Enhance ────────────────────────

export interface UpscaleResult {
  output_path: string;
  original_size: [number, number];
  upscaled_size: [number, number];
  scale_factor: number;
  model: string;
  time_seconds: number;
}

export interface UpscalerModelInfo {
  id: string;
  name: string;
  description: string;
  native_scale: number;
  size_mb: number;
  is_downloaded: boolean;
}

export interface FaceRestoreResult {
  output_path: string;
  original_size: [number, number];
  output_size: [number, number];
  num_faces_detected: number;
  num_faces_restored: number;
  model: string;
  time_seconds: number;
}

export interface FaceModelInfo {
  id: string;
  name: string;
  description: string;
  size_mb: number;
  detection_model_size_mb: number;
  is_downloaded: boolean;
}

export interface EnhanceResult {
  output_path: string;
  original_size: [number, number];
  output_size: [number, number];
  faces_restored: number;
  face_restore_time: number | null;
  upscale_time: number | null;
  total_time: number;
  face_model_used: string | null;
  upscaler_model_used: string | null;
}

// ── Chat ──────────────────────────────────────────────────────

export interface ChatStatus {
  available: boolean;
  server_running: boolean;
  loaded_model: string | null;
  health: "ok" | "loading" | "error";
}

export interface ChatModelEntry {
  filename: string;
  size_bytes: number;
  status: string;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface ChatTokenEvent {
  event: "token";
  content: string;
}

export interface ChatDoneEvent {
  event: "done";
  usage: { prompt_tokens: number; completion_tokens: number };
  timings: { tokens_per_second: number };
}

export interface ChatErrorEvent {
  event: "error";
  message: string;
}

export type ChatEvent = ChatTokenEvent | ChatDoneEvent | ChatErrorEvent;

export interface GGUFFile {
  filename: string;
  size_bytes: number;
  ram_estimate_mb: number;
  status: "recommended" | "fits" | "tight" | "too_large" | "downloaded";
}

export interface ChatDiscoverModel {
  id: string;
  author: string | null;
  downloads: number | null;
  likes: number | null;
  tags: string[];
  pipeline_tag: string | null;
  last_modified: string | null;
}

export interface GGUFFilesResponse {
  files: GGUFFile[];
}

export interface SystemRAM {
  total_ram_mb: number;
  available_ram_mb: number;
}

export const api = {
  health: () => request<{ status: string; version: string }>("/api/health"),
  getHardware: () => request<HardwareProfile>("/api/hardware"),
  generate: (req: GenerateRequest) =>
    request<GenerateResponse>("/api/generate", {
      method: "POST",
      body: JSON.stringify(req),
    }),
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

  // ── Core ML optimization ───────────────────────────────────
  optimizeCoreML: (modelId: string) =>
    request<{ status: string }>(`/api/models/optimize-coreml?model_id=${encodeURIComponent(modelId)}`, {
      method: "POST",
    }),
  getCoreMLStatus: (modelId: string) =>
    request<{ status: string; progress: number; message: string }>(
      `/api/models/convert-coreml/status?model_id=${encodeURIComponent(modelId)}`),
  cancelCoreMLConversion: (modelId: string) =>
    request<{ status: string }>(`/api/models/convert-coreml?model_id=${encodeURIComponent(modelId)}`, {
      method: "DELETE",
    }),

  // ── Model sources ──────────────────────────────────────────
  getFeaturedModels: () =>
    request<RemoteModelInfo[]>("/api/sources/featured"),
  searchHuggingFace: (query: string, limit = 20) =>
    request<RemoteModelInfo[]>(`/api/sources/search/hf?q=${encodeURIComponent(query)}&limit=${limit}`),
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

  // ── Variants ───────────────────────────────────────────────
  getVariants: (modelId: string) =>
    request<DownloadVariant[]>(`/api/sources/variants?model_id=${encodeURIComponent(modelId)}`),

  // ── Downloads ──────────────────────────────────────────────
  startDownload: (modelId: string, source = "huggingface", modelName = "", downloadUrl = "", variant = "fp16_safetensors") =>
    request<{ status: string }>(`/api/downloads/start?model_id=${encodeURIComponent(modelId)}&source=${source}&model_name=${encodeURIComponent(modelName)}&download_url=${encodeURIComponent(downloadUrl)}&variant=${variant}`, {
      method: "POST",
    }),
  getDownloads: () =>
    request<DownloadTask[]>("/api/downloads"),
  cancelDownload: (modelId: string) =>
    request<{ status: string }>(`/api/downloads/cancel?model_id=${encodeURIComponent(modelId)}`, {
      method: "POST",
    }),
  getDiskUsage: () =>
    request<DiskUsage>("/api/downloads/disk"),

  // ── Local models ───────────────────────────────────────────
  getLocalModels: () =>
    request<LocalModelInfo[]>("/api/models/local"),
  getModelDiskUsage: (modelId: string) =>
    request<{ model_id: string; flopsy_mb: number; hf_cache_mb: number; total_mb: number }>(
      `/api/models/local/usage?model_id=${encodeURIComponent(modelId)}`),
  deleteLocalModel: (modelId: string) =>
    request<{ status: string }>(`/api/models/local?model_id=${encodeURIComponent(modelId)}`, {
      method: "DELETE",
    }),

  // ── Upscale ──────────────────────────────────────────────
  upscaleImage: (galleryId: string, scale = 4, model = "realesrgan-x4plus") =>
    request<UpscaleResult>("/api/upscale", {
      method: "POST",
      body: JSON.stringify({ gallery_id: galleryId, scale, model }),
    }),
  getUpscalerModels: () =>
    request<{ models: UpscalerModelInfo[] }>("/api/upscale/models"),
  downloadUpscalerModel: (model = "realesrgan-x4plus") =>
    request<{ status: string; model: string }>("/api/upscale/download", {
      method: "POST",
      body: JSON.stringify({ model }),
    }),

  // ── Face Restore ────────────────────────────────────────
  restoreFaces: (
    galleryId: string,
    model = "gfpgan-v1.4",
    onlyCenterFace = false,
    weight = 0.5,
  ) =>
    request<FaceRestoreResult>("/api/face-restore", {
      method: "POST",
      body: JSON.stringify({
        gallery_id: galleryId,
        model,
        only_center_face: onlyCenterFace,
        weight,
      }),
    }),
  getFaceModels: () =>
    request<{ models: FaceModelInfo[] }>("/api/face-restore/models"),
  downloadFaceModel: (model = "gfpgan-v1.4") =>
    request<{ status: string; model: string }>("/api/face-restore/download", {
      method: "POST",
      body: JSON.stringify({ model }),
    }),

  // ── Enhance (one-click) ─────────────────────────────────
  enhanceImage: (
    galleryId: string,
    scale = 4,
    options: {
      upscalerModel?: string;
      faceModel?: string;
      faceWeight?: number;
      onlyCenterFace?: boolean;
      skipFaceRestore?: boolean;
      skipUpscale?: boolean;
    } = {},
  ) =>
    request<EnhanceResult>("/api/enhance", {
      method: "POST",
      body: JSON.stringify({
        gallery_id: galleryId,
        scale,
        upscaler_model: options.upscalerModel ?? "realesrgan-x4plus",
        face_model: options.faceModel ?? "gfpgan-v1.4",
        face_weight: options.faceWeight ?? 0.5,
        only_center_face: options.onlyCenterFace ?? false,
        skip_face_restore: options.skipFaceRestore ?? false,
        skip_upscale: options.skipUpscale ?? false,
      }),
    }),

  // ── Queue ────────────────────────────────────────────────
  submitJob: (type: string, params: Record<string, unknown>, priority: number = 10) =>
    request<{ job_id: string; status: string; position: number }>("/api/queue/submit", {
      method: "POST",
      body: JSON.stringify({ type, params, priority }),
    }),
  getQueue: () =>
    request<{ jobs: unknown[] }>("/api/queue"),
  cancelJob: (jobId: string) =>
    request<{ status: string }>(`/api/queue/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    }),

  // ── Gallery ───────────────────────────────────────────────
  getGallery: () =>
    request<GalleryEntry[]>("/api/gallery"),
  getGalleryImageUrl: (id: string) =>
    `${BASE_URL}/api/gallery/${encodeURIComponent(id)}/image`,
  deleteGalleryEntry: (id: string) =>
    request<{ status: string }>(`/api/gallery/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),

  // ── Library ───────────────────────────────────────────────────
  library: {
    variables: {
      list: (): Promise<VariableListResponse> =>
        request("/api/library/variables"),
      create: (body: VariableCreateRequest): Promise<Variable> =>
        request("/api/library/variables", {
          method: "POST",
          body: JSON.stringify(body),
        }),
      update: (id: string, body: VariableUpdateRequest): Promise<Variable> =>
        request(`/api/library/variables/${id}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        }),
      delete: (id: string): Promise<void> =>
        request(`/api/library/variables/${id}`, { method: "DELETE" }),
      rename: (id: string, newName: string, cascade = true): Promise<RenameResult> =>
        request(`/api/library/variables/${id}/rename`, {
          method: "POST",
          body: JSON.stringify({ new_name: newName, cascade }),
        }),
    },
    prompts: {
      list: (): Promise<SavedPromptListResponse> =>
        request("/api/library/prompts"),
      create: (body: SavedPromptCreateRequest): Promise<SavedPrompt> =>
        request("/api/library/prompts", {
          method: "POST",
          body: JSON.stringify(body),
        }),
      update: (id: string, body: Partial<SavedPromptCreateRequest>): Promise<SavedPrompt> =>
        request(`/api/library/prompts/${id}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        }),
      delete: (id: string): Promise<void> =>
        request(`/api/library/prompts/${id}`, { method: "DELETE" }),
    },
    export: (): Promise<Record<string, unknown>> =>
      request("/api/library/export"),
    import: (mode: "replace" | "merge", data: unknown): Promise<ImportResult> =>
      request("/api/library/import", {
        method: "POST",
        body: JSON.stringify({ mode, data }),
      }),
  },

  // ── Chat ──────────────────────────────────────────────────────
  chat: {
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
  },
};

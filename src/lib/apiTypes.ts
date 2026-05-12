import type { components } from "./generated/api-types";

type Schema<Name extends keyof components["schemas"]> = components["schemas"][Name];
type OptionalNonNullable<T> = {
  [Key in keyof T]?: NonNullable<T[Key]>;
};

export type GPUInfo = Schema<"GPUResponse">;
export type HealthResponse = Schema<"HealthResponse">;
export type HardwareProfile = Schema<"HardwareResponse">;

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

export type GenerateRequest = Schema<"GenerateRequest">;
export type GenerateResponse = Schema<"GenerateResponse">;

export type GalleryEntry = Schema<"GalleryEntryResponse">;
export type DeleteGalleryEntryResponse = Schema<"DeleteGalleryEntryResponse">;

// Library

export type Variable = Schema<"VariableResponse">;
export type VariableListResponse = Omit<Schema<"VariableListResponse">, "variables"> & {
  variables: Variable[];
};
export type VariableCreateRequest = Schema<"VariableCreateRequest">;
export type VariableUpdateRequest = OptionalNonNullable<Schema<"VariableUpdateRequest">>;
export type RenameResult = Schema<"RenameResultResponse">;
export type ImportConflict = Schema<"ImportConflict">;
export type ImportResult = Schema<"ImportResultResponse">;
export type LibraryFileInput = Schema<"LibraryFile-Input">;
export type LibraryFileOutput = Schema<"LibraryFile-Output">;
export type SavedPromptSettings = Schema<"SavedPromptSettings"> & {
  seed: number | null;
};
export type SavedPrompt = Omit<Schema<"SavedPromptResponse">, "settings"> & {
  settings: SavedPromptSettings;
};
export type SavedPromptListResponse = Omit<Schema<"SavedPromptListResponse">, "prompts"> & {
  prompts: SavedPrompt[];
};
export type SavedPromptCreateRequest = Omit<Schema<"SavedPromptCreateRequest">, "settings"> & {
  settings: SavedPromptSettings;
};

// Model sources

type RemoteSource = "featured" | "huggingface" | "civitai" | "local";
type ModelCompatibility = "full" | "compatible" | "tight" | "incompatible" | "unknown";
type ModelFileType = "checkpoint" | "lora" | "vae" | "controlnet" | "other";

export type RemoteModelInfo = Omit<
  Schema<"RemoteModelResponse">,
  "base_model" | "compatibility" | "format" | "license" | "model_type" | "source" | "trigger_words"
> & {
  source: RemoteSource;
  compatibility: ModelCompatibility;
  license: string | null;
  trigger_words: string[];
  model_type: ModelFileType;
  format: string | null;
  base_model: string | null;
};

export type LocalModelInfo = Omit<Schema<"LocalModelInfo">, "model_type"> & {
  model_type: ModelFileType;
};

export type DiscoverResponse = Omit<Schema<"DiscoverResponse">, "models"> & {
  models: RemoteModelInfo[];
};

export type ReadmeResponse = Schema<"ReadmeResponse">;
export type ExampleImage = Schema<"ExampleImage">;
export type ExamplesResponse = Schema<"ExamplesResponse">;

export type ModelStatus = Omit<Schema<"ModelStatusResponse">, "pipeline_type"> & {
  pipeline_type: "sd" | "sdxl" | "sd3" | "flux" | null;
};

export type FileProgress = Omit<Schema<"FileProgressResponse">, "status"> & {
  status: "pending" | "downloading" | "completed";
};

export type DownloadTask = Omit<Schema<"DownloadTaskResponse">, "files" | "status"> & {
  status: "queued" | "downloading" | "completed" | "cancelled" | "failed";
  files: FileProgress[];
};

export type DownloadVariant = Omit<Schema<"VariantResponse">, "compatibility" | "format" | "precision"> & {
  precision: "fp16" | "fp32" | "bf16" | "fp8" | "mixed" | string;
  format: "safetensors" | "bin" | "diffusers" | "gguf" | string;
  compatibility: "recommended" | "compatible" | "no_space";
};

export type DiskUsage = Schema<"DiskUsageResponse">;

// Upscale / face restore / enhance

type SizeTuple = [number, number];

export type UpscaleResult = Omit<Schema<"UpscaleResponse">, "original_size" | "upscaled_size"> & {
  original_size: SizeTuple;
  upscaled_size: SizeTuple;
};

export type UpscalerModelInfo = Schema<"UpscalerModelResponse">;

export type FaceRestoreResult = Omit<Schema<"FaceRestoreResponse">, "original_size" | "output_size"> & {
  original_size: SizeTuple;
  output_size: SizeTuple;
};

export type FaceModelInfo = Schema<"FaceModelResponse">;

export type EnhanceResult = Omit<Schema<"EnhanceResponse">, "original_size" | "output_size"> & {
  original_size: SizeTuple;
  output_size: SizeTuple;
};

// Chat

export type ChatStatus = Omit<Schema<"ChatStatusResponse">, "health"> & {
  health: "ok" | "loading" | "error";
};

export type ChatModelEntry = Schema<"ChatModelEntry">;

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

export type GGUFFile = Omit<Schema<"GGUFFileResponse">, "status"> & {
  status: "recommended" | "fits" | "tight" | "too_large" | "downloaded";
};

export type ChatDiscoverModel = Schema<"ChatDiscoverModel">;

export type GGUFFilesResponse = Omit<Schema<"GGUFFilesResponse">, "files"> & {
  files: GGUFFile[];
};

export type SystemRAM = Schema<"SystemRAMResponse">;

// Queue

export type SubmitJobResponse = Schema<"SubmitJobResponse">;
export type QueueJob = Omit<Schema<"QueueJobResponse">, "status" | "type"> & {
  type: "generate" | "upscale" | "face_restore" | "enhance";
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
};
export type QueueResponse = Omit<Schema<"QueueResponse">, "jobs"> & {
  jobs: QueueJob[];
};
export type CancelJobResponse = Schema<"CancelJobResponse">;

import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  DownloadTask,
  DownloadVariant,
  HardwareProfile,
  LocalModelInfo,
  RemoteModelInfo,
} from "../lib/apiTypes";
import {
  buildModelCatalog,
  ModelCatalogProvider,
  useModelCatalog,
} from "./useModelCatalog";
import { useDownloads } from "./useDownloads";
import { useModelDetailContent } from "./useModelDetailContent";
import { useModelDiskUsage } from "./useModelDiskUsage";

const mocks = vi.hoisted(() => ({
  getHardware: vi.fn(),
  getLocalModels: vi.fn(),
  getFeaturedModels: vi.fn(),
  getDiscover: vi.fn(),
  searchHuggingFace: vi.fn(),
  searchCivitai: vi.fn(),
  getDownloads: vi.fn(),
  getDiskUsage: vi.fn(),
  getModelReadme: vi.fn(),
  getModelExamples: vi.fn(),
  getVariants: vi.fn(),
  startDownload: vi.fn(),
  cancelDownload: vi.fn(),
  deleteLocalModel: vi.fn(),
}));

vi.mock("../lib/apiClients/systemClient", () => ({
  systemClient: {
    getHardware: mocks.getHardware,
  },
}));

vi.mock("../lib/apiClients/modelClient", () => ({
  modelClient: {
    getLocalModels: mocks.getLocalModels,
    getFeaturedModels: mocks.getFeaturedModels,
    getDiscover: mocks.getDiscover,
    searchHuggingFace: mocks.searchHuggingFace,
    searchCivitai: mocks.searchCivitai,
    getDownloads: mocks.getDownloads,
    getDiskUsage: mocks.getDiskUsage,
    getModelReadme: mocks.getModelReadme,
    getModelExamples: mocks.getModelExamples,
    getVariants: mocks.getVariants,
    startDownload: mocks.startDownload,
    cancelDownload: mocks.cancelDownload,
    deleteLocalModel: mocks.deleteLocalModel,
  },
}));

function hardware(overrides: Partial<HardwareProfile> = {}): HardwareProfile {
  return {
    os: "darwin",
    arch: "arm64",
    ram_mb: 32768,
    gpus: [],
    recommended_accelerator: "mps",
    has_gpu: true,
    best_vram_mb: 16000,
    available_backends: ["diffusers"],
    ...overrides,
  };
}

function localModel(overrides: Partial<LocalModelInfo> = {}): LocalModelInfo {
  return {
    id: "org--model",
    path: "/models/org--model",
    size_mb: 1000,
    arch: "sdxl",
    model_type: "checkpoint",
    format: "safetensors",
    is_loaded: false,
    last_used_at: null,
    ...overrides,
  };
}

function remoteModel(overrides: Partial<RemoteModelInfo> = {}): RemoteModelInfo {
  return {
    id: "org/model",
    name: "Featured Model",
    description: "featured metadata",
    source: "featured",
    author: "org",
    likes: 1,
    downloads: 2,
    tags: ["featured"],
    min_vram_mb: 6000,
    recommended_vram_mb: 8000,
    default_width: 1024,
    default_height: 1024,
    default_steps: 25,
    size_mb: 1000,
    is_local: false,
    is_featured: true,
    featured_badge: "Featured",
    preview_url: "",
    download_url: "",
    compatibility: "unknown",
    arch: "sdxl",
    fast_gen: false,
    default_guidance_scale: 6,
    min_steps: 1,
    max_steps: 150,
    license: null,
    trigger_words: [],
    model_type: "checkpoint",
    format: "safetensors",
    base_model: null,
    ...overrides,
  };
}

function downloadTask(overrides: Partial<DownloadTask> = {}): DownloadTask {
  return {
    model_id: "download-1",
    model_name: "Download",
    source: "huggingface",
    current_file: "",
    status: "downloading",
    progress: 0.25,
    downloaded_mb: 25,
    total_mb: 100,
    speed_mbps: 2,
    files: [],
    error: "",
    ...overrides,
  };
}

function variant(overrides: Partial<DownloadVariant> = {}): DownloadVariant {
  return {
    key: "fp16_safetensors",
    label: "FP16 safetensors",
    total_size_mb: 1000,
    file_count: 1,
    precision: "fp16",
    format: "safetensors",
    compatibility: "recommended",
    is_recommended: true,
    ...overrides,
  };
}

function wrapper({ children }: { children: ReactNode }) {
  return <ModelCatalogProvider>{children}</ModelCatalogProvider>;
}

describe("model catalog", () => {
  beforeEach(() => {
    mocks.getHardware.mockResolvedValue(hardware());
    mocks.getLocalModels.mockResolvedValue([localModel()]);
    mocks.getFeaturedModels.mockResolvedValue([remoteModel()]);
    mocks.getDiscover.mockResolvedValue({
      models: [remoteModel()],
      sources_status: { featured: "ok", huggingface: "ok", civitai: "ok" },
    });
    mocks.searchHuggingFace.mockResolvedValue([]);
    mocks.searchCivitai.mockResolvedValue([]);
    mocks.getDownloads.mockResolvedValue([]);
    mocks.getDiskUsage.mockResolvedValue({
      total_mb: 1000,
      free_disk_mb: 500,
      models_count: 2,
    });
    mocks.getModelReadme.mockResolvedValue({
      readme: "# Readme",
      source: "huggingface",
      cached: true,
    });
    mocks.getModelExamples.mockResolvedValue({
      images: [
        {
          url: "https://example.test/image.png",
          thumbnail_url: null,
        },
      ],
    });
    mocks.getVariants.mockResolvedValue([variant()]);
    mocks.startDownload.mockResolvedValue({ status: "ok" });
    mocks.cancelDownload.mockResolvedValue({ status: "ok" });
    mocks.deleteLocalModel.mockResolvedValue({ status: "ok" });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.clearAllMocks();
  });

  it("prefers featured metadata for installed models with matching safe ids", () => {
    const models = buildModelCatalog(
      [localModel({ id: "org--model" })],
      [remoteModel({ id: "org/model", name: "Curated Name" })],
      hardware(),
    );

    expect(models[0]).toMatchObject({
      id: "org/model",
      name: "Curated Name",
      description: "featured metadata",
      compatibility: "compatible",
    });
  });

  it("marks MLX-only local models incompatible when MLX is unavailable", () => {
    const models = buildModelCatalog(
      [localModel({ id: "org--mflux-model", arch: "z-image" })],
      [],
      hardware({ available_backends: ["diffusers"] }),
    );

    expect(models[0]).toMatchObject({
      compatibility: "incompatible",
      description: "Requires the MLX/mflux backend.",
    });
  });

  it("loads hardware, model catalog, local models, and downloads in one provider", async () => {
    mocks.getDownloads.mockResolvedValue([downloadTask()]);
    const { result } = renderHook(() => useModelCatalog(), { wrapper });

    await waitFor(() => {
      expect(result.current.hardware?.ram_mb).toBe(32768);
      expect(result.current.localModels).toHaveLength(1);
      expect(result.current.models[0]?.name).toBe("Featured Model");
      expect(result.current.downloadTasks).toHaveLength(1);
    });
  });

  it("keeps useDownloads as a compatibility hook over provider downloads", async () => {
    mocks.getDownloads.mockResolvedValue([downloadTask({ model_id: "chat-download" })]);
    const { result } = renderHook(() => useDownloads(), { wrapper });

    await waitFor(() => {
      expect(result.current.tasks[0]?.model_id).toBe("chat-download");
    });
  });

  it("loads model disk usage through the provider hook", async () => {
    const { result } = renderHook(() => useModelDiskUsage(), { wrapper });

    await waitFor(() => {
      expect(result.current.diskUsage?.free_disk_mb).toBe(500);
    });

    expect(mocks.getDiskUsage).toHaveBeenCalledTimes(1);
  });

  it("loads model detail readme and examples through the provider hook", async () => {
    const { result } = renderHook(
      () => useModelDetailContent({
        modelId: "org/model",
        source: "huggingface",
      }),
      { wrapper },
    );

    await waitFor(() => {
      expect(result.current.readme).toBe("# Readme");
      expect(result.current.examples).toHaveLength(1);
    });

    expect(mocks.getModelReadme).toHaveBeenCalledWith("org/model", "huggingface");
    expect(mocks.getModelExamples).toHaveBeenCalledWith("org/model", "huggingface");
  });

  it("exposes model download actions and refreshes download state after mutations", async () => {
    const remote = remoteModel({
      id: "org/model",
      name: "Featured Model",
      source: "huggingface",
      download_url: "https://example.test/model.safetensors",
    });
    const { result } = renderHook(() => useModelCatalog(), { wrapper });

    await waitFor(() => {
      expect(result.current.models).toHaveLength(1);
    });

    await expect(result.current.getDownloadVariants(remote.id)).resolves.toEqual([variant()]);

    await act(async () => {
      await result.current.startModelDownload(remote, "fp16_safetensors");
    });

    expect(mocks.startDownload).toHaveBeenCalledWith(
      "org/model",
      "huggingface",
      "Featured Model",
      "https://example.test/model.safetensors",
      "fp16_safetensors",
    );

    await act(async () => {
      await result.current.cancelModelDownload("org/model");
    });

    expect(mocks.cancelDownload).toHaveBeenCalledWith("org/model");
    expect(mocks.getDownloads).toHaveBeenCalledTimes(3);
  });

  it("loads discover data and owns debounced search state", async () => {
    const featured = remoteModel({
      id: "featured/cat",
      name: "Featured Cat",
      source: "featured",
    });
    const hf = remoteModel({
      id: "hf/cat",
      name: "HF Cat",
      source: "huggingface",
    });
    mocks.getDiscover.mockResolvedValue({
      models: [featured],
      sources_status: { featured: "ok", huggingface: "ok", civitai: "region_blocked" },
    });
    mocks.searchHuggingFace.mockResolvedValue([hf]);

    const { result } = renderHook(() => useModelCatalog(), { wrapper });

    await waitFor(() => {
      expect(result.current.models).toHaveLength(1);
    });

    await act(async () => {
      await result.current.refreshDiscover();
    });

    expect(result.current.discoverModels).toEqual([featured]);
    expect(result.current.discoverSourcesStatus.civitai).toBe("region_blocked");

    vi.useFakeTimers();
    act(() => {
      result.current.setDiscoverSearchSources({
        featured: true,
        huggingface: true,
        civitai: false,
      });
      result.current.setDiscoverQuery("cat");
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
      await Promise.resolve();
    });

    expect(result.current.discoverSearchResults?.map((model) => model.id)).toEqual([
      "featured/cat",
      "hf/cat",
    ]);
    expect(mocks.searchHuggingFace).toHaveBeenCalledWith("cat", 30, "trending");
    expect(mocks.searchCivitai).not.toHaveBeenCalled();
  });

  it("passes selected discover sort to Hugging Face search", async () => {
    mocks.getDiscover.mockResolvedValue({
      models: [],
      sources_status: { featured: "ok", huggingface: "ok", civitai: "ok" },
    });
    mocks.searchHuggingFace.mockResolvedValue([]);

    const { result } = renderHook(() => useModelCatalog(), { wrapper });

    await waitFor(() => {
      expect(result.current.models).toHaveLength(0);
    });

    vi.useFakeTimers();
    act(() => {
      result.current.setDiscoverSearchSort("downloads");
      result.current.setDiscoverSearchSources({
        featured: false,
        huggingface: true,
        civitai: false,
      });
      result.current.setDiscoverQuery("cat");
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
      await Promise.resolve();
    });

    expect(mocks.searchHuggingFace).toHaveBeenCalledWith("cat", 30, "downloads");
  });
});

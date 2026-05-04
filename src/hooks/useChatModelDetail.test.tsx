import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { DownloadTask, GGUFFile } from "../lib/apiTypes";
import { useChatModelDetail } from "./useChatModelDetail";

const mocks = vi.hoisted(() => ({
  getGGUFFiles: vi.fn(),
  download: vi.fn(),
  useChatModelReadme: vi.fn(),
  useDownloads: vi.fn(),
}));

vi.mock("../lib/apiClients/chatClient", () => ({
  chatClient: {
    getGGUFFiles: mocks.getGGUFFiles,
    download: mocks.download,
  },
}));

vi.mock("./useChatModelReadme", () => ({
  useChatModelReadme: mocks.useChatModelReadme,
}));

vi.mock("./useDownloads", () => ({
  useDownloads: mocks.useDownloads,
}));

function ggufFile(overrides: Partial<GGUFFile> = {}): GGUFFile {
  return {
    filename: "model-q4.gguf",
    size_bytes: 1024 * 1024 * 4096,
    ram_estimate_mb: 6144,
    status: "recommended",
    ...overrides,
  };
}

function downloadTask(overrides: Partial<DownloadTask> = {}): DownloadTask {
  return {
    model_id: "download-1",
    model_name: "model-q4.gguf",
    source: "huggingface",
    current_file: "model-q4.gguf",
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

describe("useChatModelDetail", () => {
  let downloadTasks: DownloadTask[];

  beforeEach(() => {
    vi.clearAllMocks();
    downloadTasks = [];
    mocks.useDownloads.mockImplementation(() => ({
      tasks: downloadTasks,
      refresh: vi.fn(),
    }));
    mocks.useChatModelReadme.mockReturnValue("# Readme");
    mocks.getGGUFFiles.mockResolvedValue({ files: [ggufFile()] });
    mocks.download.mockResolvedValue({
      download_id: "download-1",
      status: "started",
      filename: "model-q4.gguf",
    });
  });

  it("loads GGUF files and README content for a model", async () => {
    const { result } = renderHook(() => useChatModelDetail("org/chat-model"));

    await waitFor(() => {
      expect(result.current.filesLoading).toBe(false);
      expect(result.current.files).toHaveLength(1);
    });

    expect(result.current.readme).toBe("# Readme");
    expect(mocks.getGGUFFiles).toHaveBeenCalledWith("org/chat-model");
  });

  it("tracks submitted downloads and refreshes files after terminal progress", async () => {
    const { result, rerender } = renderHook(() => useChatModelDetail("org/chat-model"));

    await waitFor(() => {
      expect(result.current.files).toHaveLength(1);
    });

    await act(async () => {
      await result.current.downloadFile("model-q4.gguf");
    });

    expect(result.current.downloading.has("model-q4.gguf")).toBe(true);
    expect(mocks.download).toHaveBeenCalledWith("org/chat-model", "model-q4.gguf");

    downloadTasks = [downloadTask({ status: "completed", progress: 1 })];
    rerender();

    await waitFor(() => {
      expect(result.current.downloading.has("model-q4.gguf")).toBe(false);
    });
    expect(mocks.getGGUFFiles).toHaveBeenCalledTimes(2);
  });

  it("clears a pending download when submission fails", async () => {
    mocks.download.mockRejectedValue(new Error("failed"));
    const { result } = renderHook(() => useChatModelDetail("org/chat-model"));

    await waitFor(() => {
      expect(result.current.files).toHaveLength(1);
    });

    await act(async () => {
      await result.current.downloadFile("model-q4.gguf");
    });

    expect(result.current.downloading.has("model-q4.gguf")).toBe(false);
  });
});

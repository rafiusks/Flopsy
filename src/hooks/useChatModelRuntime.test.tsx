import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatModelEntry, ChatStatus } from "../lib/apiTypes";
import { useChatModelRuntime } from "./useChatModelRuntime";

const mocks = vi.hoisted(() => ({
  getStatus: vi.fn(),
  getModels: vi.fn(),
  loadModel: vi.fn(),
  unloadModel: vi.fn(),
}));

vi.mock("../lib/apiClients/chatClient", () => ({
  chatClient: {
    getStatus: mocks.getStatus,
    getModels: mocks.getModels,
    loadModel: mocks.loadModel,
    unloadModel: mocks.unloadModel,
  },
}));

function status(overrides: Partial<ChatStatus> = {}): ChatStatus {
  return {
    available: true,
    health: "ok",
    loaded_model: null,
    server_running: true,
    ...overrides,
  };
}

function model(overrides: Partial<ChatModelEntry> = {}): ChatModelEntry {
  return {
    filename: "model.gguf",
    size_bytes: 1024,
    status: "available",
    ...overrides,
  };
}

describe("useChatModelRuntime", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getStatus.mockResolvedValue(status());
    mocks.getModels.mockResolvedValue([model()]);
    mocks.loadModel.mockResolvedValue({ status: "ok", model: "model.gguf" });
    mocks.unloadModel.mockResolvedValue({ status: "ok" });
  });

  it("loads chat status and available local models", async () => {
    mocks.getStatus.mockResolvedValue(status({ loaded_model: "loaded.gguf" }));
    const { result } = renderHook(() => useChatModelRuntime());

    await waitFor(() => {
      expect(result.current.loadedModel).toBe("loaded.gguf");
      expect(result.current.selectedModel).toBe("loaded.gguf");
      expect(result.current.availableModels).toHaveLength(1);
    });
  });

  it("loads a model and polls status until ready", async () => {
    mocks.getStatus
      .mockResolvedValueOnce(status())
      .mockResolvedValueOnce(status({ loaded_model: "model.gguf" }));
    const onModelLoaded = vi.fn();
    const { result } = renderHook(() =>
      useChatModelRuntime({
        onModelLoaded,
        maxLoadPolls: 2,
        loadPollDelayMs: 0,
      }),
    );

    await waitFor(() => {
      expect(result.current.availableModels).toHaveLength(1);
    });

    await act(async () => {
      await result.current.loadModel("model.gguf");
    });

    expect(mocks.loadModel).toHaveBeenCalledWith("model.gguf");
    expect(result.current.loadedModel).toBe("model.gguf");
    expect(result.current.isModelLoading).toBe(false);
    expect(onModelLoaded).toHaveBeenCalled();
  });

  it("loads a new model when the loadModel prop changes", async () => {
    mocks.getStatus
      .mockResolvedValueOnce(status())
      .mockResolvedValue(status({ loaded_model: "next.gguf" }));

    const { result, rerender } = renderHook(
      ({ target }: { target?: string }) =>
        useChatModelRuntime({
          loadModel: target,
          maxLoadPolls: 1,
          loadPollDelayMs: 0,
        }),
      { initialProps: { target: undefined as string | undefined } },
    );

    await waitFor(() => {
      expect(result.current.availableModels).toHaveLength(1);
    });

    rerender({ target: "next.gguf" });

    await waitFor(() => {
      expect(mocks.loadModel).toHaveBeenCalledWith("next.gguf");
      expect(result.current.loadedModel).toBe("next.gguf");
    });
  });

  it("unloads the current model", async () => {
    mocks.getStatus.mockResolvedValue(status({ loaded_model: "model.gguf" }));
    const { result } = renderHook(() => useChatModelRuntime());

    await waitFor(() => {
      expect(result.current.loadedModel).toBe("model.gguf");
    });

    await act(async () => {
      await result.current.unloadModel();
    });

    expect(mocks.unloadModel).toHaveBeenCalled();
    expect(result.current.loadedModel).toBeNull();
  });
});

import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatModelEntry, SystemRAM } from "../lib/apiTypes";
import { useChatModelsCatalog } from "./useChatModelsCatalog";

const mocks = vi.hoisted(() => ({
  getSystemRAM: vi.fn(),
  getModels: vi.fn(),
  deleteModel: vi.fn(),
}));

vi.mock("../lib/apiClients/chatClient", () => ({
  chatClient: {
    getSystemRAM: mocks.getSystemRAM,
    getModels: mocks.getModels,
    deleteModel: mocks.deleteModel,
  },
}));

function systemRAM(overrides: Partial<SystemRAM> = {}): SystemRAM {
  return {
    total_ram_mb: 32768,
    available_ram_mb: 24000,
    ...overrides,
  };
}

function localModel(overrides: Partial<ChatModelEntry> = {}): ChatModelEntry {
  return {
    filename: "model.gguf",
    size_bytes: 1024,
    status: "available",
    ...overrides,
  };
}

describe("useChatModelsCatalog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getSystemRAM.mockResolvedValue(systemRAM());
    mocks.getModels.mockResolvedValue([localModel()]);
    mocks.deleteModel.mockResolvedValue({ status: "ok" });
  });

  it("loads system RAM and local chat models", async () => {
    const { result } = renderHook(() => useChatModelsCatalog());

    await waitFor(() => {
      expect(result.current.systemRAM?.total_ram_mb).toBe(32768);
      expect(result.current.localModels).toHaveLength(1);
    });
  });

  it("refreshes local models after delete", async () => {
    mocks.getModels
      .mockResolvedValueOnce([localModel({ filename: "old.gguf" })])
      .mockResolvedValueOnce([localModel({ filename: "new.gguf" })]);
    const { result } = renderHook(() => useChatModelsCatalog());

    await waitFor(() => {
      expect(result.current.localModels[0]?.filename).toBe("old.gguf");
    });

    await act(async () => {
      await result.current.deleteLocalModel("old.gguf");
    });

    expect(mocks.deleteModel).toHaveBeenCalledWith("old.gguf");
    expect(result.current.localModels[0]?.filename).toBe("new.gguf");
  });
});

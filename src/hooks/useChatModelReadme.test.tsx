import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useChatModelReadme } from "./useChatModelReadme";

const mocks = vi.hoisted(() => ({
  getModelReadme: vi.fn(),
}));

vi.mock("../lib/apiClients/modelClient", () => ({
  modelClient: {
    getModelReadme: mocks.getModelReadme,
  },
}));

describe("useChatModelReadme", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getModelReadme.mockResolvedValue({
      readme: "# Chat Model",
      source: "huggingface",
      cached: true,
    });
  });

  it("loads chat model README content from HuggingFace", async () => {
    const { result } = renderHook(() => useChatModelReadme("org/chat-model"));

    await waitFor(() => {
      expect(result.current).toBe("# Chat Model");
    });

    expect(mocks.getModelReadme).toHaveBeenCalledWith("org/chat-model", "huggingface");
  });

  it("skips loading without a model id", () => {
    const { result } = renderHook(() => useChatModelReadme(""));

    expect(result.current).toBeNull();
    expect(mocks.getModelReadme).not.toHaveBeenCalled();
  });
});

import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatDiscoverModel } from "../lib/apiTypes";
import {
  CHAT_MODEL_DISCOVER_DEBOUNCE_MS,
  useChatModelDiscovery,
} from "./useChatModelDiscovery";

const mocks = vi.hoisted(() => ({
  discover: vi.fn(),
}));

vi.mock("../lib/apiClients/chatClient", () => ({
  chatClient: {
    discover: mocks.discover,
  },
}));

function model(overrides: Partial<ChatDiscoverModel> = {}): ChatDiscoverModel {
  return {
    id: "org/model",
    author: "org",
    downloads: 0,
    likes: 0,
    tags: [],
    last_modified: null,
    pipeline_tag: null,
    ...overrides,
  };
}

describe("useChatModelDiscovery", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.discover.mockResolvedValue([model()]);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("loads initial discover results immediately", async () => {
    const { result } = renderHook(() => useChatModelDiscovery(""));

    await waitFor(() => {
      expect(result.current.models).toHaveLength(1);
      expect(result.current.loading).toBe(false);
    });
    expect(mocks.discover).toHaveBeenCalledWith(undefined);
  });

  it("debounces searched discover requests", async () => {
    vi.useFakeTimers();
    renderHook(() => useChatModelDiscovery("llama"));

    expect(mocks.discover).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(CHAT_MODEL_DISCOVER_DEBOUNCE_MS);
    });

    expect(mocks.discover).toHaveBeenCalledWith("llama");
  });

  it("exposes retry after failures", async () => {
    mocks.discover.mockRejectedValueOnce(new Error("network"));
    const { result } = renderHook(() => useChatModelDiscovery(""));

    await waitFor(() => {
      expect(result.current.error).toContain("HuggingFace search failed");
    });

    mocks.discover.mockResolvedValueOnce([model({ id: "retry" })]);
    await act(async () => {
      await result.current.retry();
    });

    expect(result.current.error).toBeNull();
    expect(result.current.models?.[0]?.id).toBe("retry");
  });
});

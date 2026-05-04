import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useChatDownloadActions } from "./useChatDownloadActions";

const mocks = vi.hoisted(() => ({
  pauseDownload: vi.fn(),
  cancelDownload: vi.fn(),
}));

vi.mock("../lib/apiClients/chatClient", () => ({
  chatClient: {
    pauseDownload: mocks.pauseDownload,
    cancelDownload: mocks.cancelDownload,
  },
}));

describe("useChatDownloadActions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.pauseDownload.mockResolvedValue({ status: "ok" });
    mocks.cancelDownload.mockResolvedValue({ status: "ok" });
  });

  it("tracks pause action state", async () => {
    const { result } = renderHook(() => useChatDownloadActions("download-1"));

    await act(async () => {
      await result.current.pauseDownload();
    });

    expect(result.current.action).toBe("pausing");
    expect(mocks.pauseDownload).toHaveBeenCalledWith("download-1");
  });

  it("clears action state when cancel fails", async () => {
    mocks.cancelDownload.mockRejectedValue(new Error("failed"));
    const { result } = renderHook(() => useChatDownloadActions("download-1"));

    await act(async () => {
      await result.current.cancelDownload();
    });

    expect(result.current.action).toBeNull();
  });
});

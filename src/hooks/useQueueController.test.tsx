import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useQueueController } from "./useQueueController";

const mocks = vi.hoisted(() => ({
  jobQueue: {
    jobs: [],
    activeJobs: [{ id: "image-job" }],
    runningJob: null,
    connected: true,
    submitJob: vi.fn(),
    cancelJob: vi.fn(),
    lastCompleted: null,
    lastFailed: null,
  },
  downloads: {
    tasks: [
      { model_id: "chat-download", status: "downloading" },
      { model_id: "finished-download", status: "completed" },
    ],
  },
}));

vi.mock("./useJobQueue", () => ({
  useJobQueue: () => mocks.jobQueue,
}));

vi.mock("./useDownloads", () => ({
  useDownloads: () => mocks.downloads,
  isActiveDownload: (task: { status: string }) => task.status === "downloading" || task.status === "queued",
  isActiveGgufDownload: (task: { status: string }) => task.status === "downloading",
}));

describe("useQueueController", () => {
  it("combines image jobs and active downloads for queue count", () => {
    const { result } = renderHook(() => useQueueController());

    expect(result.current.queueCount).toBe(2);
    expect(result.current.activeJobs).toEqual([{ id: "image-job" }]);
    expect(result.current.connected).toBe(true);
  });

  it("owns queue panel visibility", () => {
    const { result } = renderHook(() => useQueueController());

    expect(result.current.queueOpen).toBe(false);

    act(() => {
      result.current.toggleQueue();
    });

    expect(result.current.queueOpen).toBe(true);

    act(() => {
      result.current.closeQueue();
    });

    expect(result.current.queueOpen).toBe(false);
  });
});

import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useBackendStatus } from "./useBackend";

const mocks = vi.hoisted(() => ({
  health: vi.fn(),
}));

vi.mock("../lib/apiClients/systemClient", () => ({
  systemClient: {
    health: mocks.health,
  },
}));

type BackendStatusWithError = ReturnType<typeof useBackendStatus> & {
  error: string | null;
};

describe("useBackendStatus", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.health.mockRejectedValue(new TypeError("fetch failed"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("surfaces a startup error when backend health never responds", async () => {
    vi.useFakeTimers();
    const { result } = renderHook(
      () => useBackendStatus() as BackendStatusWithError,
    );

    expect(result.current.connected).toBe(false);
    expect(result.current.checking).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(16_000);
    });

    expect(result.current.connected).toBe(false);
    expect(result.current.checking).toBe(false);
    expect(result.current.error).toContain("Backend did not start");
  });
});

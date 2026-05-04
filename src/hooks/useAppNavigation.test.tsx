import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { preferenceKeys } from "../lib/preferences";
import { useAppNavigation } from "./useAppNavigation";

describe("useAppNavigation", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("persists sidebar expansion", () => {
    const { result } = renderHook(() => useAppNavigation());

    expect(result.current.sidebarExpanded).toBe(false);

    act(() => {
      result.current.toggleSidebar();
    });

    expect(result.current.sidebarExpanded).toBe(true);
    expect(localStorage.getItem(preferenceKeys.sidebarExpanded)).toBe("true");
  });

  it("passes transient section params for one render cycle", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useAppNavigation());

    act(() => {
      result.current.navigate("chat", { loadModel: "model.gguf" });
    });

    expect(result.current.activeSection).toBe("chat");
    expect(result.current.sectionParams).toEqual({ loadModel: "model.gguf" });

    act(() => {
      vi.runOnlyPendingTimers();
    });

    expect(result.current.sectionParams).toEqual({});
  });

  it("handles keyboard shortcuts", () => {
    const { result } = renderHook(() => useAppNavigation());

    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "5", metaKey: true }));
    });

    expect(result.current.activeSection).toBe("chat");

    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "m", ctrlKey: true }));
    });

    expect(result.current.activeSection).toBe("models");
  });
});

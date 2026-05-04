import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useToasts } from "./useToasts";

describe("useToasts", () => {
  it("adds and dismisses toasts with stable unique ids", () => {
    const { result } = renderHook(() => useToasts());

    act(() => {
      result.current.addToast({
        type: "info",
        title: "Queued",
        message: "First",
      });
      result.current.addToast({
        type: "success",
        title: "Saved",
        message: "Second",
      });
    });

    expect(result.current.toasts.map((toast) => toast.id)).toEqual(["t1", "t2"]);

    act(() => {
      result.current.dismissToast("t1");
    });

    expect(result.current.toasts).toHaveLength(1);
    expect(result.current.toasts[0].title).toBe("Saved");
  });
});

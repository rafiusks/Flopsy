import { describe, expect, it } from "vitest";
import type { ChatDiscoverModel } from "./apiTypes";
import {
  chatModelCapabilityTags,
  chatModelCompatibilityDot,
  extractChatModelParamsB,
  filterAndSortChatModels,
} from "./chatModelDiscovery";

function model(overrides: Partial<ChatDiscoverModel>): ChatDiscoverModel {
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

describe("chat model discovery helpers", () => {
  it("extracts parameter counts from tags", () => {
    expect(extractChatModelParamsB(["llama", "7B"])).toBe(7);
    expect(extractChatModelParamsB(["2.7b", "text-generation"])).toBe(2.7);
    expect(extractChatModelParamsB(["unknown"])).toBeNull();
  });

  it("maps capability tags for display", () => {
    expect(chatModelCapabilityTags(["conversational", "image-text-to-text"])).toEqual([
      { key: "conversational", label: "Chat", color: "blue" },
      { key: "image-text-to-text", label: "Vision", color: "purple" },
    ]);
  });

  it("computes compatibility dot colors from system RAM", () => {
    const systemRAM = { total_ram_mb: 16384, available_ram_mb: 12000 };

    expect(chatModelCompatibilityDot(3, systemRAM)).toBe("var(--green)");
    expect(chatModelCompatibilityDot(30, systemRAM)).toBe("var(--red)");
    expect(chatModelCompatibilityDot(null, systemRAM)).toBe("var(--text-muted)");
  });

  it("filters by size bucket and sorts by downloads", () => {
    const result = filterAndSortChatModels(
      [
        model({ id: "large", tags: ["13B"], downloads: 10 }),
        model({ id: "small", tags: ["3B"], downloads: 100 }),
        model({ id: "small-2", tags: ["2B"], downloads: 50 }),
      ],
      "small",
      "downloads",
    );

    expect(result.map((entry) => entry.id)).toEqual(["small", "small-2"]);
  });
});

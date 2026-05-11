import { describe, expect, it } from "vitest";
import type { RemoteModelInfo } from "./apiTypes";
import {
  searchSortForDiscoverSort,
  sortDiscoverModels,
} from "./modelDiscovery";

function model(overrides: Partial<RemoteModelInfo> = {}): RemoteModelInfo {
  return {
    id: "org/model",
    name: "Model",
    description: "",
    source: "huggingface",
    author: "org",
    likes: 0,
    downloads: 0,
    tags: [],
    min_vram_mb: 0,
    recommended_vram_mb: 0,
    default_width: 1024,
    default_height: 1024,
    default_steps: 25,
    size_mb: 0,
    is_local: false,
    is_featured: false,
    featured_badge: "",
    preview_url: "",
    download_url: "",
    compatibility: "unknown",
    arch: "sdxl",
    fast_gen: false,
    default_guidance_scale: 6,
    min_steps: 1,
    max_steps: 150,
    license: null,
    trigger_words: [],
    model_type: "checkpoint",
    format: null,
    base_model: null,
    ...overrides,
  };
}

describe("model discovery helpers", () => {
  it("keeps source order for trending because the backend supplies trending order", () => {
    const models = [
      model({ id: "trending/first", likes: 1, downloads: 10 }),
      model({ id: "trending/second", likes: 99, downloads: 1 }),
    ];

    expect(sortDiscoverModels(models, "trending").map((item) => item.id)).toEqual([
      "trending/first",
      "trending/second",
    ]);
  });

  it("sorts by existing local metrics for non-trending modes", () => {
    const models = [
      model({ id: "smaller", likes: 1, downloads: 10, size_mb: 100 }),
      model({ id: "larger", likes: 99, downloads: 1, size_mb: 900 }),
    ];

    expect(sortDiscoverModels(models, "popular").map((item) => item.id)).toEqual(["larger", "smaller"]);
    expect(sortDiscoverModels(models, "downloads").map((item) => item.id)).toEqual(["smaller", "larger"]);
    expect(sortDiscoverModels(models, "size_asc").map((item) => item.id)).toEqual(["smaller", "larger"]);
    expect(sortDiscoverModels(models, "size_desc").map((item) => item.id)).toEqual(["larger", "smaller"]);
  });

  it("maps discover sort modes to Hugging Face search sort values", () => {
    expect(searchSortForDiscoverSort("trending")).toBe("trending");
    expect(searchSortForDiscoverSort("popular")).toBe("likes");
    expect(searchSortForDiscoverSort("downloads")).toBe("downloads");
    expect(searchSortForDiscoverSort("size_asc")).toBe("trending");
  });
});

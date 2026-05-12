import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { RemoteModelInfo } from "../lib/apiTypes";
import ModelCardMetadata from "./ModelCardMetadata";

function remote(overrides: Partial<RemoteModelInfo> = {}): RemoteModelInfo {
  return {
    id: "SeeSee21/Z-Anime",
    name: "Z Anime",
    description: "",
    source: "huggingface",
    author: "SeeSee21",
    likes: 304,
    downloads: 9477,
    tags: ["z-image", "anime", "gguf"],
    min_vram_mb: 0,
    recommended_vram_mb: 0,
    default_width: 1024,
    default_height: 1024,
    default_steps: 28,
    size_mb: 0,
    is_local: false,
    is_featured: false,
    featured_badge: "",
    preview_url: "",
    download_url: "",
    compatibility: "unknown",
    arch: "z-image",
    fast_gen: false,
    default_guidance_scale: 4,
    min_steps: 1,
    max_steps: 60,
    license: "apache-2.0",
    trigger_words: [],
    model_type: "checkpoint",
    format: "multiple",
    base_model: "Tongyi-MAI/Z-Image",
    ...overrides,
  };
}

describe("ModelCardMetadata", () => {
  it("shows remote model stats and tags on the detail page", () => {
    render(<ModelCardMetadata remote={remote()} />);

    expect(screen.getByText("Z-Image")).toBeTruthy();
    expect(screen.getByText("Multiple formats")).toBeTruthy();
    expect(screen.getByText("apache-2.0")).toBeTruthy();
    expect(screen.getByText("Tongyi-MAI/Z-Image")).toBeTruthy();
    expect(screen.getByText("9.5K")).toBeTruthy();
    expect(screen.getByText("304")).toBeTruthy();
    expect(screen.getByText("anime")).toBeTruthy();
  });
});

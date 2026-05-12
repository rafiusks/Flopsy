import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DownloadVariant, RemoteModelInfo } from "../lib/apiTypes";
import ModelCardActionPanel from "./ModelCardActionPanel";

const mocks = vi.hoisted(() => ({
  getDownloadVariants: vi.fn(),
  startModelDownload: vi.fn(),
  cancelModelDownload: vi.fn(),
}));

vi.mock("../hooks/useModelCatalog", () => ({
  useModelCatalog: () => ({
    downloadTasks: [],
    getDownloadVariants: mocks.getDownloadVariants,
    startModelDownload: mocks.startModelDownload,
    cancelModelDownload: mocks.cancelModelDownload,
  }),
}));

function remote(overrides: Partial<RemoteModelInfo> = {}): RemoteModelInfo {
  return {
    id: "SeeSee21/Z-Anime",
    name: "Z Anime",
    description: "",
    source: "huggingface",
    author: "SeeSee21",
    likes: 305,
    downloads: 9477,
    tags: [],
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

function variant(overrides: Partial<DownloadVariant> = {}): DownloadVariant {
  return {
    key: "diffusers",
    precision: "mixed",
    format: "diffusers",
    total_size_mb: 16642,
    file_count: 17,
    label: "Diffusers pipeline — recommended for Flopsy",
    is_recommended: true,
    compatibility: "recommended",
    ...overrides,
  };
}

describe("ModelCardActionPanel", () => {
  it("renders a clear single-variant download summary", async () => {
    mocks.getDownloadVariants.mockResolvedValue([variant()]);

    render(
      <ModelCardActionPanel
        remote={remote()}
        local={null}
        onLoad={() => {}}
        onDelete={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Full Z-Image Diffusers pipeline")).toBeTruthy();
    });

    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText("16.3 GB · 17 files · /diffusers")).toBeTruthy();
    expect(screen.getByText("Includes transformer, text encoder, tokenizer, scheduler, and VAE.")).toBeTruthy();
    expect(screen.getByText("Not the GGUF Q4/Q8 files shown on Hugging Face.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download 16.3 GB" })).toBeTruthy();
  });
});

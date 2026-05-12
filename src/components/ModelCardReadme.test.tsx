import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import ModelCardReadme from "./ModelCardReadme";

describe("ModelCardReadme", () => {
  it("renders GitHub-flavored markdown tables", () => {
    render(
      <ModelCardReadme
        markdown={"| Variant | Size |\n|---|---|\n| FP8 | 6GB |"}
        modelId="SeeSee21/Z-Anime"
        source="huggingface"
      />,
    );

    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.getByText("FP8")).toBeTruthy();
  });

  it("renders safe Hugging Face HTML images with relative URLs resolved", () => {
    render(
      <ModelCardReadme
        markdown={'<img src="images/cover.png" alt="Z-Anime cover" />'}
        modelId="SeeSee21/Z-Anime"
        source="huggingface"
      />,
    );

    expect(screen.getByAltText("Z-Anime cover").getAttribute("src")).toBe(
      "https://huggingface.co/SeeSee21/Z-Anime/resolve/main/images/cover.png",
    );
  });
});

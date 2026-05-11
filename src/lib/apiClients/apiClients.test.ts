import { afterEach, beforeEach, describe, expect, expectTypeOf, it, vi } from "vitest";
import { chatClient } from "./chatClient";
import { galleryClient } from "./galleryClient";
import { libraryClient } from "./libraryClient";
import { modelClient } from "./modelClient";
import { queueClient } from "./queueClient";
import type { LibraryFileInput, LibraryFileOutput } from "../apiTypes";

const okJson = (body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
    status: 200,
  }));

describe("domain API clients", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockImplementation(() => okJson({}));
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("submits queue jobs through the queue endpoint", async () => {
    fetchMock.mockImplementationOnce(() => okJson({ job_id: "j1", status: "queued", position: 0 }));

    const result = await queueClient.submitJob("generate", { prompt: "test" }, 4);

    expect(result).toEqual({ job_id: "j1", status: "queued", position: 0 });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:18423/api/queue/submit",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ type: "generate", params: { prompt: "test" }, priority: 4 }),
      }),
    );
  });

  it("builds gallery image URLs without a network request", () => {
    expect(galleryClient.getGalleryImageUrl("entry 1")).toBe(
      "http://127.0.0.1:18423/api/gallery/entry%201/image",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("renames library variables with cascade payloads", async () => {
    fetchMock.mockImplementationOnce(() => okJson({
      variable_id: "v1",
      old_name: "old",
      new_name: "new",
      updated_prompt_ids: [],
    }));

    await libraryClient.variables.rename("v1", "new", false);

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:18423/api/library/variables/v1/rename",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ new_name: "new", cascade: false }),
      }),
    );
  });

  it("keeps library import and export payload types split", () => {
    type LibraryImportArgs = Parameters<typeof libraryClient.import>;
    type LibraryExportResult = Awaited<ReturnType<typeof libraryClient.export>>;

    expectTypeOf<LibraryImportArgs>().toEqualTypeOf<
      [mode: "replace" | "merge", data: LibraryFileInput]
    >();
    expectTypeOf<LibraryExportResult>().toEqualTypeOf<LibraryFileOutput>();
  });

  it("encodes chat discover queries", async () => {
    fetchMock.mockImplementationOnce(() => okJson([]));

    await chatClient.discover("llama 3");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:18423/api/chat/discover?q=llama%203",
      expect.objectContaining({ headers: expect.any(Object) }),
    );
  });

  it("encodes Hugging Face discovery sort for model search", async () => {
    fetchMock.mockImplementationOnce(() => okJson([]));

    await modelClient.searchHuggingFace("sdxl cat", 30, "trending");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:18423/api/sources/search/hf?q=sdxl%20cat&limit=30&sort=trending",
      expect.objectContaining({ headers: expect.any(Object) }),
    );
  });
});

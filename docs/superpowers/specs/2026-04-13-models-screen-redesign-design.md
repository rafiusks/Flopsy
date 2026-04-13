# Models Screen Redesign

**Date:** 2026-04-13
**Status:** Design — pending implementation
**Replaces:** `src/components/ModelBrowser.tsx`

## Problem

The current Models screen has three distinct UX problems:

1. **No way to see what's installed.** Local models only surface via a small "● Local" badge when they happen to appear in Featured or in a search result. Users with several installed models can't get a clear picture of their library or quickly load a specific one.
2. **Discoverability is fragmented.** Featured (curated) and Search (HF/Civitai) are walled off as separate tabs. There's no architecture filter, no sort, no way to browse "all the SDXL models" or "everything compatible with my hardware". The Civitai source is hidden behind a sub-toggle inside the Search tab.
3. **Detail panel is shallow.** Single hero image, short description, basic specs. No README, no example image gallery, no trigger words, no license. Users have to leave Flopsy and check HuggingFace to actually evaluate a model.

## Goals

- Installed models become a first-class destination, not a side effect.
- Discovery is one unified browsing surface with faceted filters.
- The model card is rich enough that users don't need to leave Flopsy to evaluate a model.
- Layout matches the existing Gallery pattern (grid → page-takeover detail) for consistency and code reuse.

## Non-goals

- Style filtering (Photoreal/Anime/Illustration) — deferred to a follow-up; tag inference is unreliable enough to erode trust in the whole filter bar.
- Bulk select / bulk delete in the Library — deferred until users actually feel the pain.
- Per-file storage drill-down — deferred for the same reason.
- Curated editorial rails ("Best for your hardware", "New arrivals") — Flopsy has no editorial pipeline and the maintenance overhead isn't worth it.
- Frontend unit tests — Flopsy has no frontend test harness; not introducing one.
- Any change to the Onboarding flow.

## Architecture

A new top-level component `ModelsScreen` replaces `ModelBrowser`. It lives in the same `app__section` slot in `App.tsx`. The IconRail entry stays as a single "Models" icon — no split into separate top-level destinations.

`ModelsScreen` owns its own state machine:

```
view: "library-grid" | "discover-grid" | "model-card"
tab: "library" | "discover"
selectedModelId: string | null
```

The active tab persists in `localStorage` under `flopsy:models-tab`. Filter state for Discover persists under `flopsy:discover-filters`. Scroll position in each grid is preserved when returning from the Model Card, using the same `selectedId` swap pattern that `Gallery` already uses (`MasonryGrid` ↔ `GalleryDetail`).

```
┌─ ModelsScreen ──────────────────────────────────────┐
│  ┌───────────┬─────────────┐                        │
│  │ My Library│  Discover   │   ← top tab pair       │
│  └───────────┴─────────────┘                        │
│                                                     │
│  [Library Grid]   ←→   [Model Card]                 │
│  [Discover Grid]  ←→   [Model Card]                 │
│       ↑                       ↑                     │
│  default landing       page takeover on click       │
└─────────────────────────────────────────────────────┘
```

The Model Card is a single shared component used by both tabs. Conditional sections render based on `is_local`: the storage/delete block only appears for local models, the download/variant picker only appears for non-local models. A "Back to Library" / "Back to Discover" label tells the user where they're returning to. Pressing `Escape` anywhere inside the Model Card returns to the grid, matching Gallery detail's keyboard behavior. When the card opens, focus lands on the Back button so keyboard users can immediately dismiss it; when the card closes, focus is restored to the grid card that was clicked — tracked via the same `selectedId` swap pattern `Gallery` already uses.

## Components

New components, all under `src/components/`:

- **`ModelsScreen.tsx`** — top-level container, owns view state, tab state, selected-model state. Renders one of three child views.
- **`LibraryGrid.tsx`** — installed-models view. Header strip, currently-loaded strip, grouped grid by architecture.
- **`LibraryCard.tsx`** — single card in the Library Grid. Hero image, name, arch badge, size, last-used timestamp (relative format: "3d", "2w", "Never" — consistent with Gallery's date display), loaded indicator.
- **`DiscoverGrid.tsx`** — browseable models view. Filter sidebar, search bar, sort dropdown, results grid.
- **`DiscoverCard.tsx`** — single card in the Discover Grid. Hero image, name, arch badge, source badge, author, size, compatibility dot, local indicator, download progress overlay. The compatibility dot is green / yellow / red based on the model's `size_mb` versus the detected VRAM in the current hardware profile, reusing the existing `compatibilityColor` helper from `src/lib/formatting.ts`.
- **`ModelCard.tsx`** — page-takeover detail view. Two-column scrollable layout with sticky action panel.
- **`ModelCardActionPanel.tsx`** — the right-side sticky action area. Three exclusive states: not-downloaded, downloading, local.
- **`ModelCardGallery.tsx`** — example image carousel with keyboard navigation.
- **`ModelCardMetadata.tsx`** — structured metadata block that renders above the README: license, trigger words, base model, model type, format. Populated from the existing search/sources payload — no new endpoint.

`src/components/ModelBrowser.tsx` is deleted, not kept as a fallback. `App.tsx` swaps `<ModelBrowser>` for `<ModelsScreen>` in the `activeSection === "models"` branch.

## Data Flow

### Library Grid

On mount, fetches `GET /api/models/local` (extended response — see Backend section). The response includes `last_used_at`, `arch`, `model_type`, `format`, `is_loaded`, and the existing `id`/`path`/`size_mb` fields. The component groups by `arch` and renders a compact "Currently loaded" strip whenever any model has `is_loaded: true`. Within each arch group, the default sort is `last_used_at DESC` (most recently used first; never-used models fall to the bottom), which doubles as the tiebreaker when a model is loaded but hasn't been used recently — it just sorts to the top of its group instead of requiring a separate strip behavior. Card thumbnails use native `loading="lazy"` so groups with many entries don't force every image to load on mount. Virtualization is intentionally deferred for v1; users with >200 local models are rare enough that we'll address it only when the pain shows up. Keyboard shortcut: `[` and `]` flip between the Library and Discover tabs — the handler is scoped to `ModelsScreen` and ignores keystrokes when a text input, textarea, or contenteditable element has focus, so typing `]` inside a search bar or prompt field never triggers a tab switch.

The header "Storage breakdown" popover triggers `GET /api/downloads/disk` (existing endpoint) for the totals, and uses the per-model sums from `getLocalModels` for the per-arch breakdown.

Sort is purely client-side: the response is held in state and re-sorted on dropdown change.

Loading a model from a Library Card uses the existing `onSelect` flow (`remoteToModelInfo` → `setSelectedModel` → close Models screen → switch to Generate). The backend's `/api/model/load` route handler is extended to write `last_used_at` to `~/.flopsy/library_state.json` as a side effect after a successful load — the touch happens at the route layer, not inside `engine.load_model`, so engine logic stays testable without filesystem state.

### Discover Grid

On mount, fetches `GET /api/sources/discover` (new endpoint — see Backend section). This returns a single merged list of Featured + popular HuggingFace + popular Civitai models, deduplicated and tagged with their source.

Filter changes (Source, Architecture, Compatibility) apply client-side to the merged list. Sort changes also apply client-side. Each filter facet shows a live result count in parentheses (e.g. "SDXL (14)", "FLUX (6)") computed from the current merged list with other facets already applied, so users don't blind-click into an empty grid. Facet counts are computed in a single `useMemo([merged, activeFilters])` pass that builds all category counts in one traversal — not per-facet, which would be O(categories × results).

Search input (debounced 400ms) takes a different path: when the query is non-empty, the component bypasses the merged list and calls `searchHuggingFace` and/or `searchCivitai` based on enabled sources, plus filters Featured client-side. When the query is cleared, it returns to the merged list view.

Download status polling is gated: the 2s `getDownloads` poll only runs when (a) Discover is the active tab with visible cards in a downloading state, or (b) at least one download is in flight for any tab (e.g. a download kicked off inside a ModelCard opened from Library). When the Tauri window is backgrounded (`document.hidden`), the poll pauses and resumes on visibility change. This avoids a permanent 2s polling loop on an otherwise idle Library tab.

### Model Card

On open, the Model Card fetches:

1. `GET /api/models/readme?model_id=...&source=...` (new) — populates the README section.
2. `GET /api/models/examples?model_id=...&source=...` (new) — populates the gallery carousel.
3. For non-local models: `GET /api/sources/variants?model_id=...` (existing) — populates the variant picker.
4. For local models: `GET /api/models/local/usage?model_id=...` (existing) — populates the storage block.

All four are fired in parallel through a single `AbortController`, whose signal is passed to every fetch call. The effect's cleanup function calls `controller.abort()`, so closing the card or navigating away while fetches are in flight cancels the requests and prevents late-arriving responses from being applied to an unmounted component. Each section renders independently as its data arrives. Failures hide their respective section silently — README and examples are nice-to-haves, not blocking.

The structured metadata block (`ModelCardMetadata`) does NOT require a new fetch. It reads from the `RemoteModelInfo` / `LocalModelInfo` the parent already has in hand, rendering: model type, base architecture, format, license, trigger words, author, and source. `RemoteModelInfo` is extended (see Backend section) so search/discover already return these fields — the metadata block is always visible immediately when the card opens, even before README and examples resolve. A "Copy repo id" button sits next to the model title.

Trigger words render as a row of chips. Each chip copies its word to the clipboard on click (with a transient "Copied!" affordance), matching how Civitai itself presents them — for LoRA cards this is the single highest-signal interaction on the page. A "Copy all" button next to the chip row copies the comma-joined set in one action.

The action panel reuses the existing download/cancel/load/delete logic from `ModelBrowser` more or less as-is — that part of the current code works, it just lives in a cramped space.

The action panel uses `position: sticky; top: var(--model-card-top-offset); max-height: calc(100vh - var(--model-card-top-offset) - var(--model-card-bottom-gutter)); overflow-y: auto;` so the panel can scroll independently when its own content exceeds the viewport height (long variant lists, crowded storage blocks). Without the explicit max-height, sticky breaks the moment the right column grows taller than the left.

## Backend Additions

All additions are pure extensions — no breaking changes to existing endpoints. Old frontend code would continue to work if the redesign were rolled back.

### Extended endpoints

**`GET /api/models/local`** — extend response to include per-model fields:
```python
class LocalModelInfo(BaseModel):
    id: str
    path: str
    size_mb: int
    arch: str            # NEW: "sd15", "sd21", "sdxl", "pony", "illustrious", "noob", "sd3", "flux", "z-image", "other"
    model_type: str      # NEW: "checkpoint" | "lora" | "vae" | "controlnet" | "other"
    format: str | None   # NEW: free-form hint string ("fp16", "fp8", "bf16", "gguf-q4_0", "nf4", "single-file", ...); new quant formats appear monthly in this space, so this is not a closed enum
    is_loaded: bool      # NEW: matches engine.current_model_id
    last_used_at: float | None  # NEW: unix timestamp from library_state.json
```

The `arch` field is derived by reading `model_index.json` and inferring from the pipeline class (the same logic engine.py already uses for dispatch) combined with Civitai's `baseModel` string when available. The expanded enum (`sd15`, `sd21`, `sdxl`, `pony`, `illustrious`, `noob`, `sd3`, `flux`, `z-image`, `other`) matters because Pony, Illustrious, and NoobAI are all SDXL-derivatives with distinct trigger-word conventions and LoRA compatibility — merging them into plain "sdxl" would break LoRA base-model matching. The NoobAI split is particularly important because NoobAI v-pred uses a different sampling prediction than Illustrious (epsilon), so even LoRAs in the same family aren't interchangeable. Z-Image is kept flat for v1; if Z-Image LoRAs become common and turbo-vs-base compatibility starts biting users, a follow-up will split it into `z-image-base` / `z-image-turbo`. Unknown values fall into `other`. `model_type` is derived by file layout: a `model_index.json` → `checkpoint`; a single `.safetensors` with a `lora` key set or no pipeline dir → `lora`; lone VAE/ControlNet folders → their respective types; unknown → `other`. `format` is inferred from the weight files actually present on disk (fp16 variant filename, presence of `.gguf` / quantization marker in the file name). The `is_loaded` field comes from comparing the model id to `engine.current_model_id`. The `last_used_at` field is read from `~/.flopsy/library_state.json` on each request (cheap — small JSON file).

**`RemoteModelInfo`** — the existing Pydantic model used by search/discover/Featured is extended with fields the Model Card metadata block needs without paying an extra round-trip:
```python
class RemoteModelInfo(BaseModel):
    # ... existing fields ...
    license: str | None          # NEW: SPDX id or free-text from source
    trigger_words: list[str]     # NEW: Civitai `trainedWords`, or [] for HF
    model_type: str              # NEW: same taxonomy as LocalModelInfo.model_type
    format: str | None           # NEW: inferred from variant filename when available
    base_model: str | None       # NEW: for LoRAs/VAEs — the checkpoint they target
```
These are populated inside each source's existing `search()` / `list_popular()` conversion path. `HuggingFaceSource` reads license from `model_info.card_data.license`; trigger words remain empty (HF doesn't standardize them). `CivitaiSource` maps `trainedWords` → `trigger_words`, `baseModel` → `base_model`, `modelVersions[].files[].metadata.fp` → `format`. Featured entries hard-code these in the registry.

### New endpoints

**`GET /api/sources/discover`** — returns a single merged + deduplicated list of Featured + popular HF + popular Civitai models.

```python
class DiscoverResponse(BaseModel):
    models: list[RemoteModelInfo]
    sources_status: dict[str, str]  # {"huggingface": "ok", "civitai": "error: ..."}
```

Implementation:
- Calls the existing Featured registry, `HuggingFaceSource.list_popular(limit=30)` (new helper), and `CivitaiSource.list_popular(limit=30)` (new helper) in parallel.
- HF `list_popular` uses `sort="trendingScore"` (not all-time downloads — that list is dominated by fossilized SD1.5-era repos). Single-file `.safetensors` checkpoints are kept, not filtered out, because they're the majority of what SD/SDXL users download; they're flagged in `RemoteModelInfo.format` so the Model Card can render "Single-file checkpoint" and the download path uses the existing `single_file=True` loader.
- Civitai `list_popular` passes `nsfw=false` to match Flopsy's existing family-safe default, and uses Civitai's `sort=Highest Rated` / trending period to avoid returning stale all-time favorites.
- Dedupes by repo id. Merge order in the final list: Featured first, then Civitai popular, then HF popular — Civitai's popular feed tracks what actual image-gen users are downloading right now, HF's is noisier.
- Featured entries may carry an optional `deprecated_if_trending: list[str]` field in the registry. If any repo id in that list appears in the current trending results from HF or Civitai, the Featured entry is suppressed from Discover for that request. This gives the registry a passive staleness valve — a Featured FLUX.1-schnell entry can auto-hide itself once FLUX.2 is trending — without adding a full editorial pipeline.
- Caches the merged result in memory for 1 hour TTL. The cache key is `()` (no arguments) because every filter and sort in the current design runs client-side on the full merged list. Any future backend-side filter or pagination MUST include its arguments in the cache key or the cache will silently return wrong results.
- Partial failure: if HF or Civitai fails, that source is omitted from the result and reported in `sources_status` so the frontend can show a small inline warning.

**`GET /api/models/readme?model_id=<id>&source=<src>`** — fetches README from the source.

```python
class ReadmeResponse(BaseModel):
    readme: str | None  # raw markdown, None if not available
    source: str         # which source it came from
    cached: bool        # whether this came from local cache
```

Implementation:
- For HuggingFace: `HfApi.model_info(model_id).card_data` plus a follow-up fetch to `https://huggingface.co/{id}/raw/main/README.md` if the card_data is too thin.
- For Civitai: the description field from the model API (already markdown-flavored).
- Cache to `~/.flopsy/cache/readmes/<safe_id>.md` with a sidecar `<safe_id>.meta.json` recording source and fetch time. Cache TTL: 7 days, mtime-based.
- On any fetch error, return `{readme: null}` — the frontend hides the section.

**`GET /api/models/examples?model_id=<id>&source=<src>`** — fetches example image URLs (not images themselves).

```python
class ExamplesResponse(BaseModel):
    images: list[ExampleImage]

class ExampleImage(BaseModel):
    url: str
    thumbnail_url: str | None
```

Implementation:
- For HuggingFace: pull `model_info(model_id).siblings`, filter to image extensions, construct full URLs (`https://huggingface.co/{id}/resolve/main/{filename}`). Limit to 6 images.
- For Civitai: example images come back from the existing search API; this endpoint just looks them up via the existing source method.
- Cache the URL list (not the images) to `~/.flopsy/cache/example_urls/<safe_id>.json` with 7-day TTL.
- On error or empty, return `{images: []}` — frontend falls back to single hero placeholder.

### New helper functions

- **`HuggingFaceSource.list_popular(limit: int) -> list[RemoteModelInfo]`** in `sources.py` — calls `list_models(pipeline_tag="text-to-image", sort="trendingScore", limit=limit)` and converts to `RemoteModelInfo`. Same conversion logic as `search()`. Filters out repos that ship no loadable weights at all (dataset-only or text-encoder-only), but does NOT filter out single-file `.safetensors` repos — those are downloaded via the existing `single_file=True` path and are a majority of Civitai-sourced SDXL checkpoints users care about.
- **`CivitaiSource.list_popular(limit: int) -> list[RemoteModelInfo]`** in `sources.py` — calls Civitai's popular models endpoint with `nsfw=false` (plus `nsfwLevel` ceiling to handle the Civitai API bug where a single `nsfw` flag under-filters).
- **`library_state.read_last_used() -> dict[str, float]`** and **`library_state.touch(model_id: str)`** — two functions in a new `backend/flopsy/library_state.py` module. Backed by `~/.flopsy/library_state.json`. Uses the same `atomic_write_json` pattern as `library.py`. Tolerant of missing/corrupt files (treats as empty dict).
- **Touch hook in the `/api/model/load` route handler** — on successful load, the server route (not `engine.load_model` itself) calls `library_state.touch(model_id)`. Keeping the side effect at the route layer means `engine.load_model` stays pure-ish and testable without a filesystem.

### New module

- **`backend/flopsy/library_state.py`** — small module owning `~/.flopsy/library_state.json`. Two functions, atomic writes, schema-tolerant.

## API Client Additions

In `src/lib/api.ts`:

```ts
export interface LocalModelInfo {
  id: string;
  path: string;
  size_mb: number;
  arch: string;
  model_type: "checkpoint" | "lora" | "vae" | "controlnet" | "other";
  format: string | null;
  is_loaded: boolean;
  last_used_at: number | null;
}

// RemoteModelInfo gains (merged into the existing interface):
// license: string | null;
// trigger_words: string[];
// model_type: "checkpoint" | "lora" | "vae" | "controlnet" | "other";
// format: string | null;
// base_model: string | null;

export interface DiscoverResponse {
  models: RemoteModelInfo[];
  sources_status: Record<string, string>;
}

export interface ReadmeResponse {
  readme: string | null;
  source: string;
  cached: boolean;
}

export interface ExampleImage {
  url: string;
  thumbnail_url: string | null;
}

export interface ExamplesResponse {
  images: ExampleImage[];
}
```

New methods on `api`:
```ts
getDiscover: () => Promise<DiscoverResponse>,
getModelReadme: (modelId: string, source: string) => Promise<ReadmeResponse>,
getModelExamples: (modelId: string, source: string) => Promise<ExamplesResponse>,
```

`getLocalModels` return type is updated to `LocalModelInfo[]`.

## Dependencies

Two new frontend dependencies:
- **`react-markdown`** for rendering README content.
- **`rehype-sanitize`** wired in as a rehype plugin with a conservative schema. HuggingFace READMEs frequently embed raw HTML (iframes, `<script>` tags, tracking pixels, remote images). `react-markdown` does not strip HTML by default when `rehypePlugins` is customized, and the Tauri webview has access to the local IPC bridge — unsanitized README HTML is an XSS vector on the Flopsy window itself. The sanitize schema allows: basic block/inline elements, `<img>` (src restricted to https), `<a>` (href restricted to https, opened via `rel="noreferrer noopener" target="_blank"`), and code blocks. Everything else is dropped.

Both libraries are consumed via a thin wrapper component `src/components/ModelCardReadme.tsx` (default export) that owns the `rehypePlugins={[rehypeSanitize]}` configuration. `ModelCard.tsx` imports this wrapper via `React.lazy(() => import("./ModelCardReadme"))` and renders it inside a `<Suspense>` fallback, so the ~60KB min+gzip of `react-markdown` + sanitizer only downloads when a user actually opens a detail view — the Library/Discover grids stay lean. `React.lazy` requires a default export, which is why the wrapper exists rather than lazy-loading the library directly.

### Tauri CSP

Tauri locks the webview CSP at build time to only permit the app's own assets. Sanitized README output will still render `<img src="https://huggingface.co/...">` and the gallery carousel will fetch preview images from HF and Civitai CDNs. Without a CSP adjustment, every one of these requests is blocked and the detail view looks broken.

`src-tauri/tauri.conf.json` `app.security.csp` must be extended to include:

```
img-src 'self' data: https://huggingface.co https://cdn-lfs.huggingface.co https://civitai.com https://image.civitai.com;
connect-src 'self' ipc: http://127.0.0.1:18423 ws://127.0.0.1:18423;
```

No `script-src` changes — all dynamic content runs through `rehype-sanitize` which strips `<script>`, inline event handlers, and iframes.

Add a small CSS scope (`.model-card__readme`) for typography.

No new backend dependencies — `huggingface_hub` already exposes `model_info` and the file/sibling listing.

## Error Handling

| Failure | Behavior |
|---|---|
| Backend unreachable | Reuse existing app-level disconnected screen |
| `getLocalModels` fails | Inline error in Library Grid with Retry button |
| `searchHuggingFace`/`searchCivitai` fails | Inline error in grid with actual message (existing pattern) |
| `getDiscover` fails | Inline error in Discover Grid with Retry button |
| `getDiscover` partial failure (one source down) | Show results from working sources + small warning chip naming the broken source |
| `/api/models/readme` fails or 404 | README section silently hidden |
| `/api/models/examples` returns no images | Single hero placeholder fallback |
| Per-card preview image broken | Replaced with placeholder div (existing pattern) |
| Download fails | Action panel shows error + Retry (existing pattern) |
| Civitai 451 region block (Search) | Inline VPN message (existing pattern) |
| Civitai 451 region block (Discover) | `sources_status.civitai` carries the error, Discover shows the same partial-failure warning chip ("Civitai unavailable in your region") instead of silently dropping Civitai contributions |
| `library_state.json` missing/corrupt | Treat as "never used"; sort still works |

## Edge Cases

- **Zero installed models** — Library Grid shows empty-state CTA pointing to Discover tab.
- **Zero discover results after filters** — Empty state with "Reset filters" button.
- **All sources unchecked** — Last source can't be unchecked; clicking it re-enables Featured.
- **Currently-loaded model deleted** — Block delete with toast: "Eject this model before deleting it."
- **Duplicate in Featured + HF** — Dedupe to Featured entry.
- **Unknown architecture** — Model goes into `Other` group.
- **Model deleted while detail card is open** — On next download poll, action panel switches to download state in place. User isn't kicked back to grid.
- **Download completes while detail card is open** — Action panel re-renders to "Load model" state automatically (existing 2s poll).
- **Narrow window (<1100px)** — Action panel collapses to sticky bottom bar with primary button + variant chip; storage/delete/optimize move inline as a final content section.
- **Civitai-only + Z-Image filter** — Empty state shown normally; no special-case explanation.

## Testing

Backend unit tests in `backend/tests/`:

- **`test_local_models_extended.py`** — `GET /api/models/local` returns the new fields (`arch`, `model_type`, `format`, `is_loaded`, `last_used_at`). `arch` inference from `model_index.json`. `model_type` inference for diffusers-multi-folder vs single-file `.safetensors` vs LoRA. `format` hint for fp16 variants and GGUF files. `is_loaded` matches engine state. `last_used_at` reads from `library_state.json`.
- **`test_remote_model_info_fields.py`** — `RemoteModelInfo` carries `license`, `trigger_words`, `model_type`, `format`, and `base_model` through both the HF and Civitai conversion paths. Civitai `trainedWords` → `trigger_words`. HF `card_data.license` → `license`. Missing fields stay `None` / `[]` without raising.
- **`test_library_state.py`** — `library_state.touch()` writes atomically. `read_last_used()` returns empty dict on missing file. `read_last_used()` returns empty dict on corrupt file (with warning log). Round-trip touch + read.
- **`test_discover_endpoint.py`** — Merged response. Featured wins on dedup. Cache hit within 1 hour. Cache miss after expiry. Partial failure (HF down, Civitai works) returns Civitai results + status. Both sources down returns Featured only + statuses.
- **`test_readme_endpoint.py`** — HF happy path. HF 404 returns `{readme: null}`. Cache hit. Cache expiry. Civitai happy path.
- **`test_examples_endpoint.py`** — HF siblings filtered to images. Limit of 6 enforced. Empty siblings returns `{images: []}`. Cache hit/miss.

Frontend verification via Tauri MCP smoke test (created during implementation):

- **`docs/smoke-tests/models-screen.md`** — script: open Models, default tab is Library, see grouped grid, click a model → Model Card → Back, switch to Discover, see grid, apply Architecture filter, see fewer results, search a known model, click result → Model Card → see README + gallery + sticky actions panel, return to grid, return to Library, currently-loaded strip visible if a model is loaded.

Pre-existing test failure `tests/test_websocket.py::test_websocket_accepts_connection_and_validates` is not addressed by this work.

## Migration

The new `ModelsScreen` replaces `ModelBrowser` in a single change. No feature flag, no parallel implementation. The backend additions are pure extensions — old frontend code would still work if the redesign were rolled back, so the rollback path is just `git revert` on the frontend commit.

The `~/.flopsy/library_state.json` file is created on first model load after the upgrade. Users with a model loaded at upgrade time get a `last_used_at` value the next time they load it. There's no migration script — the empty-dict default is correct.

## Open Questions

None — all major decisions resolved during brainstorming. Style filtering, bulk operations, and editorial rails are explicitly deferred per the Non-goals section.

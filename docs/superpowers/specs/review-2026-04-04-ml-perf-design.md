# Review: 2026-04-04-ml-perf-design.md

**Date:** 2026-04-04
**Artifact:** `docs/superpowers/specs/2026-04-04-ml-perf-design.md` — consolidated build spec for dual-backend inference engine + model browser UX
**Stage:** Ready to build — this is the implementation spec for Claude Code
**Context:** Flopsy is a Tauri 2.0 desktop app for local AI image generation. This spec covers 5 phases: Diffusers optimizations, WebSocket transport, MLX backend for FLUX on Apple Silicon, model browser UX improvements, and TAESD live preview (future). Prior review findings have been incorporated.

## Panel

| Panelist | Focus Area |
|----------|-----------|
| **Performance Engineer** | Inference bottlenecks, memory management, optimization correctness |
| **Senior Developer** | Architecture, error handling, code quality, implementability |
| **ML/AI Engineer** | Diffusion model specifics, quantization, scheduler, mflux API correctness |
| **Apple Silicon Specialist** | MLX/mflux behavior, unified memory, MPS gotchas |
| **API Designer** | WebSocket protocol, REST/WS coexistence, frontend-backend contract |

---

## Findings

### Finding #1 — Warmup pass uses `output_type="latent"` but claims to warm UNet
**Severity:** 🟡 Minor
**Raised by:** Performance Engineer

The `_warmup()` function passes `output_type="latent"` with the comment "Skip VAE decode, just warm UNet." This is correct for UNet warmup, but since `_try_compile()` now also compiles `vae.decode`, the warmup doesn't exercise the VAE compilation path. The first real generation will still pay the VAE compile cost.

**Recommendation:** Either run two warmup passes (one `output_type="latent"` for UNet, one full for VAE), or accept that VAE compile happens on first real generation and document that tradeoff. The UNet warmup is the high-value one (30-60s vs 5-10s for VAE), so a single UNet-only warmup is a reasonable default. Just update the comment to acknowledge the VAE gap.

---

### Finding #2 — `_detect_pipeline_type()` heuristic can misclassify community models
**Severity:** 🟡 Minor
**Raised by:** ML/AI Engineer

The fallback heuristic checks `if "xl" in mid` on the model ID string. A model named `example/pixel-art-generator` would match `"xl"` in `"pixel"` and be classified as SDXL. Similarly, `example/relaxed-dream` matches `"xl"` in `"relaxed"`.

**Recommendation:** Use word-boundary matching: check for `-xl`, `_xl`, or the model ID segment containing exactly `xl` or `sdxl`. Or check `"sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid`. The featured models path (check 1) and `model_index.json` path (check 2) handle the common cases correctly — this only affects unknown models with no local config, but those are exactly the ones most likely to have quirky names.

---

### Finding #3 — Preview proxy endpoint path parameter uses `{model_id:path}` but model IDs contain slashes
**Severity:** 🟡 Minor
**Raised by:** API Designer

`/api/models/preview/{model_id:path}` is correct FastAPI syntax for capturing path segments with slashes (e.g., `runwayml/stable-diffusion-v1-5`). But the frontend encodes it: `encodeURIComponent(model.id)` which turns `/` into `%2F`. FastAPI's `:path` converter expects literal slashes, not encoded ones. The endpoint will 404 for every model.

**Recommendation:** Either use `encodeURIComponent` and switch to a query parameter (`/api/models/preview?model_id=...`), or use the path parameter but don't encode in the frontend (use template literals directly: `` `/api/models/preview/${model.id}` ``). Query parameter is safer since model IDs might contain other special characters.

---

### Finding #4 — `choose_quantization()` is called with hardcoded `model_size_mb=22500` for all FLUX models
**Severity:** 🟡 Minor
**Raised by:** Apple Silicon Specialist

`engine.py` passes `model_size_mb=22500` to `choose_quantization()`, which is the fp16 size of FLUX.1 Dev/Schnell. If the `MFLUX_MODEL_MAP` is expanded to include smaller models (Z-Image-Turbo is lighter, future micro-FLUX variants), they'll be over-quantized. A 6 GB model on a 16 GB Mac would get 4-bit when it could easily run at full precision.

**Recommendation:** Add a `MODEL_SIZES` dict alongside `MFLUX_MODEL_MAP`:
```python
MODEL_SIZES_MB = {
    "schnell": 22500,
    "dev": 22500,
}
```
Look up the model size before calling `choose_quantization()`. Falls back to 22500 for unknown models (conservative default).

---

### Finding #5 — No concurrency control on preview proxy fetches
**Severity:** 🟡 Minor
**Raised by:** Performance Engineer

The preview proxy endpoint fetches remote images on each request (until cached). If a user scrolls through 11 featured models quickly, 11 concurrent HTTP requests fire to HuggingFace/Civitai. During a model download, these compete for bandwidth. More critically, if the backend's aiohttp session isn't shared, each request creates a new TCP connection.

**Recommendation:** Use a shared `aiohttp.ClientSession` (created once at app startup, closed on shutdown). Limit concurrent preview fetches with `asyncio.Semaphore(3)`. During an active model download, reduce to `Semaphore(1)`.

---

### Finding #6 — `_apply_mps_optimizations` assumes pipeline has `unet` attribute
**Severity:** 🟡 Minor
**Raised by:** Senior Developer

```python
def _apply_mps_optimizations(pipeline) -> None:
    try:
        from diffusers.models.attention_processor import AttnProcessor2_0
        pipeline.unet.set_attn_processor(AttnProcessor2_0())
```

SD3 and FLUX pipelines use a `transformer` attribute instead of `unet`. If an MPS user loads SD3 via Diffusers (which they will — SD3 isn't in the MLX map), this silently fails via the bare `except Exception: pass`, which is fine, but it means SD3 on MPS gets no attention optimization at all.

**Recommendation:** Check for both:
```python
denoiser = getattr(pipeline, 'unet', None) or getattr(pipeline, 'transformer', None)
if denoiser:
    denoiser.set_attn_processor(AttnProcessor2_0())
```
Same pattern should be applied in `_apply_cuda_optimizations` for channels-last and xformers.

---

### Finding #7 — `CompatSummary` component has no defined thresholds
**Severity:** 🟡 Minor
**Raised by:** Senior Developer

The spec defines the component UI (what each `level` displays) but never specifies how to compute the `level` from VRAM numbers. What makes something "full" vs "compatible" vs "tight" vs "incompatible"? Without defined thresholds, the implementer will have to invent them.

**Recommendation:** Define the thresholds:
- `"full"`: available VRAM >= 2× model recommended VRAM
- `"compatible"`: available VRAM >= model recommended VRAM
- `"tight"`: available VRAM >= model minimum VRAM but < recommended
- `"incompatible"`: available VRAM < model minimum VRAM

---

### Finding #8 — `sender_task` is created but never awaited or cancelled on error
**Severity:** 🔵 Suggestion
**Raised by:** API Designer

In the WebSocket endpoint, `sender_task` is created to drain the send queue, but if the generation raises an unexpected exception (not `GenerationCancelled`), the cleanup only cancels `listener_task`. The `sender_task` gets a `None` sentinel via `send_queue.put_nowait(None)`, but this happens outside the `try` block — if the code jumps to `except WebSocketDisconnect`, the sender coroutine leaks.

**Recommendation:** Move cleanup into a `finally` block:
```python
finally:
    loop.call_soon_threadsafe(send_queue.put_nowait, None)
    listener_task.cancel()
    await sender_task  # Ensure it drains before closing
```

---

### Finding #9 — `backend_name` in `started` message differs from `complete` message
**Severity:** 🔵 Suggestion
**Raised by:** API Designer

The `started` message sends `engine._active_backend` which is `"mlx"` or `"diffusers"`. The `complete` message sends `result.backend_name` which is `"mflux-q8"` or `"diffusers-cuda"`. The frontend `GenerationEvent` type has `backend: string` for started and `backend_name: string` for complete — two different field names for conceptually the same thing.

**Recommendation:** Align them. Use `backend_name` in both messages. For `started`, compute it the same way the backend does (the engine knows quantization level and device at that point). This lets the frontend cache one field name.

---

### Finding #10 — Spec doesn't address what happens when model isn't downloaded yet
**Severity:** 🔵 Suggestion
**Raised by:** Senior Developer

The `generate()` flow assumes the model is already downloaded locally. If a user clicks "Generate" with a model that isn't downloaded, `_resolve_model_path()` will return a path that doesn't exist, and `AutoPipelineForText2Image.from_pretrained()` or `Flux1.from_name()` will fail with an opaque file-not-found error.

**Recommendation:** Add an early check in `load_model()`: verify the model path exists (or has the expected model files) before attempting to load. Return a clear error like `{"error": "model_not_downloaded", "model_id": "..."}` that the frontend can use to redirect to the download flow.

---

## Consensus

| # | Finding | Severity | Raised By |
|---|---------|----------|-----------|
| 1 | Warmup doesn't exercise VAE compile path | 🟡 Minor | Performance Engineer |
| 2 | Pipeline type heuristic can misclassify (pixel → xl) | 🟡 Minor | ML/AI Engineer |
| 3 | `encodeURIComponent` + `:path` parameter = 404 | 🟡 Minor | API Designer |
| 4 | Hardcoded 22500 MB model size for all FLUX models | 🟡 Minor | Apple Silicon Specialist |
| 5 | No concurrency limit on preview proxy fetches | 🟡 Minor | Performance Engineer |
| 6 | MPS optimizations assume `unet` exists (misses SD3 `transformer`) | 🟡 Minor | Senior Developer |
| 7 | `CompatSummary` levels have no defined VRAM thresholds | 🟡 Minor | Senior Developer |
| 8 | `sender_task` leaks on unexpected WebSocket errors | 🔵 Suggestion | API Designer |
| 9 | `backend` vs `backend_name` field inconsistency in WS messages | 🔵 Suggestion | API Designer |
| 10 | No guard against generating with un-downloaded model | 🔵 Suggestion | Senior Developer |

---

## Verdict: PASS ✅

No Critical findings. No Major findings. All 7 Minor + 3 Suggestions have been addressed in the spec.

**All conditions resolved:**
1. ~~**Fix #3**~~ ✅ Preview endpoint switched to query parameter (`/api/models/preview?model_id=...`)
2. ~~**Fix #6**~~ ✅ All optimization functions now check for both `unet` and `transformer` via `getattr`
3. ~~**Fix #7**~~ ✅ Compatibility thresholds defined: 2× rec = full, 1× rec = compatible, ≥ min = tight, < min = incompatible

**Non-blocking fixes also applied:**
4. ~~**Fix #1**~~ ✅ Warmup comment updated to acknowledge VAE compile gap
5. ~~**Fix #2**~~ ✅ Pipeline heuristic uses word-boundary matching for "xl"
6. ~~**Fix #4**~~ ✅ `MODEL_SIZES_MB` dict added, caller looks up per-model size
7. ~~**Fix #5**~~ ✅ Shared aiohttp session + Semaphore(3) documented for preview proxy
8. ~~**Fix #8**~~ ✅ sender_task cleanup moved to finally block
9. ~~**Fix #9**~~ ✅ `backend` field renamed to `backend_name` in started message + frontend type
10. ~~**Fix #10**~~ ✅ Model-not-downloaded guard added to `load_model()`

---

## Action Items

| # | Action | Where | Blocking |
|---|--------|-------|----------|
| 3 | Switch preview endpoint to query parameter OR drop `encodeURIComponent` in frontend | `server.py` + `ModelBrowser.tsx` | Yes |
| 6 | Check for `transformer` attribute alongside `unet` in MPS/CUDA optimizations | `backend_diffusers.py` | Yes |
| 7 | Define VRAM thresholds for compatibility levels (full/compatible/tight/incompatible) | Section 12b | Yes |
| 1 | Update warmup comment to acknowledge VAE compile gap | `backend_diffusers.py` | No |
| 2 | Use word-boundary matching for `xl` in pipeline type heuristic | `engine.py` | No |
| 4 | Add `MODEL_SIZES_MB` dict for per-model size lookup | `backend_mlx.py` | No |
| 5 | Shared `aiohttp.ClientSession` + `Semaphore(3)` for preview fetches | `server.py` | No |
| 8 | Move sender_task cleanup to `finally` block | `server.py` | No |
| 9 | Align `backend`/`backend_name` field naming in WS messages | `server.py` | No |
| 10 | Add model-not-downloaded guard in `load_model()` | `engine.py` | No |

# Review: Apple Silicon Performance Sprint Build Spec

**Artifact:** `2026-04-05-apple-silicon-perf.md`
**Date:** 2026-04-05
**Review type:** Pre-implementation spec review (experimental, "full send" mode)
**Stage:** Ready to build

**Panel:**

| Panelist | Focus |
|----------|-------|
| **Performance Engineer** | DeepCache/ToMe tuning, benchmark design, memory budgets, stacking claims |
| **Senior Developer** | Architecture, error handling, dependency management, state management |
| **Apple Silicon Engineer** | Core ML integration accuracy, Metal/ANE behavior, conversion pipeline |
| **Frontend Developer** | React hook changes, fast-gen UX, badge system, conversion UI |

---

## Findings

### 🔴 F-01 — `get_coreml_pipe` API usage is likely incorrect

**Reviewer:** Apple Silicon Engineer
**Severity:** 🔴 Critical

The spec (Section 3c) calls Apple's pipeline API as:

```python
pipe = get_coreml_pipe(
    pytorch_pipe=None,
    mlpackages_dir=str(model_dir),
    model_version=model_id,
    compute_unit=cu,
    delete_original_pipe=True,
)
```

Apple's `python_coreml_stable_diffusion` library does not expose `get_coreml_pipe` as a simple function with those keyword arguments. The actual Python inference entry point is the CLI (`python -m python_coreml_stable_diffusion.pipeline`), and the internal pipeline class (`CoreMLStableDiffusionPipeline`) requires a specific directory layout with named `.mlpackage` sub-directories (Unet.mlpackage, TextEncoder.mlpackage, VAEDecoder.mlpackage, etc.).

The API has changed across versions. The spec is likely based on an older or summarized version. If CC implements this literally, `load_model` will fail with an import or signature error on the first test.

**Impact:** Stream 3 (Core ML backend) is blocked until the actual API is validated.

**Action:** Before implementing, run a proof-of-concept: install `ml-stable-diffusion`, convert SD 1.5, and write a minimal Python script that loads and generates from the `.mlpackage` files. Capture the actual working API, then update Section 3c to match. The conversion utility (3d) can be validated at the same time. Do this as Day 1 of Phase 4 — don't write the full `backend_coreml.py` from spec alone.

---

### 🟠 F-02 — LCM mode is pipeline-mutating state with no engine tracking

**Reviewer:** Senior Developer
**Severity:** 🟠 Major

Section 2b defines `apply_lcm_mode()` which loads LoRA weights and swaps the scheduler in-place. Section 2e references `self._lcm_active` in the engine. But `_lcm_active` is never initialized in `__init__`, never set by `apply_lcm_mode`, and there's no API route to toggle it.

The state lifecycle is unclear:
- How does the user activate LCM mode? (No UI toggle shown, no API endpoint)
- If the user loads DreamShaper → enables LCM → generates → disables LCM, are the LoRA weights fully unloaded? Does the scheduler fully revert?
- If the user loads a different model, does LCM mode carry over?
- Can LCM mode be combined with fast-gen models (Turbo/Lightning)? Should it be?

**Impact:** Without explicit state tracking, LCM mode will leak across generations. The LoRA weights stay loaded even after the user thinks they've disabled it, producing different-looking images than expected.

**Action:** Add `_lcm_active: bool = False` to `InferenceEngine.__init__`. Add `/api/model/lcm` toggle endpoint (POST to enable, DELETE to disable). LCM mode should be cleared on `unload()`. Prevent LCM on models where `fast_gen=True` (they already have their own distillation). Add a `lcm_active` field to the load/status response so the frontend knows.

---

### 🟠 F-03 — Benchmark harness doesn't actually toggle optimizations

**Reviewer:** Performance Engineer
**Severity:** 🟠 Major

Section 4a defines `BENCHMARK_CONFIGS` with entries like:

```python
("runwayml/stable-diffusion-v1-5", "512x512", 20, "deepcache"),
("runwayml/stable-diffusion-v1-5", "512x512", 20, "tome"),
("runwayml/stable-diffusion-v1-5", "512x512", 20, "deepcache+tome"),
```

But `run_benchmark()` receives `optimizations` as a string label and passes it straight to `BenchmarkResult.optimizations` — it never actually enables or disables DeepCache/ToMe/LCM between runs. The benchmark just records what the user says the config is, not what's actually active.

**Impact:** The benchmark reports will be meaningless. Every run in the matrix will use whatever optimizations were active at load time, and the "optimizations" column will be a lie.

**Action:** `run_benchmark()` needs a setup phase per config that:
1. Reloads the model if backend changed (e.g., diffusers vs coreml)
2. Enables/disables DeepCache based on the config string
3. Applies/removes ToMe patch based on the config string
4. Applies/removes LCM-LoRA based on the config string
5. Verifies the active config matches the intended config before running

Alternatively, expose optimization toggles as `GenerationRequest` fields (the spec partially does this in 1c) and wire them through the generate path.

---

### 🟠 F-04 — Core ML first-load time creates a minutes-long UX black hole

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟠 Major

The spec uses `.mlpackage` format for Python inference (Section 3c). Research confirmed that `.mlpackage` recompiles on every load — this takes minutes, not seconds. Unlike `.mlmodelc` (Swift), there's no persistent compilation cache for `.mlpackage` in the Python API.

The spec's `load_model()` shows a single progress message ("Loading via Core ML...") but the actual wait could be 2-5 minutes for SD 1.5 and longer for SDXL. During this time, the user sees a static loading message with no progress indication.

The research mentions caching to `.mlmodelc`, but this is a Swift-only format. The Python `coremltools` API doesn't support loading `.mlmodelc` directly.

**Impact:** First launch after conversion will feel broken. Users will think the app crashed.

**Action:** Two options:
- **Option A (pragmatic):** Accept the first-load cost, but add granular progress: "Compiling text encoder..." → "Compiling UNet..." → "Compiling VAE..." (each sub-model compiles separately). Show estimated time ("First launch takes ~3 minutes, subsequent launches are faster" — if the OS-level MLModel cache kicks in).
- **Option B (harder):** Investigate whether `coremltools.models.MLModel` with `compute_units` parameter does cache the compiled model at the OS level (some macOS versions cache the compiled model in `~/Library/Caches/`). If so, document this and set expectations: "First load slow, subsequent loads fast."

Either way, add a prominent UX warning before Core ML conversion: "After conversion, the first model load will take several minutes while Apple compiles the model for your hardware."

---

### 🟡 F-05 — DeepCache global state is a module-level variable

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

`_deepcache_helper` is a module-level global in `backend_diffusers.py`. This works for the current single-model architecture, but:

- If an exception occurs between `_disable_deepcache()` and `_apply_deepcache()` during model reload, the global is stale (points to a deleted pipeline).
- The helper holds a reference to the pipeline. If `unload()` deletes the pipeline without disabling DeepCache first, the helper keeps the pipeline alive in memory via its reference.

**Action:** Make `_disable_deepcache()` the first call in `unload()`, before any pipeline deletion. Add a safety check: if `_deepcache_helper` is not None and its pipeline reference is dead, set it to None. Or better: store the helper on `DiffusersState` instead of as a global.

---

### 🟡 F-06 — ToMe not guarded against FLUX models

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

The spec says ToMe "does NOT work on FLUX (different attention arch)" but `_apply_tome()` has no pipeline_type check. If a FLUX model goes through the Diffusers path (e.g., MLX fallback to Diffusers on failure), ToMe would be applied and either crash or produce garbage.

**Action:** Add `pipeline_type` parameter to `_apply_tome()` and skip if `pipeline_type == "flux"`. Same for `_apply_deepcache()` — verify it works on FLUX Diffusers pipelines or skip it.

---

### 🟡 F-07 — `_coreml_state` not initialized in engine `__init__`

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

Section 3b adds `self._coreml_state = backend_coreml.load_model(...)` in `load_model()`, but `__init__` only declares `_mlx_state` and `_diff_state`. A reference to `self._coreml_state` before first Core ML load would raise `AttributeError`.

**Action:** Add `self._coreml_state = None` to `__init__` alongside the other state variables. Also update `unload()` to handle the Core ML state.

---

### 🟡 F-08 — Fast-gen step slider range not communicated via API

**Reviewer:** Frontend Developer
**Severity:** 🟡 Minor

Section 2f says "adjust step slider range to 1-8 (default 4)" but neither `RemoteModelResponse` nor `GenerateResponse` includes a `max_steps` or `step_range` field. The frontend would need to hardcode the range based on `fast_gen === true`, which is fragile.

Different fast-gen models have different ideal step ranges: Turbo works at 1-4, Lightning is best at exactly 4, LCM works at 2-8. A single `fast_gen` boolean can't express this.

**Action:** Add to `RemoteModelResponse`:
```python
min_steps: int = 1
max_steps: int = 150
```
Set these per model in `FEATURED_MODELS`. Frontend reads them to configure the slider. Default `max_steps=150` preserves backward compat for normal models.

---

### 🟡 F-09 — No user-facing LCM toggle in the UI

**Reviewer:** Frontend Developer
**Severity:** 🟡 Minor

Fast-gen models (Turbo, Lightning) are separate featured models with `fast_gen=True` — the user selects them explicitly. But LCM-LoRA is an adapter applied to any existing model (DreamShaper + LCM = fast DreamShaper). There's no UI element for this.

The backend has `apply_lcm_mode()` / `remove_lcm_mode()` but no API route and no frontend toggle.

**Action:** Add a toggle in the generation panel: "⚡ LCM Fast Mode" switch. When enabled, call `/api/model/lcm` (new endpoint from F-02). When active, the UI should hide negative prompt and show adjusted step slider, same as fast-gen models. Show the toggle only when the loaded model's `pipeline_type` is "sd" or "sdxl" (LCM-LoRA doesn't exist for FLUX/SD3).

---

### 🟡 F-10 — DeepCache + step callbacks interaction undefined

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

DeepCache skips full UNet forward passes on cached steps (2 out of every 3 with `cache_interval=3`). The spec's step callback fires per denoising step. Question: does the callback fire on cached steps too?

If yes: progress bar updates smoothly but the timing per step is uneven (cached steps are near-instant, computed steps take the full time). This looks like a stalling progress bar.

If no: progress bar jumps in chunks of 3 steps. User sees 0% → 12% → 24% with pauses.

**Action:** Test and document the behavior. If the progress bar is jerky, consider interpolating: send synthetic step events for cached steps, or update the frontend to show smooth animation between actual callbacks.

---

### 🔵 F-11 — Benchmark should discard first run as warmup

**Reviewer:** Performance Engineer
**Severity:** 🔵 Suggestion

First generation after model load includes one-time costs: scheduler initialization, tensor allocation, MPS graph capture. These inflate the first run's timing. With `runs=3`, the first run can be 20-50% slower than runs 2 and 3.

**Action:** Add a `--warmup` flag (default: 1) that runs N throwaway generations before starting timed runs. Report min, max, mean, and stdev across timed runs.

---

### 🔵 F-12 — DreamShaper Core ML conversion may fail

**Reviewer:** Apple Silicon Engineer
**Severity:** 🔵 Suggestion

DreamShaper 8 is a community fine-tune with potential non-standard UNet modifications. Apple's `torch2coreml` converter expects standard diffusers pipeline structure. Conversion could fail with an opaque error about unsupported ops.

The testing checklist includes "Custom fine-tune converts successfully (DreamShaper 8)" which is good. But there's no documented fallback if it fails.

**Action:** If DreamShaper conversion fails, document the failure mode and add it to scope exclusions with a note about which fine-tune characteristics cause conversion failures. Consider adding a "Core ML compatible" indicator to featured models after testing each one.

---

### 🔵 F-13 — Consider exposing optimization presets instead of raw parameters

**Reviewer:** Frontend Developer
**Severity:** 🔵 Suggestion

Section 1c adds `deepcache_interval` and `tome_ratio` to `GenerationRequest`. These are great for benchmarking but expose too much ML internals to end users. Most users won't know what `cache_interval=3` or `tome_ratio=0.4` means.

**Action:** Consider a simpler user-facing abstraction — a "Performance" dropdown with presets:
- **Quality** — no DeepCache, no ToMe (baseline)
- **Balanced** — DeepCache interval=3, ToMe ratio=0.4 (default)
- **Speed** — DeepCache interval=5, ToMe ratio=0.6
- **Maximum** — DeepCache interval=5, ToMe ratio=0.75, LCM if available

Keep the raw parameters for the benchmark harness and advanced settings.

---

## Summary

| Severity | Count |
|----------|-------|
| 🔴 Critical | 1 |
| 🟠 Major | 3 |
| 🟡 Minor | 6 |
| 🔵 Suggestion | 3 |
| **Total** | **13** |

## Verdict: PASS WITH CONDITIONS

One Critical finding (Core ML API needs validation before implementation) and three Major findings, but none are architectural — they're all fixable without restructuring the spec.

### Conditions for PASS:

1. **F-01:** Validate Core ML Python API with a proof-of-concept before writing `backend_coreml.py`. Update spec Section 3c to match the actual working API. This is Day 1 of Phase 4.
2. **F-02:** Add `_lcm_active` state tracking, API endpoint, and cleanup lifecycle to the LCM section.
3. **F-03:** Wire optimization toggling into the benchmark runner — configs must actually change what's running, not just label the output.
4. **F-04:** Add first-load time warning to the Core ML conversion UX and granular sub-model progress messages.

### What's strong:

- Stream ordering is smart — measure first (Phase 1), quick wins (Phase 2), bigger bets later
- Optional dependency handling via ImportError is clean and well-structured
- The four streams are genuinely independent — can ship Stream 1+2 while Stream 3 is still experimental
- Excluding channels_last, torch.compile, and batch generation on MPS shows good research-driven scoping

### Disagreements between reviewers:

The Performance Engineer and Frontend Developer had a soft disagreement on F-13. The Performance Engineer wants raw parameters exposed for benchmarking flexibility. The Frontend Developer wants presets for usability. Both are valid — the recommendation (presets for users, raw params for benchmark/advanced) satisfies both.

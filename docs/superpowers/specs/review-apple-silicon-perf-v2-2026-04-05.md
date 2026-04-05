# Review Panel Report: Apple Silicon Performance Sprint Build Spec

**Artifact:** `docs/superpowers/specs/2026-04-05-apple-silicon-perf.md`
**Date:** 2026-04-05
**Artifact stage:** Ready to build

**Panel:**
| Reviewer | Focus |
|----------|-------|
| Performance Engineer | Benchmark methodology, optimization stacking, memory/throughput analysis |
| Senior Developer | Architecture, state management, error handling, code patterns |
| Apple Silicon Engineer | MPS/Core ML/Metal specifics, ANE behavior, macOS platform concerns |
| Frontend Developer | UX for performance features, state synchronization, component design |

---

## Findings

### F-01 — `_apply_benchmark_config` reaches into engine internals via private attributes

**Reviewer:** Senior Developer
**Severity:** 🟠 Major

The benchmark toggling function `_apply_benchmark_config` directly accesses `engine._diff_state`, `engine._lcm_active`, and calls `engine.disable_lcm()` / `engine.enable_lcm()`. It also reaches across module boundaries into `backend_diffusers._deepcache_helper` (with a `TODO` comment acknowledging the problem).

This creates tight coupling between the benchmark harness and the engine's internal state. If the engine's attribute names change, the benchmark silently breaks. Worse, line 1089 reads `state.deepcache_helper = backend_diffusers._deepcache_helper` — synchronizing state between two globals that Section 1c explicitly says should NOT be globals.

**Recommendation:** Add public methods to the engine: `engine.set_optimization_profile(opts: str)` and `engine.get_active_optimizations() -> list[str]`. The benchmark calls these instead of reaching into internals. This also makes the optimization toggling available to the API endpoint in 4b, which currently passes `"current"` as the optimizations string with no way to change it.

---

### F-02 — Section 1a still uses module-level `global _deepcache_helper` despite 1c saying not to

**Reviewer:** Senior Developer
**Severity:** 🟠 Major

Section 1c states: "Don't use module-level globals for DeepCache/ToMe state. Store on `DiffusersState` instead." But Section 1a's code still declares `_deepcache_helper = None` at module level and uses `global _deepcache_helper` in both `_apply_deepcache()` and `_disable_deepcache()`. These two sections directly contradict each other.

An implementer following the spec top-to-bottom will write the globals in 1a, then encounter 1c telling them not to. They'll either pick one approach (leaving dead code from the other), or worse, implement both and have two sources of truth.

**Recommendation:** Rewrite Section 1a's functions to accept and mutate `DiffusersState` directly:
```python
def _apply_deepcache(state: DiffusersState, cache_interval: int = 3) -> None:
    helper = DeepCacheSDHelper(pipe=state.pipeline)
    helper.set_params(cache_interval=cache_interval, cache_branch_id=0)
    helper.enable()
    state.deepcache_helper = helper
```
Remove the module-level global entirely. Same for `_disable_deepcache` — it should take `state` and set `state.deepcache_helper = None`.

---

### F-03 — `_apply_tome` function signature doesn't match its call site

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

The function definition at line 107 is `def _apply_tome(pipeline, ratio: float = 0.4)` — it takes two parameters. But the call site at line 146 passes three: `_apply_tome(pipeline, ratio=0.4, pipeline_type=detected_type)`. The function body references `pipeline_type` as a bare name (line 121: `if pipeline_type == "flux"`), which would be a `NameError` at runtime since it's neither a parameter nor a local variable.

**Recommendation:** Add `pipeline_type: str` as the third parameter to `_apply_tome`. The docstring already documents the FLUX check, the signature just needs to match.

---

### F-04 — Performance presets claim "~10x+ faster" for `maximum` but the math doesn't support it

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

The presets table claims `maximum` (DeepCache 5, ToMe 0.75, LCM auto) delivers "~10x+ faster." Let's check: DeepCache interval=5 saves ~80% of UNet passes (4/5 cached). ToMe 0.75 cuts attention by ~2.5x on the remaining computed steps. LCM reduces from 20 steps to 4. Multiplying naively: (20/4) × DeepCache savings × ToMe savings → roughly 5 × 1.8 × 2.5 ≈ 22x. But these don't multiply cleanly — DeepCache and ToMe both act on the UNet, so their gains overlap. And the UNet is only ~60-70% of total pipeline time (VAE decode, text encoding, scheduler overhead eat the rest).

Realistic estimate: LCM alone gives ~5x (20→4 steps). DeepCache+ToMe on top of LCM's 4 steps gives maybe 1.3-1.5x more. Total: ~6.5-7.5x. "10x+" will disappoint in benchmarks.

**Recommendation:** Either lower the claim to "~5-8x faster" or add "theoretical maximum, actual gains depend on model and hardware — benchmark to confirm." Overpromising in the spec creates false expectations for the implementation phase.

---

### F-05 — Core ML `generate()` ignores the `step_callback` parameter

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

The Core ML `generate()` function accepts `step_callback=None` in its signature (line 725) but never calls it. The pipeline call on line 732 passes no callback. This means progress reporting is silently broken for Core ML — the frontend shows no progress during generation, which for SDXL at 25 steps could be 10+ seconds of no feedback.

Apple's `python_coreml_stable_diffusion` pipeline does not support the same `callback` kwarg as diffusers. Progress reporting would need a different approach (e.g., timing-based estimation, or hooking into Core ML's prediction events).

**Recommendation:** Either (a) remove `step_callback` from the Core ML `generate()` signature and document that Core ML doesn't support step progress, updating the engine to send a single "generating..." message instead of per-step updates, or (b) implement time-based progress estimation: estimate total time from previous runs and send synthetic progress events on a timer.

---

### F-06 — Benchmark API endpoint passes `"current"` as optimizations but `_apply_benchmark_config` would try to parse it

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

In Section 4b, the API endpoint calls `run_benchmark(engine, model_id, "512x512", 20, "current", runs)`. The `run_benchmark` function passes that string to `_apply_benchmark_config(engine, "current")`. Inside that function, it checks `if "deepcache" in opts`, `if "tome" in opts`, `if "lcm" in opts` — none match "current", so it disables everything and runs with no optimizations. This is silently wrong — the intent of "current" is to benchmark with whatever is already active, but the function resets to a clean slate.

**Recommendation:** Add a guard at the top of `_apply_benchmark_config`:
```python
if opts == "current":
    logger.info("Benchmark using current optimization state (no changes)")
    return
```

---

### F-07 — `download_preconverted` downloads into a flat directory but `has_cached_model` expects specific filenames

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟠 Major

`download_preconverted()` uses `allow_patterns="original/packages/*"` and downloads into `COREML_CACHE_DIR / safe_name`. The HuggingFace `snapshot_download` preserves the directory structure from the repo, so files land at `~/.flopsy/models/coreml/runwayml--stable-diffusion-v1-5/original/packages/Unet.mlpackage/...`.

But `has_cached_model()` checks for files directly in the model directory: `model_dir / "Unet.mlpackage"`. It won't find them nested under `original/packages/`. The model appears as "not cached" and the Core ML path never fires.

**Recommendation:** Either (a) adjust `has_cached_model` to also check the `original/packages/` subdirectory, or (b) post-process the download to move `.mlpackage` files up to the root of the model directory, or (c) change `download_preconverted` to set `local_dir` to the `original/packages` subdirectory directly. Option (a) is simplest:
```python
def has_cached_model(model_id: str) -> bool:
    safe_name = model_id.replace("/", "--").replace(":", "--")
    model_dir = COREML_CACHE_DIR / safe_name
    required = ["Unet.mlpackage", "TextEncoder.mlpackage", "VAEDecoder.mlpackage"]
    # Check both root and Apple's repo structure
    for base in [model_dir, model_dir / "original" / "packages"]:
        if all((base / r).exists() for r in required):
            return True
    return False
```

---

### F-08 — Core ML conversion via `subprocess.run` with no timeout

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟡 Minor

`convert_model()` calls `subprocess.run(cmd, capture_output=True, text=True)` with no timeout. Core ML conversion for SDXL can take 25-30 minutes. If something goes wrong (OOM, coremltools hang), this blocks forever — there's no way to cancel or recover. The background conversion API endpoint (`_run_coreml_conversion`) is an `asyncio.create_task` wrapping `run_in_executor(None, convert_model, ...)`, which blocks a thread from the default thread pool indefinitely.

**Recommendation:** Add `timeout=3600` (1 hour) to `subprocess.run()` as a safety net. For the background conversion, consider using a dedicated `ThreadPoolExecutor(max_workers=1)` for conversion tasks so it doesn't starve the default pool of a thread during the 15-30 minute conversion.

---

### F-09 — `perf_preset` field on `GenerationRequest` but no code to resolve it

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

Section 1d adds `perf_preset: str | None = None` to `GenerationRequest` and includes a table mapping presets to DeepCache/ToMe/LCM values. The text says "If `perf_preset` is set, it overrides `deepcache_interval` and `tome_ratio`." But there's no code showing where this resolution happens. The engine's `generate()` method (Section 2f) handles `fast_gen` and `lcm_active` overrides but has no preset resolution logic.

**Recommendation:** Add a `_resolve_preset()` function or a code block in the spec showing where preset → concrete params happens. Something like:
```python
PRESETS = {
    "quality":  {"deepcache_interval": None, "tome_ratio": None, "lcm": False},
    "balanced": {"deepcache_interval": 3, "tome_ratio": 0.4, "lcm": False},
    "speed":    {"deepcache_interval": 5, "tome_ratio": 0.6, "lcm": False},
    "maximum":  {"deepcache_interval": 5, "tome_ratio": 0.75, "lcm": True},
}
```
Show where it's called (in `generate()` before the optimization application) so the implementer knows the flow.

---

### F-10 — LCM enable/disable endpoints hold `inference_lock` — blocks all generation during LoRA load

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

`enable_lcm_mode()` and `disable_lcm_mode()` both `async with inference_lock`. Loading a LoRA adapter (`pipeline.load_lora_weights(lora_id)`) involves downloading the adapter weights (if not cached) and fusing them into the pipeline — this can take 5-15 seconds. During that time, the inference lock blocks any pending generation requests.

This is technically correct (you can't generate while modifying the pipeline), but the user experience is: click "LCM Fast Mode" → UI freezes for 5-15 seconds with no feedback → suddenly enabled. The endpoint returns no progress information.

**Recommendation:** The endpoint should return immediately with `{"status": "loading"}` and do the work in the background, or at minimum, the frontend should show a loading spinner while the POST is in flight. Since the LoRA weights should be cached after the first load, note in the spec that first-time LCM activation may be slow (download) but subsequent toggles are fast (weights already cached).

---

### F-11 — Frontend LCM toggle has no loading/error state

**Reviewer:** Frontend Developer
**Severity:** 🟡 Minor

The LCM toggle in Section 2g is a bare checkbox:
```tsx
<input type="checkbox" checked={lcmActive}
  onChange={(e) => e.target.checked ? enableLCM() : disableLCM()} />
```

No loading state while the API call is in flight. No error handling if the backend rejects the request (e.g., model not loaded, wrong pipeline type). No disabled state during generation. The checkbox will flip immediately on click (optimistic update) and then either stay or need to be reverted if the API call fails.

**Recommendation:** Add `lcmLoading` and `lcmError` state. Disable the checkbox during loading and during active generation. Show an error toast if the API returns 400. Consider wrapping in a controlled component pattern where the checked state only updates after the API confirms:
```tsx
<input type="checkbox" checked={lcmActive} disabled={lcmLoading || isGenerating}
  onChange={handleLCMToggle} />
{lcmLoading && <Spinner size="sm" />}
```

---

### F-12 — Duplicate section numbering: two "1d" sections

**Reviewer:** Senior Developer
**Severity:** 🔵 Suggestion

Section 1d appears twice — once for "Configuration" (performance presets) and once for "Dependencies" (pip extras). The second should be "1e."

**Recommendation:** Renumber: 1d → Configuration, 1e → Dependencies.

---

### F-13 — No `pipeline_type` filtering on `RemoteModel` for LCM toggle visibility

**Reviewer:** Frontend Developer
**Severity:** 🔵 Suggestion

The frontend LCM toggle checks `pipelineType === "sd" || pipelineType === "sdxl"` but this data doesn't appear in the `RemoteModelInfo` TypeScript interface (Section 2h). The interface has `fast_gen`, `min_steps`, `max_steps` — but no `pipeline_type` or `arch` field for the frontend to use.

The model browser already has `arch` from `RemoteModel`, but the generation view needs to know the pipeline type of the *currently loaded* model, which comes from the engine state, not the model listing.

**Recommendation:** Add `pipeline_type: str` to the `/api/model/status` response (it's already being returned with `backend` and `lcm_active`). The generation view reads from status, not the model listing.

---

### F-14 — No abort/cancel mechanism for Core ML conversion

**Reviewer:** Frontend Developer
**Severity:** 🔵 Suggestion

The Core ML conversion takes 15-30 minutes. The API has start and status endpoints but no cancel endpoint. If the user starts a conversion by accident, or realizes they're converting the wrong model, they have to wait or kill the backend process.

**Recommendation:** Store the subprocess `Popen` object and add a `DELETE /api/models/convert-coreml` endpoint that calls `process.terminate()`. The conversion is a subprocess, so termination is clean. Update the frontend conversion UI to include a "Cancel" button while `coremlConverting` is true.

---

## Consensus

| ID | Finding | Severity | Owner |
|----|---------|----------|-------|
| F-01 | Benchmark harness tightly coupled to engine internals | 🟠 Major | Senior Developer |
| F-02 | Module globals in 1a contradict state-on-struct guidance in 1c | 🟠 Major | Senior Developer |
| F-03 | `_apply_tome` signature missing `pipeline_type` parameter | 🟡 Minor | Senior Developer |
| F-04 | Performance presets "~10x+" claim not supported by realistic math | 🟡 Minor | Performance Engineer |
| F-05 | Core ML `generate()` accepts but ignores `step_callback` | 🟡 Minor | Performance Engineer |
| F-06 | Benchmark API passes "current" but config function resets state | 🟡 Minor | Senior Developer |
| F-07 | Pre-converted download path doesn't match cache lookup path | 🟠 Major | Apple Silicon Engineer |
| F-08 | Core ML conversion subprocess has no timeout | 🟡 Minor | Apple Silicon Engineer |
| F-09 | `perf_preset` field defined but resolution code missing | 🟡 Minor | Senior Developer |
| F-10 | LCM LoRA load blocks inference lock with no progress feedback | 🟡 Minor | Performance Engineer |
| F-11 | Frontend LCM toggle has no loading/error/disabled states | 🟡 Minor | Frontend Developer |
| F-12 | Duplicate "1d" section numbering | 🔵 Suggestion | Senior Developer |
| F-13 | Frontend needs `pipeline_type` from status endpoint for LCM toggle | 🔵 Suggestion | Frontend Developer |
| F-14 | No cancel mechanism for Core ML conversion | 🔵 Suggestion | Frontend Developer |

**Severity summary:** 0 Critical, 3 Major, 8 Minor, 3 Suggestion

---

## Verdict: REVISE AND RESUBMIT

Three Major findings, two of which (F-02 and F-07) are contradictions/bugs that would cause implementation failures. F-01 is an architecture concern that will make the benchmark results unreliable if not addressed.

**Conditions for PASS:**
1. Resolve the globals contradiction between 1a and 1c — one approach, one source of truth
2. Fix the pre-converted model download path to match the cache lookup
3. Add a public API for optimization toggling so the benchmark doesn't reach into engine internals
4. Fix the `_apply_tome` signature (F-03) — this is a guaranteed `NameError`

---

## Action Items

| Priority | Action | Finding |
|----------|--------|---------|
| 1 | Rewrite 1a functions to take `DiffusersState`, remove module-level globals | F-02 |
| 2 | Fix `has_cached_model` or `download_preconverted` path alignment | F-07 |
| 3 | Add `engine.set_optimization_profile()` / `get_active_optimizations()` public API | F-01 |
| 4 | Add `pipeline_type` parameter to `_apply_tome()` | F-03 |
| 5 | Add `"current"` guard in `_apply_benchmark_config` | F-06 |
| 6 | Add preset resolution code block to Section 1d or 2f | F-09 |
| 7 | Lower "~10x+" claim or add caveats | F-04 |
| 8 | Document Core ML progress reporting limitation | F-05 |
| 9 | Add `timeout=3600` to conversion subprocess | F-08 |
| 10 | Add loading/error state to LCM toggle, note first-time LoRA download delay | F-10, F-11 |
| 11 | Add `pipeline_type` to `/api/model/status` response | F-13 |
| 12 | Fix section numbering (two 1d's → 1d + 1e) | F-12 |
| 13 | Add conversion cancel endpoint + frontend cancel button | F-14 |

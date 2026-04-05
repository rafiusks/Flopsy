# Review Panel Report: Apple Silicon Performance Sprint Build Spec (v3)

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

### F-01 — `_resolve_preset` toggles LCM in `generate()` — side effects in a per-request path

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

`_resolve_preset()` (Section 1d) calls `self.enable_lcm()` / `self.disable_lcm()` when the `maximum` preset includes `"lcm": True`. These methods modify the pipeline in-place (load/unload LoRA weights, swap scheduler). Calling them inside `generate()` means every request with `perf_preset="maximum"` triggers LoRA loading if it's not already active, and every request switching away from `maximum` triggers LoRA unloading. This is expensive (~5-15s for first load) and surprising — generation requests should ideally be fast, stateless reads against the current pipeline state.

**Recommendation:** Move LCM toggling out of `_resolve_preset`. Treat LCM as a model-level configuration (toggled via the explicit API endpoints), not a per-request parameter. The `maximum` preset should document that LCM must be enabled separately, or `_resolve_preset` should only set the DeepCache/ToMe params and log a warning if LCM is needed but not active: `"maximum preset works best with LCM enabled — toggle via the LCM switch"`.

---

### F-02 — Benchmark still accesses `engine._current_model_id` directly

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

The `run_benchmark()` function checks `engine._current_model_id != model_id` (line ~1287). While the optimization toggling was properly moved to a public API (`set_optimization_profile`), the model ID check still reaches into a private attribute. This is a minor inconsistency with the design principle established for the optimization API.

**Recommendation:** Add `engine.current_model_id` as a property or include `model_id` in the `/api/model/status` response (it's already there — the benchmark could call `engine.get_model_status()` or just use the property). Low priority but completes the encapsulation story.

---

### F-03 — `_resolve_preset` is defined as `self` method but in a code block under Section 1d (Configuration)

**Reviewer:** Senior Developer
**Severity:** 🔵 Suggestion

The preset resolution code uses `self` (it's an engine method), but it appears under Stream 1's configuration section, which is otherwise about `backend_diffusers.py` and `GenerationRequest`. An implementer reading linearly through Stream 1 would expect this to live in `backend_diffusers.py` based on context. The text says "add to `engine.py`" but it's easy to miss when the surrounding sections are all about backend_diffusers.

**Recommendation:** Move the preset resolution code block to Section 2f (Engine Dispatch for Fast-Gen Models), where the `generate()` method is already shown. Or add a clear cross-reference: "This method lives on `InferenceEngine` — see Section 2f for the full `generate()` flow."

---

### F-04 — `load_model` in `backend_coreml.py` accepts `on_progress` in the engine dispatch but not in the function signature

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟡 Minor

The engine dispatch (Section 3b) calls `backend_coreml.load_model(model_id, on_progress=on_progress)`, but `backend_coreml.load_model()` (Section 3c) has signature `def load_model(model_id: str, compute_unit: str = "ALL") -> CoreMLState:` — no `on_progress` parameter. This will raise a `TypeError` at runtime.

**Recommendation:** Add `on_progress=None` to the `load_model` signature in 3c. The function body can call `on_progress({"stage": "loading", "message": "..."})` at key milestones (before/after coremltools loading).

---

### F-05 — Pre-converted download doesn't trigger the cache path correctly for `load_model`

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟡 Minor

`download_preconverted()` returns a `Path` but nothing wires it into the load flow. After downloading, the user still needs to either (a) close and reopen the model to hit the dispatch check, or (b) explicitly reload. The "Optimize for Apple Silicon" button (Section 3f) triggers conversion via `/api/models/convert-coreml`, but there's no equivalent endpoint that calls `download_preconverted()` for base models. The download path and the conversion path are two separate flows with no shared entry point.

**Recommendation:** Add a `/api/models/optimize-coreml` endpoint that first checks `PRECONVERTED_COREML` for a pre-built package, falls back to local conversion if none exists, and returns a unified status. The frontend "Optimize for Apple Silicon" button calls this single endpoint. Internally: `download_preconverted(model_id) or convert_model(model_id)`.

---

### F-06 — Core ML `generate()` doesn't pass `seed` to the pipeline

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟡 Minor

The `generate()` function has a comment "Core ML pipeline uses its own seed handling" but doesn't pass the `seed` argument to `state.pipeline(...)`. Apple's `CoreMLStableDiffusionPipeline` does accept a `seed` parameter. Without it, every generation will use a random seed and benchmark results won't be reproducible.

**Recommendation:** Pass `seed=seed` in the pipeline call. The API validation warning (Section 3c header) already flags that the Core ML API needs proof-of-concept validation — seed handling should be part of that validation.

---

### F-07 — `enable_lcm` doesn't check `fast_gen` — only documented, not enforced

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

Section 2e says "Prevent stacking: Don't allow LCM on models where `fast_gen=True`" but the `enable_lcm()` code doesn't implement this check. It only validates `_active_backend == "diffusers"` and `_diff_state is not None`. A user could enable LCM on a Turbo/Lightning model, potentially causing conflicts (double distillation, wrong scheduler).

**Recommendation:** Add the guard:
```python
model_meta = self._get_featured_model_meta(self._current_model_id)
if model_meta and getattr(model_meta, 'fast_gen', False):
    raise ValueError("LCM cannot be applied to fast-gen models (Turbo/Lightning)")
```

---

### F-08 — Benchmark `run_benchmark` function is inside an unterminated code block

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

The benchmark code has a structural issue: `BENCHMARK_CONFIGS` list ends at line ~1193, then there's a prose paragraph ("The benchmark harness must NOT reach into engine internals..."), followed by a new code block for `set_optimization_profile`, then `_apply_benchmark_config`, then `run_benchmark` continues outside any code fence. The markdown formatting makes it ambiguous whether `run_benchmark` is inside the `benchmark.py` code block or a separate snippet.

Looking at the flow: the opening ```` ```python ```` for `benchmark.py` starts at line ~1134, the `BENCHMARK_CONFIGS` list is inside it, then prose interrupts without closing the fence. Then new code blocks open for `engine.py` and `benchmark.py` snippets. Then `run_benchmark` appears to be un-fenced until the closing ```` ``` ```` much later.

**Recommendation:** Close the `benchmark.py` code block before the prose paragraph about the public API, then reopen it after the engine.py snippet. Or restructure so the engine's public API section is in a separate subsection (e.g., "4a-1. Engine Optimization API") and the benchmark runner continues in "4a-2. Benchmark Runner" with its own clean code block.

---

### F-09 — No TypeScript types for `/api/model/status` extended response

**Reviewer:** Frontend Developer
**Severity:** 🟡 Minor

The `/api/model/status` endpoint now returns `pipeline_type` and `optimizations` (Section 2e), but no TypeScript interface is defined for it. Section 2h defines `RemoteModelInfo` and `RemoteModelResponse`, but there's no `ModelStatus` type. The frontend code in 2g uses `pipelineType` and `lcmActive` without showing where these values come from.

**Recommendation:** Add a `ModelStatus` interface:
```typescript
export interface ModelStatus {
  model_id: string | null;
  backend: string | null;
  lcm_active: boolean;
  pipeline_type: "sd" | "sdxl" | "flux" | null;
  optimizations: string[];
}
```
And add the API client method: `getModelStatus(): Promise<ModelStatus>`.

---

### F-10 — `handleCoreMLConvert` and `handleCancelCoreMLConvert` not defined

**Reviewer:** Frontend Developer
**Severity:** 🔵 Suggestion

Section 3f references `handleCoreMLConvert(model.id)` and `handleCancelCoreMLConvert(model.id)` in the JSX but doesn't show their implementation. The LCM toggle (Section 2g) does show `handleLCMToggle` with full error/loading state management. The conversion handlers should follow the same pattern — especially the cancel handler, which should update `coremlConverting` state.

**Recommendation:** Add handler implementations similar to the LCM pattern, or add a note: "Follow the same confirmed-state pattern as `handleLCMToggle` — POST to start, poll status, DELETE to cancel."

---

### F-11 — Performance presets not exposed in frontend

**Reviewer:** Frontend Developer
**Severity:** 🔵 Suggestion

Section 1d defines four performance presets (quality/balanced/speed/maximum) with a `perf_preset` field on `GenerationRequest`, but the frontend sections (2g) don't show any UI for selecting presets. The presets are described as "Expose these in the UI instead of raw parameters" but the actual component isn't specified.

**Recommendation:** Add a brief frontend snippet showing a preset selector dropdown in the generation panel, positioned above or near the step slider. Even a rough sketch helps the implementer place it correctly:
```tsx
<select value={perfPreset} onChange={e => setPerfPreset(e.target.value)}>
  <option value="quality">Quality (no optimizations)</option>
  <option value="balanced">Balanced (recommended)</option>
  <option value="speed">Speed</option>
  <option value="maximum">Maximum</option>
</select>
```

---

## Consensus

| ID | Finding | Severity | Owner |
|----|---------|----------|-------|
| F-01 | `_resolve_preset` toggles LCM inside generate() — expensive side effect | 🟡 Minor | Senior Developer |
| F-02 | Benchmark accesses `engine._current_model_id` directly | 🟡 Minor | Senior Developer |
| F-03 | Preset resolution code placed in confusing location (Stream 1 vs engine) | 🔵 Suggestion | Senior Developer |
| F-04 | Core ML `load_model` missing `on_progress` parameter | 🟡 Minor | Apple Silicon Engineer |
| F-05 | Pre-converted download has no unified API entry point | 🟡 Minor | Apple Silicon Engineer |
| F-06 | Core ML `generate()` doesn't pass `seed` to pipeline | 🟡 Minor | Apple Silicon Engineer |
| F-07 | `enable_lcm` doesn't enforce fast_gen guard in code | 🟡 Minor | Senior Developer |
| F-08 | Benchmark code block formatting broken by inline prose | 🟡 Minor | Senior Developer |
| F-09 | No TypeScript types for `/api/model/status` response | 🟡 Minor | Frontend Developer |
| F-10 | Core ML conversion handlers not implemented in frontend | 🔵 Suggestion | Frontend Developer |
| F-11 | Performance presets UI not shown in frontend section | 🔵 Suggestion | Frontend Developer |

**Severity summary:** 0 Critical, 0 Major, 8 Minor, 3 Suggestion

---

## Verdict: PASS WITH CONDITIONS

No Critical or Major findings. Eight Minor findings, three of which are code correctness issues that will cause runtime errors if not addressed before implementation (F-04 `on_progress` TypeError, F-06 missing seed, F-07 missing fast_gen guard). The remaining findings are spec clarity and completeness issues.

**Conditions for unconditional PASS:**
1. Fix the three runtime-error findings: add `on_progress` to Core ML `load_model` signature (F-04), pass `seed` to Core ML pipeline call (F-06), add `fast_gen` guard to `enable_lcm()` (F-07)
2. Fix the benchmark code block formatting so it's unambiguous which code goes in which file (F-08)

**Nice-to-have before implementation:**
3. Add `ModelStatus` TypeScript interface (F-09)
4. Move LCM toggling out of `_resolve_preset` or document the trade-off (F-01)

---

## Action Items

| Priority | Action | Finding |
|----------|--------|---------|
| 1 | Add `on_progress=None` parameter to `backend_coreml.load_model()` | F-04 |
| 2 | Pass `seed=seed` in Core ML pipeline call | F-06 |
| 3 | Add `fast_gen` check in `enable_lcm()` | F-07 |
| 4 | Fix benchmark.py code block formatting (close/reopen around prose) | F-08 |
| 5 | Add `ModelStatus` TypeScript interface and API client method | F-09 |
| 6 | Remove LCM toggling from `_resolve_preset`, make it log-only | F-01 |
| 7 | Expose `current_model_id` as public property | F-02 |
| 8 | Add preset selector dropdown to frontend section | F-11 |
| 9 | Add conversion handler implementations or pattern reference | F-10 |
| 10 | Add cross-reference for `_resolve_preset` location | F-03 |
| 11 | Add unified `/api/models/optimize-coreml` endpoint | F-05 |

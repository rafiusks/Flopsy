# Review Panel Report: Apple Silicon Performance Sprint Build Spec (v4)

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

### F-01 — `PERF_PRESETS` dict still contains `"lcm": True` for `maximum` but preset resolution ignores it

**Reviewer:** Senior Developer
**Severity:** 🔵 Suggestion

The `PERF_PRESETS` dict defines `"maximum": {"deepcache_interval": 5, "tome_ratio": 0.75, "lcm": True}` but `_resolve_preset` only logs a hint when LCM is needed and not active. The `"lcm"` key is read but never acted on beyond the log — it's dead data that could confuse a future developer who reads the dict and assumes it's fully resolved.

**Recommendation:** Either remove the `"lcm"` key from `PERF_PRESETS` and document the LCM expectation in the preset table's description column only, or rename the key to `"lcm_recommended": True` to signal it's advisory, not imperative. Cosmetic only — no runtime impact.

---

### F-02 — `_run_coreml_optimization` references `download_preconverted` from `backend_coreml` but that function is defined in Section 3h's inline code, not clearly in `backend_coreml.py`

**Reviewer:** Senior Developer
**Severity:** 🟡 Minor

Section 3e imports `from flopsy.backend_coreml import download_preconverted, has_cached_model`, but `download_preconverted()` is defined in Section 3h under the heading "Pre-converted Models on HuggingFace" with a comment saying "In download manager or backend_coreml.py." This ambiguity about which file it lives in means the import may fail if the implementer puts it in the download manager instead.

**Recommendation:** State explicitly in Section 3h: "Add to `backend_coreml.py`" (matching the import in 3e). Remove the "or download manager" option — one canonical location.

---

### F-03 — `_run_coreml_conversion` can be called directly AND through `_run_coreml_optimization` — double error handling

**Reviewer:** Senior Developer
**Severity:** 🔵 Suggestion

`_run_coreml_optimization` catches exceptions and sets status to "failed". It also calls `_run_coreml_conversion`, which has its own exception handling and also sets status to "failed". If `_run_coreml_conversion` catches an exception and sets status, then returns normally, `_run_coreml_optimization`'s try/except won't fire. But if `_run_coreml_conversion` re-raises, both handlers fire and the status gets set twice.

Not a bug (the second write wins and is the same value), but the control flow is confusing.

**Recommendation:** Either (a) have `_run_coreml_conversion` re-raise after setting status so the caller knows it failed, or (b) remove error handling from `_run_coreml_conversion` and let `_run_coreml_optimization` be the single error handler. Option (b) is cleaner since `_run_coreml_optimization` is now the main entry point.

---

### F-04 — `pollCoreMLStatus` uses `setInterval` with no cleanup on component unmount

**Reviewer:** Frontend Developer
**Severity:** 🟡 Minor

The `pollCoreMLStatus` function starts a `setInterval` that runs every 5 seconds. If the user navigates away from the model browser detail panel before conversion completes, the interval keeps running, calling `api.getCoreMLStatus()` and calling `setCoremlConverting(false)` / `setHasCoreMLCache(true)` on an unmounted component. This triggers React's "Can't perform a state update on an unmounted component" warning.

**Recommendation:** Use a `useEffect` cleanup pattern instead of raw `setInterval`:
```tsx
useEffect(() => {
  if (!coremlConverting) return;
  const interval = setInterval(async () => { /* poll logic */ }, 5000);
  return () => clearInterval(interval);
}, [coremlConverting, model.id]);
```

---

### F-05 — `engine._current_model_id` still used directly in `get_model_status` endpoint

**Reviewer:** Senior Developer
**Severity:** 🔵 Suggestion

The `/api/model/status` endpoint (Section 2e) still reads `engine._current_model_id` directly, despite the engine now exposing `engine.current_model_id` as a public property. Same for `engine._active_backend` and `engine._lcm_active`.

**Recommendation:** Update the status endpoint to use public accessors:
```python
return {
    "model_id": engine.current_model_id,
    "backend": engine.active_backend,  # add property
    "lcm_active": engine.lcm_active,   # add property
    ...
}
```
Low priority — these are all read-only accesses and the behavior is identical. But it completes the encapsulation pattern.

---

## Consensus

| ID | Finding | Severity | Owner |
|----|---------|----------|-------|
| F-01 | Dead `"lcm"` key in PERF_PRESETS dict | 🔵 Suggestion | Senior Developer |
| F-02 | `download_preconverted` file location ambiguous | 🟡 Minor | Senior Developer |
| F-03 | Double error handling in conversion flow | 🔵 Suggestion | Senior Developer |
| F-04 | `setInterval` poll leaks on component unmount | 🟡 Minor | Frontend Developer |
| F-05 | Status endpoint still uses private attributes | 🔵 Suggestion | Senior Developer |

**Severity summary:** 0 Critical, 0 Major, 2 Minor, 3 Suggestion

---

## Verdict: PASS

Two Minor findings and three Suggestions. Neither Minor finding is a runtime error — F-02 is a file placement ambiguity (easily resolved during implementation) and F-04 is a React best-practice issue (no data loss, just a console warning). The three Suggestions are code hygiene items.

This spec is ready to build. The architecture is sound, state management is consistent, APIs are well-defined with TypeScript types, and the benchmark harness uses public engine APIs. The Core ML section correctly flags its API as needing proof-of-concept validation. All major concerns from prior reviews have been resolved.

**No conditions.** Implement at will.

---

## Action Items (nice-to-have, not blocking)

| Priority | Action | Finding |
|----------|--------|---------|
| 1 | Explicitly state `download_preconverted` lives in `backend_coreml.py` | F-02 |
| 2 | Use `useEffect` cleanup for Core ML status polling | F-04 |
| 3 | Rename `"lcm"` to `"lcm_recommended"` in PERF_PRESETS or remove | F-01 |
| 4 | Consolidate error handling in conversion flow | F-03 |
| 5 | Use public properties in status endpoint | F-05 |

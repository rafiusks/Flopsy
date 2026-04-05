# Review: Implementation vs Build Spec

**Artifact:** `2026-04-04-ml-perf-design.md` (build spec) vs current codebase (main branch + ml-perf worktree)
**Date:** 2026-04-05
**Review type:** Spec-implementation conformance
**Stage:** In-progress implementation (worktree not yet merged to main)

**Panel:**

| Panelist | Focus |
|----------|-------|
| **Performance Engineer** | Memory management, CUDA/MPS optimization gaps, resolution guardrails, quantization |
| **LLM Engineer** | ML inference pipeline architecture, model dispatch, backend conformance, WebSocket transport |
| **Apple Silicon Engineer** | Metal/MPS behavior, unified memory, MLX backend, Core ML considerations |

**Codebase state:** The implementation lives in two places — `main` branch (deployed) and `.worktrees/ml-perf/` (development). The worktree contains the bulk of the spec implementation. This review covers both.

---

## Findings

### 🔴 F-01 — Spec recommends SDPA on MPS; implementation correctly avoids it (SPEC BUG)

**Reviewer:** Apple Silicon Engineer
**Severity:** 🔴 Critical

The spec (Section 5, `_apply_mps_optimizations`) enables SDPA via `AttnProcessor2_0` on MPS:

```python
# FROM SPEC — DANGEROUS
denoiser.set_attn_processor(AttnProcessor2_0())
logger.info("MPS: SDPA attention enabled")
```

The worktree implementation correctly **skips SDPA entirely** on MPS (backend_diffusers.py:174-193), with a clear comment explaining why: on <32 GB Macs, SDPA's full attention matrix exceeds Metal buffer limits, causing a hard crash. Instead, it keeps sliced attention with float32 upcasting.

**Impact:** If CC follows the spec literally, DreamShaper 8 (and any SD 1.5/SDXL model) will crash on most Apple Silicon Macs.

**Action:** Update spec Section 5 `_apply_mps_optimizations` to match the worktree: remove `AttnProcessor2_0`, add float32 upcast loop on `denoiser.modules()`. The implementation is correct; the spec is wrong.

---

### 🔴 F-02 — Spec uses static VRAM for Diffusers load; worktree uses live memory (SPEC BUG)

**Reviewer:** Performance Engineer
**Severity:** 🔴 Critical

The spec (Section 6, `load_model`) passes `self.profile.best_vram_mb` to the Diffusers backend:

```python
# FROM SPEC — STALE
self._diff_state = backend_diffusers.load_model(
    ...
    vram_mb=self.profile.best_vram_mb,  # ← boot-time static value
)
```

The worktree (engine.py:235-236) correctly uses live available memory:

```python
import psutil
available_mb = psutil.virtual_memory().available // (1024 * 1024)
```

This is the exact pattern already used by the MLX backend's `choose_quantization()`, and it's what prevents the MPS OOM crash we debugged yesterday. On a 24 GB Mac with Chrome eating 8 GB, `best_vram_mb` reports 24576 while `available` reports ~14000 — a 10 GB difference that determines which optimization tier fires.

**Impact:** Following the spec's static value will cause OOM on any Apple Silicon Mac running typical desktop workloads.

**Action:** Update spec Section 6 to use `psutil.virtual_memory().available` with a comment explaining why. The spec's MLX section already does this correctly (Section 4, `choose_quantization`); the Diffusers path should match.

---

### 🟠 F-03 — Spec contradicts itself on CPU offloading for MPS

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟠 Major

Spec Section 5 comment says: "Apple Silicon unified memory: CPU offloading is pointless (shared memory)." But the code block below it still has:

```python
if device == "mps":
    pipeline = pipeline.to(device)
    if vram_mb < 10000:
        pipeline.enable_attention_slicing()
        ...
elif device == "cuda":
    if vram_mb < 4000:
        pipeline.enable_sequential_cpu_offload()  # ← This also fires for MPS if vram_mb < 4000
```

The `elif` chain means MPS won't hit the CPU offload path in the spec's version, but the structural intent is unclear. The worktree is cleaner — it has an explicit `if device == "mps":` block that never CPU offloads, then a separate `elif` for CUDA.

**Impact:** The spec's memory tier logic for MPS uses a 10000 MB threshold, but on a 24 GB Mac with live available memory of ~14 GB, slicing would be skipped. The worktree unconditionally enables slicing on MPS regardless of available memory — which is safer since the "available" number doesn't account for the memory the model is about to consume.

**Action:** Update spec Section 5 `load_model` to match the worktree: MPS always gets `pipeline.to(device)` + unconditional VAE tiling + attention slicing + VAE slicing. No threshold checks. No CPU offloading.

---

### 🟠 F-04 — Frontend entirely unaware of new backend architecture

**Reviewer:** LLM Engineer
**Severity:** 🟠 Major

The spec defines extensive frontend changes across Sections 9, 10, and 11:

- `GenerateResponse` gains `iterations_per_second`, `peak_memory_mb`, `backend_name`
- New `useGenerate` WebSocket hook with progress, cancel, preview
- Generation UI with progress bar, it/s display, backend badge, cancel button

**Main branch status:**
- `api.ts` `GenerateResponse`: Missing all three new fields
- `useBackend.ts` `useGenerate()`: HTTP-only, no progress, no cancel, no preview
- No WebSocket types (`GenerationEvent` union) exist anywhere
- No progress bar or cancel button in GenerateView

**Worktree status:**
- `server.py`: `GenerateResponse` updated with new fields ✅
- Frontend files: **Not updated** — worktree only touched backend files

**Impact:** Even after merging ml-perf, the frontend will display the old UI with no progress feedback, no metrics, and no cancel support. The WebSocket endpoint exists but nothing connects to it.

**Action:** This is Phase 2 work per the spec's implementation order. Frontend needs: updated `GenerateResponse` interface in `api.ts`, new `useGenerate.ts` hook (spec Section 10), progress bar + cancel in GenerateView (spec Section 11). Should be implemented before merge or immediately after.

---

### 🟠 F-05 — Resolution guardrails implemented beyond spec (SPEC GAP)

**Reviewer:** Performance Engineer
**Severity:** 🟠 Major (spec gap, implementation is ahead)

The spec has **no resolution guardrails section**. This was identified as a gap in our previous session. The worktree has gone ahead and implemented them:

```python
# worktree engine.py:27-32
RESOLUTION_LIMITS = {
    "sd":   {"native": 512,  "max": 768},
    "sdxl": {"native": 1024, "max": 1536},
    "sd3":  {"native": 1024, "max": 1536},
    "flux": {"native": 1024, "max": 1536},
}
```

Plus clamping in `generate()` (lines 264-276) that logs a warning and clamps width/height to `max`.

This directly solves yesterday's DreamShaper 8 OOM at 1024×1024 (SD 1.5 designed for 512, max 768).

**Impact:** The spec doesn't document this, so any re-implementation from spec alone would miss it. Also, the frontend has no corresponding UI — no aspect ratio presets filtered by model type, no warning when exceeding native resolution.

**Action:** Add a new Section 11b to the spec documenting `RESOLUTION_LIMITS`, the clamping logic, and the frontend aspect ratio presets (already sketched in IDEADUMP). The worktree implementation is solid; the spec needs to catch up.

---

### 🟠 F-06 — WebSocket adds "loading" and "generating" message types not in spec protocol

**Reviewer:** LLM Engineer
**Severity:** 🟠 Major

The spec's WebSocket protocol (Section 8) defines these server→client message types: `started`, `step`, `complete`, `error`, `cancelled`.

The worktree implementation adds two undocumented types:

```python
# worktree server.py:286-293
await websocket.send_json({"type": "loading", "message": f"Loading {gen_req.model_id}..."})
# ...
await websocket.send_json({"type": "generating"})
```

These are sent when the model needs to be loaded before generation starts. The frontend `useGenerate` hook (spec Section 10) doesn't handle these types in its `switch` statement.

**Impact:** If the frontend is implemented from spec, it'll silently ignore `loading` and `generating` messages. The user will see no feedback during model loading (which can take 30-60 seconds). Not a crash, but a significant UX gap.

**Action:** Add `loading` and `generating` to the spec's message protocol and update the `useGenerate` hook's switch statement to handle them (show "Loading model..." state).

---

### 🟡 F-07 — `_detect_pipeline_type` ordering differs between spec and implementation

**Reviewer:** LLM Engineer
**Severity:** 🟡 Minor

Spec Section 3 checks in this order: featured models registry → local model_index.json → heuristic.

Worktree engine.py:152-188 checks: local model_index.json → featured models → heuristic.

The worktree order is better — `model_index.json` is the authoritative source for an already-downloaded model, and it avoids a false match if the featured registry has stale metadata.

**Action:** Flip the order in spec Section 3 to match the worktree: local first, featured second.

---

### 🟡 F-08 — MLX model map expanded beyond spec

**Reviewer:** LLM Engineer
**Severity:** 🟡 Minor

Spec Section 4 `MFLUX_MODEL_MAP` has 2 entries (schnell, dev). Worktree has 4 (adds flux2_klein_4b, flux2_klein_9b). The worktree also has a `_MODEL_CLASSES` dict for dynamic model class loading that doesn't appear in the spec.

**Impact:** Low — more models is better. But the spec's `MODEL_SIZES_MB` only has entries for schnell and dev, so unknown models fall back to 22500 MB. The worktree adds entries for the klein variants (12000 and 18000).

**Action:** Update spec Section 4 to include the klein variants and `_MODEL_CLASSES` pattern.

---

### 🟡 F-09 — `torch.mps.empty_cache()` missing from main branch unload

**Reviewer:** Apple Silicon Engineer
**Severity:** 🟡 Minor

Main branch `engine.py:293-300` only calls `torch.cuda.empty_cache()` on CUDA unload. MPS unload does nothing to release Metal memory. The spec and worktree both correctly call `torch.mps.empty_cache()`.

**Impact:** Memory leak on Apple Silicon when cycling models. Each unload→reload accumulates stale Metal allocations until macOS eventually reclaims them under pressure.

**Action:** Already fixed in worktree. Will resolve on merge.

---

### 🟡 F-10 — Preview proxy security constraints not enforced in implementation

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

Spec Section 12a defines strict preview proxy constraints: HTTPS-only, domain allowlist (huggingface.co, image.civitai.com, cdn.civitai.com), 2 MB max, 5s timeout, no redirects to non-allowlisted domains, shared `aiohttp.ClientSession`, `Semaphore(3)`.

Main branch `server.py:462-482` implementation:
- Uses `ssl=False` on the connector (disables TLS verification entirely)
- No domain allowlist check
- No response size limit (reads entire response with `resp.read()`)
- Timeout is 15s (spec says 5s)
- Creates a new `ClientSession` per request (no shared session)
- No semaphore limiting concurrent fetches
- No redirect policy

**Impact:** SSRF risk is low in a local desktop app (no untrusted users), but the implementation diverges significantly from the spec's security model. The `ssl=False` is particularly concerning — it means preview images could be MITMed.

**Action:** Implement the spec's security constraints. At minimum: remove `ssl=False`, add domain allowlist, cap response size at 2 MB, reduce timeout to 5s.

---

### 🟡 F-11 — `sources.py` uses `PipelineType` enum but spec uses `pipeline_type: str`

**Reviewer:** LLM Engineer
**Severity:** 🟡 Minor

Spec Section 13 adds `pipeline_type: str = "sd"` to `RemoteModel`. The worktree has two different fields:
- `pipeline_type: PipelineType = PipelineType.TEXT2IMG` (existing enum for text2img/img2img/etc.)
- `arch: str = "sd"` (new field for sd/sdxl/sd3/flux)

The spec conflates these. The worktree correctly separates "what kind of task" (pipeline_type) from "what architecture" (arch). But the engine's `_detect_pipeline_type` method checks `fm.arch`, not `fm.pipeline_type`.

**Impact:** Naming confusion if someone implements from spec — they'll add a `pipeline_type: str = "sd"` field that collides with the existing `PipelineType` enum.

**Action:** Update spec to use `arch: str = "sd"` to match the worktree's naming, and document the distinction.

---

### 🟡 F-12 — Model-not-downloaded guard only on Diffusers path

**Reviewer:** Performance Engineer
**Severity:** 🟡 Minor

Spec Section 6 has the `Path(model_path).exists()` guard before *both* backend paths. Worktree engine.py:218-222 only guards the Diffusers path. The MLX path doesn't check — if the model files are missing, mflux will fail with an opaque error.

**Action:** Move the guard before the `_use_mlx()` check, matching the spec.

---

### 🔵 F-13 — No macOS memory pressure monitoring

**Reviewer:** Apple Silicon Engineer
**Severity:** 🔵 Suggestion

Neither spec nor implementation monitors macOS memory pressure. On Apple Silicon, the system can enter memory pressure states (normal → warn → critical) that cause aggressive page-outs. Subscribing to `dispatch_source_create(DISPATCH_SOURCE_TYPE_MEMORYPRESSURE)` or polling `/proc/memory_pressure` equivalent could let the engine proactively reduce quality or warn the user before a crash.

**Action:** Consider for a future iteration. Would pair well with the resolution guardrails — under memory pressure, automatically suggest lower resolution or offer to unload the model.

---

### 🔵 F-14 — No warmup pass metrics or user feedback

**Reviewer:** Performance Engineer
**Severity:** 🔵 Suggestion

The spec's warmup pass (Section 5, `_warmup`) runs a 1-step throwaway generation after torch.compile. This can take 30-60 seconds on first load. Neither spec nor implementation sends any feedback to the user during this phase.

The WebSocket `loading` message (F-06) partially addresses this, but the warmup happens inside `backend_diffusers.load_model()` which doesn't have access to the WebSocket. The `on_progress` callback exists but isn't wired through to the warmup.

**Action:** Wire `on_progress` through to the warmup phase so the frontend can show "Compiling model (one-time)..." during the first load.

---

### 🔵 F-15 — `precomputed_variants` only covers SD 1.5

**Reviewer:** LLM Engineer
**Severity:** 🔵 Suggestion

The worktree adds `precomputed_variants` to SD 1.5 (the model with the broken variant detection). Other featured models with non-standard repo layouts (DreamShaper, Anything V3, some Civitai models) could also benefit from precomputed variants to avoid slow/broken repo scanning.

**Action:** Audit all 11 featured models and add `precomputed_variants` where `list_variants()` returns empty or incorrect results.

---

## Summary

| Severity | Count | Resolved |
|----------|-------|----------|
| 🔴 Critical | 2 | 0 (spec bugs — implementation is correct, spec needs update) |
| 🟠 Major | 4 | 0 |
| 🟡 Minor | 6 | 1 (F-09 fixed in worktree, awaiting merge) |
| 🔵 Suggestion | 3 | 0 |
| **Total** | **15** | **1** |

## Verdict: REVISE AND RESUBMIT

Two Critical findings (both are spec bugs where the implementation is actually correct) plus four Major findings including a full frontend gap and undocumented protocol changes.

**Key theme:** The worktree implementation has diverged from the spec in several places where the *implementation is better than the spec*. This is normal for active development, but the spec needs to be updated to match before it can serve as the authoritative reference for CC.

### What to fix before using the spec as a build reference:

1. **F-01:** Replace spec's MPS SDPA code with float32 upcast pattern from worktree
2. **F-02:** Replace `self.profile.best_vram_mb` with live `psutil` reading in Diffusers load path
3. **F-03:** Rewrite MPS memory tier to unconditional slicing (no threshold, no CPU offload)
4. **F-05:** Add resolution guardrails section to spec
5. **F-06:** Add `loading`/`generating` message types to WebSocket protocol
6. **F-11:** Rename `pipeline_type` to `arch` in RemoteModel additions

### What to implement next:

7. **F-04:** Frontend updates (api.ts types, useGenerate hook, progress UI) — this is the biggest gap between spec and working software

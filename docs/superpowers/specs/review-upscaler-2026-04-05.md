# Review: Image Upscaler & Face Restoration Build Spec

**Panel:** Senior Developer, Performance Engineer, Apple Silicon Engineer
**Review mode:** Deep review loop (5 rounds)
**Date:** 2026-04-05
**Artifact:** `2026-04-05-upscaler.md`

This review covers the full spec (Phases 1-5): Real-ESRGAN and SwinIR upscaling, GFPGAN face restoration, facexlib model management, and the one-click enhance pipeline.

---

## Loop Progression

| Round | Verdict | Critical | Major | Minor | Suggestion |
|-------|---------|----------|-------|-------|------------|
| 1 | REVISE AND RESUBMIT | 0 | 2 | 3 | 0 |
| 2 | REVISE AND RESUBMIT | 0 | 1 | 3 | 0 |
| 3 | PASS WITH CONDITIONS | 0 | 0 | 2 | 1 |
| 4 | Near-PASS | 0 | 0 | 4 | 0 |
| 5 | **PASS** | 0 | 0 | 0 | 0 |

---

## Final Review (Round 5)

### Senior Developer

**Research context:**
- GFPGANer accepts `model_rootpath` parameter (PR #625) to redirect facexlib's detection model path — confirmed in source.
- RealESRGANer's `outscale` parameter applies LANCZOS4 resampling after full native-scale (4x) inference — no compute saving for 2x requests. A dedicated `RealESRGAN_x2plus` model exists for true 2x efficiency.
- Pydantic v2 `@model_validator(mode="after")` is the correct pattern for cross-field validation (e.g., rejecting both skip flags).
- GFPGANer's `weight` parameter works as documented: blends restored output with original (0.0=original, 1.0=fully restored).

**Findings:** None. The API contract is clean: Pydantic models on all five endpoints (upscale, upscale/models, face-restore, face-restore/models, enhance), path validation shared via `ALLOWED_IMAGE_DIRS`, consistent error handling. The `model_rootpath` parameter is correctly used. The `_download_file` helper is properly factored with a pragmatic note about duplication. Cross-field validation on `EnhanceRequest` uses `model_validator` correctly. All field validators (scale, model, weight, path) are present and consistent across endpoints.

### Performance Engineer

**Research context:**
- No published GFPGAN benchmarks on Apple Silicon MPS. Estimate 2-5s per face based on model size and comparable GAN workloads.
- Tile size 400px is a reasonable default for 24GB unified memory Macs with a diffusion model loaded.
- facexlib detection model (RetinaFace ResNet50) is ~110MB on disk; inference memory footprint is input-size dependent but low relative to the restoration model.

**Findings:** None. The `outscale=2` documentation now correctly states that full 4x is computed internally — no misleading performance claims. Memory management includes `check_enhance_memory()` for pre-flight validation before the enhance pipeline, and the pre-generation unload covers both upscaler and face restorer. The `use_bg_upsampler=False` flag in the enhance pipeline correctly prevents the double-upscale bug (GFPGAN background upscale + explicit upscale step). Per-step timing in `EnhanceResponse` gives actionable data for profiling.

### Apple Silicon Engineer

**Research context:**
- `PYTORCH_ENABLE_MPS_FALLBACK=1` has known limitations: performance penalty from MPS↔CPU data transfer, incomplete coverage (some ops still fail), potential correctness issues.
- MPS FP16 for GAN models (GFPGAN, Real-ESRGAN) carries NaN risk. FP32 is the safe default.
- `torch.mps.synchronize()` is necessary for accurate timing but should be minimized in hot paths.

**Findings:** None. The MPS fallback env var documentation now includes comprehensive caveats: process-wide scope, performance overhead, incomplete op coverage, and a mitigation path. FP32 is correctly defaulted on MPS for both upscaler and face restorer. `torch.mps.synchronize()` is used only at measurement boundaries (before/after inference), not per-operation. Warm-up inference on model load correctly triggers Metal shader compilation for both Real-ESRGAN (64×64) and GFPGAN (256×256).

---

## Consensus

All three panelists agree: the full spec (Phases 1-5) is ready to build. The Phase 5 enhance pipeline integrates cleanly with the established patterns, and the two promoted Known Limitations (facexlib model management, processing order) are now concrete, well-specified features.

The key issues caught during the review cycle were:

1. A factual error about `outscale=2` efficiency that would have created misleading performance expectations.
2. A double-upscale bug in the enhance pipeline where GFPGAN's `bg_upsampler` would have conflicted with the explicit upscale step.
3. Missing cross-field validation that would have allowed a no-op API call (both steps skipped).

All were resolved cleanly without architectural changes.

**Verdict: PASS**

---

## What Changed Along the Way

### Round 1 Fixes

1. **`outscale=2` misleading documentation (Major).** The spec claimed RealESRGANer's `outscale` parameter "avoids computing full 4x" for 2x requests. Research confirmed this is false — the model always computes at native scale (4x) then applies LANCZOS4 resampling. Fixed all occurrences: docstring, inline comment, and testing checklist. Added note about `RealESRGAN_x2plus` for true 2x efficiency.

2. **EnhanceRequest missing cross-field validation (Major).** Both `skip_face_restore` and `skip_upscale` could be True simultaneously, producing a no-op API call with no error. Added `@model_validator(mode="after")` to reject this combination with a clear error message. Updated import to include `model_validator`.

3. **`rootpath` → `model_rootpath` (Minor).** Research confirmed the GFPGANer parameter is `model_rootpath` (PR #625), not `rootpath`. Fixed in code, comments, implementation order, and testing checklist.

4. **Download logic duplication (Minor).** Both `upscaler.py` and `face_restore.py` had identical download logic. Extracted `_download_file()` in upscaler.py matching the face_restore.py pattern, with `_ensure_model_downloaded` as a thin wrapper. Kept modules self-contained with a note about future extraction.

5. **`PYTORCH_ENABLE_MPS_FALLBACK` risks under-documented (Minor).** Expanded the env var comment to document three specific caveats: process-wide scope affecting all MPS ops, MPS↔CPU transfer overhead, and incomplete op coverage. Added mitigation path (scope narrowly if it causes regressions).

### Round 2 Fixes

6. **Double-upscale bug in enhance pipeline (Major).** `engine.restore_faces()` sets `bg_upsampler` to the loaded Real-ESRGAN model. In the enhance pipeline, this caused GFPGAN to upscale the background, then step 2 upscaled again. Fixed by adding `use_bg_upsampler: bool = True` parameter to `engine.restore_faces()`, set to `False` in the enhance endpoint. Used `functools.partial` for clean argument passing.

7. **EnhanceRequest missing model validators (Minor).** `upscaler_model` and `face_model` fields accepted any string. Added `@field_validator` for both, plus `face_weight` validation (0.0-1.0).

8. **Missing `time` import in enhance endpoint (Minor).** Added `import time` to the endpoint function body.

9. **Enhance endpoint hardcoded `only_center_face=False` (Minor).** Added `only_center_face` field to `EnhanceRequest` and passed through to the face-restore step. Updated frontend `enhanceImage` options to include `onlyCenterFace`.

### Round 3 Fixes

10. **Enhance pipeline missing memory pressure check (Minor).** Testing checklist required it but no code existed. Added `check_enhance_memory()` method to the engine that estimates combined model footprint and raises `RuntimeError` if insufficient memory. Called before acquiring the inference lock.

11. **Positional arg fragility (Minor).** `run_in_executor` calls used bare positional args including the new `use_bg_upsampler=False`. Replaced with `functools.partial` for named-parameter clarity in both face-restore and upscale steps.

12. **EnhanceResponse missing model names (Suggestion).** Frontend couldn't show which models were used. Added `face_model_used` and `upscaler_model_used` fields to `EnhanceResponse` and `EnhanceResult` TypeScript interface.

### Round 4 Fixes

13. **Implementation order used old `rootpath` naming (Minor).** Updated Phase 4 step 14 to say `model_rootpath`.

14. **Testing checklist path and parameter inconsistencies (Minor).** Fixed `~/.flopsy/models/face/` → `~/.flopsy/models/face_restore/` and `rootpath` → `model_rootpath`.

15. **Enhance UI missing error display (Minor).** Added `{enhanceError && ...}` JSX block matching the pattern used by upscale and face-restore error displays.

### Carried Forward from Previous Reviews (Phases 1-4)

All prior fixes remain intact: path traversal protection, output size cap with `native_scale` awareness, FP16 safety defaults, SwinIR tiling with window padding, Real-ESRGAN native outscale for 2x (now correctly documented as non-optimizing), auto-upscale error isolation, `bg_upsampler` set-at-enhance-time pattern, facexlib detection model pre-download with `model_rootpath`, BGR shape validation, MAX_FACES advisory cap, and all MPS-specific timing and memory patterns.

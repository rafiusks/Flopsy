# Z Image Turbo Integration

**Date:** 2026-04-06
**Scope:** Engine dispatch, MLX backend, Diffusers backend, model registry, pipeline type detection
**Goal:** Add Z Image Turbo (Tongyi-MAI/Z-Image-Turbo) as a supported model, generating on Apple Silicon via MLX/mflux and on CUDA via Diffusers with 12 GB VRAM as the target floor.

---

## Background

Z Image Turbo is a 6B-parameter single-stream DiT (Diffusion Transformer) from Alibaba/Tongyi-MAI, distilled for 8-step generation (9 pipeline steps = 8 DiT forward passes). Apache 2.0 license.

**Architecture components (per model_index.json):**
- `ZImageTransformer2DModel` — S3-DiT (Scalable Single-Stream DiT), 3840 hidden dim, 30 layers, 30 attention heads (~5.5 GB bf16)
- `Qwen2Tokenizer` + `Qwen3Model` text encoder — 4 billion parameters, 36 layers, 2560 hidden dim, 152K vocab (~7 GB bf16 in VRAM). Note: tokenizer is **Qwen2Tokenizer** (not Qwen3), though the text encoder model class is Qwen3Model.
- `AutoencoderKL` VAE — 16 latent channels (~335 MB), uses Flux VAE architecture
- `FlowMatchEulerDiscreteScheduler`

**Total weights:** ~12 GB on disk in bf16. Runtime VRAM ~14-16 GB (weights + activations + KV cache). Does not fit on 12 GB VRAM cards without quantization or offloading.

**Key behavioral similarities to FLUX schnell (both are distilled models):**
- Caller should pass `guidance_scale=0.0` — distilled via Decoupled-DMD, no classifier-free guidance at inference. Note: the `ZImagePipeline` class itself defaults `guidance_scale=5.0` (for the non-turbo base model), so the caller must explicitly pass 0.0 for Turbo.
- `negative_prompt` is accepted by the pipeline but has no effect when `guidance_scale=0` — the pipeline's `do_classifier_free_guidance` returns `False`, so negative embeddings are never computed. No error or warning is raised; the parameter is simply ignored.
- Trained resolution: 1024×1024, max safe: 1536
- Scheduler: FlowMatchEulerDiscreteScheduler (same family as FLUX)
- Text encoder is Qwen3Model (tokenizer: Qwen2Tokenizer), not T5/CLIP — much larger vocab (~152K), different tokenizer, and significantly larger (~7 GB vs T5-XXL ~9 GB)
- Official inference dtype: `torch.bfloat16` (not fp16). MPS dtype selection may need special handling.

**ZImagePipeline `__call__` defaults (from diffusers source):**
- `guidance_scale=5.0` (for base model; Turbo callers override to 0.0)
- `num_inference_steps=50` (for base model; Turbo callers override to 9)
- `cfg_normalization=False`, `cfg_truncation=1.0` (advanced CFG features for base model)
- `max_sequence_length=512`

---

## Integration Strategy

Two paths, matching Flopsy's existing triple-backend dispatch:

### Path 1: MLX via mflux (Apple Silicon — Primary)

mflux already supports Z Image Turbo natively. The existing `choose_quantization()` logic handles memory automatically:
- 32 GB Mac → bf16 (no quantization)
- 16 GB Mac → q8 (~6 GB weights, comfortable)
- 8 GB Mac → q4 (~3-4 GB weights, tight but functional)

**Changes required:**

`backend_mlx.py` — Add model map entry and size estimate:

```python
# In MFLUX_MODEL_MAP:
"Tongyi-MAI/Z-Image-Turbo": "z_image_turbo",

# In MODEL_SIZES_MB:
# This is the VALUE used by choose_quantization() to estimate runtime memory.
# choose_quantization() computes runtime_fp16 = model_size_mb * 2.
# Z Image Turbo bf16 weights are ~12 GB, runtime is ~18 GB (weights + activations + KV).
# Using 12000 means runtime_fp16 = 24000, which is conservative but safe.
# On a 32 GB Mac (usable ≈ 28 GB), this correctly selects bf16 (28 GB > 24 GB).
# On a 16 GB Mac (usable ≈ 12 GB), this correctly selects q8 (12 GB > 12 GB runtime_q8).
"z_image_turbo": 12000,

# In NO_CFG_MODELS:
NO_CFG_MODELS = {"schnell", "z_image_turbo"}

# In _MODEL_CLASSES:
# mflux CLI uses ZImage from mflux.models.z_image.variants.z_image
# (verified from z_image_turbo_generate.py source code).
# The public convenience API exports ZImageTurbo from mflux.models.z_image,
# but the internal class used with ModelConfig is ZImage.
"z_image_turbo": ("mflux.models.z_image.variants.z_image", "ZImage"),
```

**Note on class path:** Two import paths exist in mflux:
- **Public API:** `from mflux.models.z_image import ZImageTurbo` (convenience wrapper)
- **Internal (used by CLI):** `from mflux.models.z_image.variants.z_image import ZImage` with `ModelConfig.z_image_turbo()`

Flopsy's `_MODEL_CLASSES` uses the internal path for dynamic import (same pattern as FLUX models). The `ModelConfig.z_image_turbo()` config is what distinguishes Turbo from the base Z-Image model — both use the `ZImage` class.

**Guidance handling:** Z Image Turbo is a distilled model (Decoupled-DMD) and uses `guidance_scale=0.0` at inference. It MUST be added to `NO_CFG_MODELS`. The existing `generate()` logic already omits `guidance` for NO_CFG models, so this correctly suppresses guidance for Z Image Turbo.

**Pre-quantized MLX weights:** `filipstrand/Z-Image-Turbo-mflux-4bit` is available on HuggingFace. On 8 GB Macs, this avoids downloading the full bf16 weights (~12 GB) only to quantize at load time. Consider adding a MFLUX_MODEL_MAP entry for the 4-bit variant in a follow-up, or letting mflux handle it via its `--model` flag which accepts HF repo paths directly.

### Path 2: Diffusers (CUDA — Fallback)

`AutoPipelineForText2Image.from_pretrained()` resolves `ZImagePipeline` automatically from `model_index.json`. No custom pipeline class needed.

**12 GB VRAM strategies (in preference order):**

1. **FP8 pre-quantized variant** (`drbaph/Z-Image-Turbo-FP8`): ~6 GB weights. Fits comfortably on 12 GB with room for VAE + activations. Download this as the default variant for CUDA users.

2. **bf16 + `enable_model_cpu_offload()`**: Full precision weights, offloaded layer-by-layer to CPU during forward pass. Works on 12 GB (peak ~7-8 GB GPU) but ~2× slower due to CPU↔GPU transfers. **Note:** Flopsy's existing memory tier logic in `load_model()` uses `vram_mb` thresholds for offloading decisions. The current `vram_mb < 4000` threshold triggers `sequential_cpu_offload` — too aggressive for 12 GB. For Z Image Turbo on CUDA 12 GB without FP8, `enable_model_cpu_offload()` (not sequential) should be used. This requires either: (a) a pipeline-type-aware memory tier, or (b) recommending FP8 as the only 12 GB path and documenting bf16+offload as manual-only.

3. **bf16 with no offloading**: Requires ≥16 GB VRAM. Only viable on 3090/4090/A6000 and above.

**Changes required:**

`backend_diffusers.py` — Pipeline type detection and generation args:

```python
# In load_model(), pipeline class name detection (around line 493):
elif "ZImage" in pipeline_class:
    detected_type = "zimage"
```

**Generation args:** No new branch needed in `backend_diffusers.py`'s `generate()`. The `fast_gen=True` flag in FEATURED_MODELS causes `engine.py`'s fast-gen override to force `guidance_scale=0.0` and drop `negative_prompt` BEFORE dispatching to the backend. The backend receives already-correct args. However, as a safety net, the `"zimage"` pipeline type should be handled like `"flux"` in the existing generate switch — both are flow-matching DiT models:

```python
# In generate(), add zimage handling AFTER the existing flux branch (around line 593):
# IMPORTANT: Do NOT merge with the flux branch — FLUX has per-model guidance
# (schnell=0.0, dev=3.5) that must be preserved. Z Image Turbo always uses 0.0.
elif state.pipeline_type == "zimage":
    pipe_kwargs["guidance_scale"] = 0.0
    # Z Image Turbo does not use negative_prompt (distilled, no CFG)
```

This ensures correct behavior even if someone loads Z Image Turbo outside the FEATURED_MODELS path (e.g., via manual HF download where fast_gen metadata isn't available). The existing FLUX branch remains unchanged — its per-model guidance logic (schnell=0 vs dev=3.5) is not affected.

**Scheduler note:** The `_apply_optimal_scheduler()` call in `load_model()` currently skips only `"flux"`. This must be extended to also skip `"zimage"`:

```python
# Around line 515:
if detected_type not in ("flux", "zimage"):
    _apply_optimal_scheduler(pipeline)
```

**Optimization compatibility:**
- DeepCache: **No** — requires UNet architecture, Z Image uses DiT transformer. **IMPORTANT: The existing code at line 539 of `backend_diffusers.py` calls `_apply_deepcache(state)` with NO pipeline type guard. This is also a latent bug for FLUX — it hasn't crashed because FLUX uses the MLX path on Apple Silicon, but would crash on a CUDA system dispatching FLUX through Diffusers.** Fix: wrap both calls at lines 539-540 in a type guard:

```python
# Lines 537-542 of backend_diffusers.py — replace unconditional calls:
# DeepCache + ToMe — skip for DiT architectures (no UNet).
# DeepCacheSDHelper crashes (not just skips) when pipeline has no 'unet' attribute.
if detected_type not in ("flux", "zimage"):
    _apply_deepcache(state, cache_interval=3)
    _apply_tome(state, ratio=0.4)
```
- ToMe (tomesd): **No** — current tomesd patches SD/SDXL UNet attention only. The `_apply_tome()` function already has a FLUX skip at line 375; extend it to also skip zimage. This is defense-in-depth (the outer guard above is the primary fix):

```python
# In _apply_tome() — extend the skip check:
if state.pipeline_type in ("flux", "zimage"):
    logger.info("Token merging skipped (not compatible with DiT architectures)")
    return
```
- LCM-LoRA: **No** — no LCM adapter exists for Z Image.
- torch.compile: **Yes** — works on the transformer block (CUDA only).
- TAESD preview: **No** — TAESD is trained on SD/SDXL latent space (4 channels). Z Image uses 16-channel VAE.

---

## engine.py Changes

### Resolution Limits

```python
RESOLUTION_LIMITS = {
    "sd":     {"native": 512,  "max": 768},
    "sdxl":   {"native": 1024, "max": 1536},
    "sd3":    {"native": 1024, "max": 1536},
    "flux":   {"native": 1024, "max": 1536},
    "zimage": {"native": 1024, "max": 1536},  # NEW
}
```

### Pipeline Type Detection

```python
# In _detect_pipeline_type(), after the model_index.json check:
if "ZImage" in cls:
    return "zimage"
```

And in the heuristic fallback:

```python
if "zimage" in mid or "z-image" in mid:
    return "zimage"
```

### Fast-gen Override

Z Image Turbo IS a `fast_gen` model. Like SDXL Turbo and Lightning, it is distilled for few-step generation with no classifier-free guidance. The existing fast-gen override in `engine.py` (`if is_fast_gen or self._lcm_active`) correctly forces `guidance_scale=0.0`, drops `negative_prompt`, and clamps steps to 8 — all of which match Z Image Turbo's requirements. Set `fast_gen=True` in the FEATURED_MODELS entry.

**Step clamping — RESOLVED:** The fast-gen path clamps `steps > 8` to 8, but Z Image Turbo's official recommendation is 9 steps (= 8 DiT forward passes). The fix: make the clamp pipeline-type-aware. In `engine.py`'s fast-gen override block, after the existing `if request.steps > 8` clamp, add a zimage-specific override:

```python
if is_fast_gen or self._lcm_active:
    request.guidance_scale = 0.0
    request.negative_prompt = ""
    # Pipeline-type-aware step clamp: zimage uses 9 steps (8 DiT forwards)
    pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
    max_fast_steps = 9 if pipeline_type == "zimage" else 8
    if request.steps > max_fast_steps:
        logger.info(f"Fast-gen model: clamping steps from {request.steps} to {max_fast_steps}")
        request.steps = max_fast_steps
```

This preserves the existing clamp=8 for SDXL Turbo/Lightning while allowing zimage's 9-step default to pass through.

### Dispatch Path

No new backend needed. The existing dispatch order handles it:

1. `_use_mlx()` → checks `MFLUX_MODEL_MAP` → **matches** (Apple Silicon)
2. `_use_coreml()` → checks `has_cached_model()` → **no match** (Core ML can't run DiT)
3. Diffusers fallback → **loads ZImagePipeline** (CUDA/CPU)

---

## sources.py Changes

### Featured Models Entry

```python
RemoteModel(
    id="Tongyi-MAI/Z-Image-Turbo",
    name="Z Image Turbo",
    description="6B DiT distilled for 8-step generation. #1 open-source on AI Arena. No negative prompts (distilled).",
    source=ModelSource.FEATURED,
    author="Tongyi-MAI",
    likes=0, downloads=0,  # Update with real numbers at implementation time
    tags=["zimage", "fast", "high-quality", "dit", "distilled"],
    min_vram_mb=6000,        # FP8 variant on CUDA; q4 on MLX
    recommended_vram_mb=16000,
    default_width=1024, default_height=1024, default_steps=9,           # 9 pipeline steps = 8 DiT forward passes (official recommendation)
    size_mb=12000,           # bf16 on-disk
    is_featured=True, featured_badge="New",
    arch="zimage",
    fast_gen=True,           # Distilled model: guidance_scale=0, no negative prompt, ≤8 steps
    default_guidance_scale=0.0,
    min_steps=4, max_steps=12,
),
```

### FP8 Variant Entry (CUDA Users)

```python
RemoteModel(
    id="drbaph/Z-Image-Turbo-FP8",
    name="Z Image Turbo (FP8)",
    description="FP8 quantized Z Image Turbo. Half the VRAM, 30% faster than bf16. Recommended for 12 GB GPUs.",
    source=ModelSource.FEATURED,
    author="drbaph",
    tags=["zimage", "fast", "quantized", "distilled"],
    min_vram_mb=6000,
    recommended_vram_mb=8000,
    default_width=1024, default_height=1024, default_steps=9,           # 9 pipeline steps = 8 DiT forward passes (official recommendation)
    size_mb=6500,
    is_featured=True, featured_badge="12 GB Ready",
    arch="zimage",
    fast_gen=True,           # Same distilled behavior as bf16 variant
    default_guidance_scale=0.0,
    min_steps=4, max_steps=12,
),
```

---

## Memory Strategy Summary

| Hardware | Path | Precision | Weights | Runtime Est. | Fits? |
|----------|------|-----------|---------|-------------|-------|
| Mac 32 GB | MLX/mflux | bf16 | ~12 GB | ~18 GB | Yes |
| Mac 16 GB | MLX/mflux q8 | int8 | ~6 GB | ~10 GB | Yes |
| Mac 8 GB | MLX/mflux q4 | int4 | ~3.5 GB | ~6 GB | Tight |
| CUDA 12 GB | Diffusers FP8 | fp8 | ~6 GB | ~9 GB | Yes |
| CUDA 12 GB | Diffusers bf16 + offload | bf16 | ~12 GB* | ~8 GB peak** | Yes — offloading keeps only one component on GPU |
| CUDA 16+ GB | Diffusers bf16 | bf16 | ~12 GB | ~16 GB | Yes |
| CUDA 24+ GB | Diffusers bf16 | bf16 | ~12 GB | ~16 GB | Comfortable |

*CPU offload: weights stream from CPU, only one component on GPU at a time.
**Peak GPU with offload ≈ max(text_encoder, transformer) ≈ 7 GB. The Qwen3Model text encoder (~7 GB) loads to GPU for encoding, then moves to CPU before the DiT transformer (~5.5 GB) runs. Generation is ~2× slower than native due to CPU↔GPU transfers, but fits comfortably on 12 GB.

---

## Performance Benchmarks (Community Data)

Source: [miroleon/z-image-turbo-benchmark](https://github.com/miroleon/z-image-turbo-benchmark) — 1024×1024, 7 steps, denoise 0.82.

| Hardware | Quantization | Time/Step | Total Time | Notes |
|----------|-------------|-----------|------------|-------|
| RTX 4070 Ti | Q4 transformer + Q5 Qwen | 1.25 s/it | ~9.2 s | Best consumer GPU result |
| RTX 4070 Ti | Q4 transformer + Q2 Qwen | 1.26 s/it | ~9.3 s | Minimal quality difference |
| RTX 3080 Laptop | Q4 transformer + Q5 Qwen | 2.39 s/it | ~19.7 s | Laptop-class performance |
| Mac M4 Pro | Q4 (ComfyUI) | ~14-15 s/it | ~104-108 s | Significantly slower than CUDA |
| Mac M4 Pro | FP8 pipeline | ~17 s/it | ~125 s | FP8 marginally faster than bf16 |
| Mac M4 Pro | bf16 pipeline | ~26 s/it | ~210 s | Full precision, no quant |

**Key takeaways for Flopsy:**
- On Apple Silicon, the MLX/mflux path (with quantization) is the only viable path for acceptable generation times. ComfyUI/MPS at 100+ seconds is too slow for interactive use.
- On CUDA, even a 4070 Ti produces images in ~9 seconds — fast enough for interactive generation.
- RTX 3060 (12 GB) with FP8: expected ~15-25 seconds (extrapolated from 3080 Laptop data, accounting for lower compute bandwidth).
- Generation time varies by ±5-10% across Q3/Q4/Q5 on NVIDIA — quantization level affects quality more than speed.

**Apple Silicon via mflux (separate benchmark path):**
mflux benchmarks for FLUX schnell (M4 Max, 128 GB, 2 steps, 1024×1024) show ~19 seconds. Z Image Turbo at 9 steps on mflux will be proportionally longer. Exact mflux Z-Image-Turbo benchmarks should be collected during implementation testing — the ComfyUI numbers above use MPS/PyTorch, not mflux/MLX.

---

## What NOT to Do

1. **Don't add Core ML support.** Apple's `ml-stable-diffusion` only supports UNet-based SD/SDXL. No conversion path exists for DiT transformers. The `_use_coreml()` check will correctly return False.

2. **Don't add GGUF/NF4 quantization.** Would require `bitsandbytes` as a new dependency. The FP8 pre-quantized variant solves the 12 GB VRAM constraint without adding deps.

3. **Don't set `fast_gen=False`.** Z Image Turbo is distilled via Decoupled-DMD and uses guidance_scale=0.0 at inference. It does NOT use classifier-free guidance or negative prompts. `fast_gen=True` correctly triggers the engine's fast-gen path (zero guidance, drop negative prompt, clamp steps to 8).

4. **Don't swap the scheduler.** FlowMatchEulerDiscreteScheduler is integral to the model's distillation training. Swapping to DPM++ 2M Karras would produce garbage.

5. **Don't apply attention slicing on CUDA for FP8.** The FP8 model at ~6 GB weights leaves 6 GB for activations on a 12 GB card — enough for 1024×1024 without slicing. Slicing would slow generation for no benefit.

---

## Implementation Order

1. **`backend_mlx.py`** — Add `MFLUX_MODEL_MAP` entry, `MODEL_SIZES_MB`, `NO_CFG_MODELS`, `_MODEL_CLASSES`. Verify mflux config name against installed version. Test on Apple Silicon.

2. **`engine.py`** — Add `"zimage"` to `RESOLUTION_LIMITS` and `_detect_pipeline_type()`. No dispatch logic changes needed.

3. **`backend_diffusers.py`** — Add `"ZImage"` pipeline class detection, skip scheduler swap for `"zimage"`, guard DeepCache/ToMe for `"zimage"`, add generation args branch for `"zimage"`. Test on CUDA with FP8 variant.

4. **`sources.py`** — Add both FEATURED_MODELS entries (bf16 + FP8).

5. **Frontend** — No changes required. The existing model browser, settings panel, and generation flow all work off the backend's model metadata. The `arch` field drives resolution limits, and `default_steps`/`default_guidance_scale` pre-populate the UI.

---

## Testing Checklist

- [ ] MLX path: generate with Z Image Turbo on Apple Silicon (16 GB Mac, expect q8)
- [ ] MLX path: verify guidance is NOT passed (z_image_turbo in NO_CFG_MODELS)
- [ ] MLX path: verify negative_prompt is NOT passed (distilled model, no CFG)
- [ ] Diffusers path: load FP8 variant on 12 GB CUDA card
- [ ] Diffusers path: verify `AutoPipelineForText2Image` resolves `ZImagePipeline`
- [ ] Diffusers path: verify scheduler is NOT swapped (stays FlowMatchEuler)
- [ ] Diffusers path: verify DeepCache/ToMe gracefully skip (no crash)
- [ ] Diffusers path: bf16 + `enable_model_cpu_offload()` works on 16 GB (may OOM on 12 GB without FP8)
- [ ] Diffusers path: verify guidance_scale=0.0 is used in generation args
- [ ] Pipeline detection: `_detect_pipeline_type()` returns `"zimage"` from model_index.json
- [ ] Pipeline detection: heuristic returns `"zimage"` for `Tongyi-MAI/Z-Image-Turbo`
- [ ] Pipeline detection: heuristic returns `"zimage"` for `drbaph/Z-Image-Turbo-FP8`
- [ ] Fast-gen path: verify fast_gen=True triggers correct overrides (guidance=0, no neg)
- [ ] Step clamp: verify default_steps=9 is NOT clamped to 8 by fast-gen path (may need threshold adjustment)
- [ ] Resolution clamping: max 1536px enforced
- [ ] Gallery save: metadata JSON includes correct `backend_name`
- [ ] Model browser: Z Image Turbo appears in featured list with correct badges
- [ ] Settings panel: defaults to 9 steps, guidance 0.0, 1024×1024
- [ ] Memory: 12 GB CUDA card doesn't OOM with FP8 variant at 1024×1024
- [ ] Memory: 16 GB Mac generates without swap pressure (Activity Monitor)
- [ ] Bilingual: test with Chinese language prompt (Z Image excels at bilingual text rendering)
- [ ] Dtype: verify bf16 loading on MPS (official dtype is torch.bfloat16, not fp16)
- [ ] Dtype: if MPS bf16 fails, verify fp16 fallback doesn't produce black/NaN images
- [x] diffusers: ZImagePipeline confirmed importable in diffusers 0.37.1 (installed)
- [ ] Performance: collect mflux Z-Image-Turbo generation times on target Apple Silicon hardware
- [ ] Auto-pipeline: verify AutoPipelineForText2Image resolves ZImagePipeline (key is "z-image" with hyphen)

---

## Dependencies

**No new pip dependencies.** Everything uses existing packages:
- `diffusers` — **CONFIRMED:** `ZImagePipeline` is available in diffusers 0.37.1 (currently installed). Auto-pipeline key is `"z-image"` (with hyphen). No install-from-source needed.
- `mflux` — **NOT currently installed** in the backend venv. Must be installed for MLX path testing: `pip install mflux`. The backend_mlx.py import is already lazy (graceful skip if not installed), so the Diffusers path works without it.
- `transformers` (for Qwen2Tokenizer / Qwen3Model — already a diffusers dependency)

**Version check:** Verify `diffusers` includes `ZImagePipeline` by attempting the import. Add a version guard in `_detect_pipeline_type()`:

```python
# Graceful detection — let the real error surface at load time, not detection time.
# If model_index.json says ZImage but diffusers can't handle it, detection should
# still return "zimage" so the error message at load is clear ("ZImagePipeline not
# supported in your diffusers version") rather than silently misdetecting as SD 1.5.
if "ZImage" in cls:
    return "zimage"
```

**Minimum version enforcement:** Add a check in `engine.py`'s `load_model()` INSIDE the Diffusers fallback branch (not before MLX dispatch, to avoid unnecessary imports on Apple Silicon):

```python
# In engine.py load_model(), inside the Diffusers fallback block (after line 317):
if pipeline_type == "zimage":
    try:
        from diffusers import ZImagePipeline  # noqa: F401
    except ImportError:
        raise ValueError(
            "Z Image Turbo requires a recent diffusers version with ZImagePipeline support. "
            "Run: pip install git+https://github.com/huggingface/diffusers "
            "or upgrade to the latest stable release if available."
        )
```

**MPS compatibility notes:**
- The `_warmup()` pass uses `prompt="warmup"` which will go through the Qwen2Tokenizer on MPS. The tokenizer applies a chat template (`apply_chat_template()` with `enable_thinking=True` per the pipeline source). Verify this works with a single-word prompt during testing.
- `_apply_mps_optimizations()` sets `upcast_attention` on `Attention` modules. Z Image's DiT uses standard `Attention` from diffusers, so this should work. Verify during MPS testing that the upcast path finds the right modules.
- The black image detection (MPS fp16 NaN retry) may trigger if ZImagePipeline loads in fp16 on MPS. The official inference code uses `torch.bfloat16`, but Flopsy's `_resolve_dtype()` returns `torch.float16` for MPS. Two options: (a) add a dtype override for zimage pipeline type to use bf16, or (b) test fp16 loading and verify it doesn't produce NaN/black images. Option (a) is safer — bf16 is natively supported on M1+ with PyTorch ≥2.1.

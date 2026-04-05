# Apple Silicon Performance Sprint — Build Spec

**Date:** 2026-04-05
**Status:** Ready to build (experimental — break things, measure everything)
**Scope:** Squeeze maximum MPS inference performance on 24 GB Apple Silicon. Core ML backend, LCM/Turbo/Lightning fast-gen models, DeepCache + ToMe optimizations, benchmark harness.
**Target hardware:** Apple Silicon Mac, 24 GB unified memory, macOS 14+
**Prerequisite:** ml-perf worktree merged to main (dual-backend engine, backend_diffusers.py, backend_mlx.py)

---

## Context

MLX/FLUX models are too large for 24 GB (even q4 is tight). The daily-driver models are SD 1.5 and SDXL running through Diffusers on MPS. PyTorch MPS is the performance floor — it translates generic ops to Metal rather than using optimized kernels. This spec attacks performance from three angles: fewer steps per image (LCM/Turbo), skip redundant computation (DeepCache/ToMe), and a faster backend (Core ML).

Research findings driving this spec:
- Core ML with ORIGINAL attention is ~26% faster than PyTorch MPS on Mac (split_einsum is for iPhone/iPad ANE — not useful here)
- LCM-LoRA enables 4-step generation on any SD 1.5/SDXL fine-tune (no retraining)
- SDXL Lightning (ByteDance) does 4-step SDXL at near-full quality
- DeepCache + ToMe stack: ~3-5x combined speedup with conservative settings
- channels_last on MPS: confirmed CUDA-only, no MPS benefit — excluded from this spec
- torch.compile on MPS: still broken, causes silent hangs — excluded from this spec

---

## Stream 1: Quick Wins — DeepCache + ToMe

Pip-installable optimizations that work with existing Diffusers/MPS pipeline. No new backend, no new models. Apply at load time, remove at unload.

### 1a. DeepCache Integration

DeepCache caches intermediate UNet feature maps across denoising steps, skipping redundant forward passes. Available in diffusers via `DeepCacheSDHelper`.

**File: `backend_diffusers.py`**

```python
def _apply_deepcache(state: DiffusersState, cache_interval: int = 3) -> None:
    """Enable DeepCache for cross-step feature reuse.

    cache_interval=3 means: compute full UNet every 3rd step,
    reuse cached features for the 2 steps in between.
    Higher = faster but lower quality.

    Reported ~2.3x speedup on CUDA. MPS gains expected to be lower
    (~1.5-2x) due to different memory access patterns. Benchmark to confirm.

    Stores the helper on state.deepcache_helper (see Section 1c).
    """
    try:
        from DeepCache import DeepCacheSDHelper
        helper = DeepCacheSDHelper(pipe=state.pipeline)
        helper.set_params(
            cache_interval=cache_interval,
            cache_branch_id=0,  # Shallowest branch — fastest, slight quality tradeoff
        )
        helper.enable()
        state.deepcache_helper = helper
        logger.info(f"DeepCache enabled (interval={cache_interval}, branch=0)")
    except ImportError:
        logger.info("DeepCache not installed, skipping (pip install DeepCache)")
    except Exception as e:
        logger.warning(f"DeepCache failed to enable: {e}")


def _disable_deepcache(state: DiffusersState) -> None:
    if state.deepcache_helper is not None:
        try:
            state.deepcache_helper.disable()
        except Exception:
            pass
        state.deepcache_helper = None
```

**Where to call it:** After all other optimizations in `load_model()`, before warmup:

```python
# ... existing optimization stack ...
if detected_type != "flux":
    _apply_optimal_scheduler(pipeline)

if device == "cuda":
    _try_compile(pipeline, device)
    _warmup(pipeline, device, dtype)

# NEW: DeepCache (after all pipeline modifications, works on any device)
# `state` is the DiffusersState being constructed in this function
_apply_deepcache(state, cache_interval=3)
```

**On unload:** Call `_disable_deepcache(state)` before deleting the pipeline in `unload()`.

**DeepCache + step callbacks:** DeepCache skips full UNet forward passes on cached steps (2 out of every 3 at `cache_interval=3`). The step callback fires per denoising step regardless, but cached steps complete near-instantly while computed steps take the full time. This makes the progress bar appear to stall-then-jump. Two mitigation options:

1. **Interpolation (recommended):** On the frontend, animate smoothly between actual callback timestamps instead of jumping to each reported step. CSS transition on the progress bar width handles this naturally.
2. **Synthetic events:** Send synthetic step events for cached steps with estimated timestamps. More complex, less reliable.

Test this behavior during Phase 2 benchmarking and pick the approach that feels best. The progress bar UX matters — users interpret stalling as "something is wrong."

### 1b. Token Merging (ToMe)

ToMe merges redundant tokens in attention layers during each denoising step. One-liner patch. Stacks with DeepCache (they optimize different axes — cross-step vs intra-step).

**File: `backend_diffusers.py`**

```python
def _apply_tome(state: DiffusersState, ratio: float = 0.4) -> None:
    """Apply Token Merging to reduce attention computation.

    ratio=0.4 means 40% of tokens are merged. Conservative default.

    Quality vs speed tradeoffs:
      ratio=0.3 — minimal quality loss, ~1.3x speedup
      ratio=0.4 — slight softening on fine details, ~1.5x speedup
      ratio=0.5 — noticeable on faces/text, ~1.8x speedup
      ratio=0.75 — aggressive, visible artifacts, ~2.5x speedup

    Works on SD 1.5 and SDXL. Does NOT work on FLUX (different attention arch).
    Reads pipeline_type from state — skip for "flux".
    Stores result on state.tome_applied (see Section 1c).
    """
    if state.pipeline_type == "flux":
        logger.info("Token merging skipped (not compatible with FLUX)")
        return
    try:
        import tomesd
        tomesd.apply_patch(state.pipeline, ratio=ratio)
        state.tome_applied = True
        logger.info(f"Token merging enabled (ratio={ratio})")
    except ImportError:
        logger.info("tomesd not installed, skipping (pip install tomesd)")
    except Exception as e:
        logger.warning(f"Token merging failed: {e}")


def _remove_tome(state: DiffusersState) -> None:
    try:
        import tomesd
        tomesd.remove_patch(state.pipeline)
    except Exception:
        pass
    state.tome_applied = False
```

**Where to call it:** Immediately after DeepCache, passing `pipeline_type`:

```python
_apply_deepcache(state, cache_interval=3)
_apply_tome(state, ratio=0.4)
```

**On unload:** Call `_disable_deepcache(state)` FIRST (it holds a reference to the pipeline), then `_remove_tome(state)`, then delete the pipeline. Order matters — DeepCache's reference keeps the pipeline alive if not disabled before deletion.

### 1c. State Management

**Don't use module-level globals for DeepCache/ToMe state.** Store on `DiffusersState` instead — this prevents stale references when models are swapped and makes cleanup explicit:

```python
@dataclass
class DiffusersState:
    pipeline: object
    model_id: str
    pipeline_type: str
    device: str
    deepcache_helper: object | None = None  # DeepCacheSDHelper instance
    tome_applied: bool = False               # Whether ToMe patch is active
```

Unload order: `_disable_deepcache(state)` → `_remove_tome(state)` → `del state.pipeline`.

### 1d. Configuration

Both optimizations should be configurable per-generation (for benchmarking) and have sensible defaults.

**Add to `GenerationRequest` (engine.py):**

```python
@dataclass
class GenerationRequest:
    # ... existing fields ...

    # Performance tuning (optional — defaults applied at load time)
    deepcache_interval: int | None = None   # None = use load-time default (3)
    tome_ratio: float | None = None         # None = use load-time default (0.4)
    perf_preset: str | None = None          # "quality", "balanced", "speed", "maximum"
```

**Performance presets** map to concrete parameter values. Expose these in the UI instead of raw parameters — users don't know what `cache_interval=3` means:

| Preset | DeepCache interval | ToMe ratio | LCM | Description |
|--------|-------------------|------------|-----|-------------|
| `quality` | disabled | disabled | off | Baseline — no optimizations |
| `balanced` | 3 | 0.4 | off | Default. ~3x faster, minimal quality loss |
| `speed` | 5 | 0.6 | off | ~5x faster, slight softening on details |
| `maximum` | 5 | 0.75 | auto | ~5-8x faster if LCM available, visible quality tradeoff (benchmark to confirm) |

If `perf_preset` is set, it overrides `deepcache_interval` and `tome_ratio`. Raw parameters still available for the benchmark harness and advanced users.

**Preset resolution — add to `engine.py`, called at the start of `generate()`:**

```python
PERF_PRESETS = {
    "quality":  {"deepcache_interval": None, "tome_ratio": None, "lcm_recommended": False},
    "balanced": {"deepcache_interval": 3,    "tome_ratio": 0.4,  "lcm_recommended": False},
    "speed":    {"deepcache_interval": 5,    "tome_ratio": 0.6,  "lcm_recommended": False},
    "maximum":  {"deepcache_interval": 5,    "tome_ratio": 0.75, "lcm_recommended": True},
}

def _resolve_preset(self, request: GenerationRequest) -> None:
    """Expand perf_preset into concrete DeepCache/ToMe params on the request.

    Does NOT toggle LCM — that's a model-level operation (LoRA load/unload)
    and too expensive to do per-request. If the 'maximum' preset is selected
    and LCM is not active, log a hint but don't modify pipeline state.
    """
    if not request.perf_preset:
        return
    preset = PERF_PRESETS.get(request.perf_preset)
    if not preset:
        logger.warning(f"Unknown perf_preset '{request.perf_preset}', ignoring")
        return
    request.deepcache_interval = preset["deepcache_interval"]
    request.tome_ratio = preset["tome_ratio"]
    if preset["lcm_recommended"] and not self._lcm_active:
        logger.info(
            "Preset 'maximum' works best with LCM enabled — "
            "toggle via the LCM switch or POST /api/model/lcm"
        )
```

Call `self._resolve_preset(request)` at the top of `generate()` (see Section 2f for the full `generate()` flow), before optimization application and before the fast-gen override block. This method lives on `InferenceEngine`, not in `backend_diffusers.py`.

### 1e. Dependencies

```toml
[project.optional-dependencies]
perf = [
    "DeepCache>=0.1.1",
    "tomesd>=0.1.3",
]
```

Install: `pip install -e ".[perf]"`. Both are optional — graceful ImportError fallback.

---

## Stream 2: LCM / Turbo / Lightning

Fast-generation model variants that reduce step count from 20-30 down to 1-8. These stack multiplicatively with Stream 1 optimizations.

### 2a. Model Types

Three distinct fast-gen approaches, each with different characteristics:

| Model | Type | Steps | Scheduler | guidance_scale | Negative prompt | Quality |
|-------|------|-------|-----------|----------------|-----------------|---------|
| LCM-LoRA (SD 1.5) | LoRA adapter | 4-8 | LCMScheduler | 0.0 | Not supported | Good |
| LCM-LoRA (SDXL) | LoRA adapter | 4-8 | LCMScheduler | 0.0 | Not supported | Good |
| SDXL Turbo | Full model | 1-4 | EulerAncestral | 0.0 | Not supported | Good |
| SDXL Lightning 4-step | LoRA adapter | 4 | EulerDiscrete (trailing) | 0.0 | Not supported | Very good |

**Common traits:** All use `guidance_scale=0.0`, all ignore negative prompts (they use guidance embeddings or distillation instead of classifier-free guidance).

### 2b. LCM-LoRA Support

LCM-LoRAs are the most flexible — they work with ANY SD 1.5 or SDXL fine-tune. The user loads DreamShaper 8, enables LCM mode, and gets 4-step generation.

**File: `backend_diffusers.py`**

```python
# LCM-LoRA adapter identifiers
LCM_LORA_MAP = {
    "sd": "latent-consistency/lcm-lora-sdv1-5",
    "sdxl": "latent-consistency/lcm-lora-sdxl",
    # No LCM-LoRA for SD3 or FLUX
}


def apply_lcm_mode(state: DiffusersState) -> DiffusersState:
    """Apply LCM-LoRA adapter to current pipeline for fast generation.

    Modifies the pipeline in-place:
    1. Loads LCM-LoRA weights
    2. Swaps scheduler to LCMScheduler

    After this, generate with steps=4-8, guidance_scale=0.0.
    Negative prompts have no effect in LCM mode.
    """
    from diffusers import LCMScheduler

    lora_id = LCM_LORA_MAP.get(state.pipeline_type)
    if not lora_id:
        raise ValueError(f"LCM-LoRA not available for pipeline type: {state.pipeline_type}")

    state.pipeline.load_lora_weights(lora_id)
    state.pipeline.scheduler = LCMScheduler.from_config(state.pipeline.scheduler.config)

    logger.info(f"LCM mode enabled ({lora_id})")
    return state


def remove_lcm_mode(state: DiffusersState) -> DiffusersState:
    """Remove LCM-LoRA and restore original scheduler."""
    state.pipeline.unload_lora_weights()
    _apply_optimal_scheduler(state.pipeline)  # Restore DPM++ 2M Karras
    logger.info("LCM mode disabled, scheduler restored")
    return state
```

### 2c. SDXL Turbo as Featured Model

**File: `sources.py` — add to FEATURED_MODELS:**

```python
RemoteModel(
    id="stabilityai/sdxl-turbo",
    name="SDXL Turbo",
    description="Distilled SDXL for real-time generation. 1-4 steps, no negative prompt.",
    source=ModelSource.FEATURED,
    author="Stability AI",
    likes=0,
    downloads=0,
    tags=["sdxl", "turbo", "fast"],
    arch="sdxl",
    min_vram_mb=6000,
    recommended_vram_mb=8000,
    default_width=512,     # Turbo was trained at 512x512
    default_height=512,
    default_steps=4,       # 1-4 steps
    default_guidance_scale=0.0,
    is_featured=True,
    featured_badge="Turbo",
    preview_url="",  # TODO: add sample image URL
    # Generation overrides — engine reads these
    fast_gen=True,           # Signals no negative prompt, forced guidance_scale=0
    scheduler_class="EulerAncestralDiscreteScheduler",
    scheduler_config={"timestep_spacing": "trailing"},
),
```

### 2d. SDXL Lightning as Featured Model

```python
RemoteModel(
    id="ByteDance/SDXL-Lightning",
    name="SDXL Lightning",
    description="4-step SDXL via progressive distillation. Best quality among fast-gen models.",
    source=ModelSource.FEATURED,
    author="ByteDance",
    likes=0,
    downloads=0,
    tags=["sdxl", "lightning", "fast"],
    arch="sdxl",
    min_vram_mb=6000,
    recommended_vram_mb=8000,
    default_width=1024,
    default_height=1024,
    default_steps=4,
    default_guidance_scale=0.0,
    is_featured=True,
    featured_badge="Lightning",
    preview_url="",  # TODO: add sample image URL
    fast_gen=True,
    scheduler_class="EulerDiscreteScheduler",
    scheduler_config={"timestep_spacing": "trailing"},
),
```

### 2e. LCM State Lifecycle

LCM-LoRA is an adapter on existing models — unlike Turbo/Lightning which are separate models. The engine must track LCM state explicitly.

**File: `engine.py` — add to `__init__`:**

```python
self._lcm_active: bool = False
```

**File: `engine.py` — LCM toggle methods:**

```python
def enable_lcm(self) -> dict:
    """Apply LCM-LoRA to the currently loaded model."""
    if self._active_backend != "diffusers" or self._diff_state is None:
        raise ValueError("LCM requires a loaded Diffusers model")
    if self._lcm_active:
        return {"status": "already_active"}

    # Prevent stacking: Turbo/Lightning already have their own distillation
    model_meta = self._get_featured_model_meta(self._current_model_id)
    if model_meta and getattr(model_meta, 'fast_gen', False):
        raise ValueError(
            "LCM cannot be applied to fast-gen models (Turbo/Lightning) — "
            "they already use distillation for fast generation"
        )

    from flopsy import backend_diffusers
    backend_diffusers.apply_lcm_mode(self._diff_state)
    self._lcm_active = True
    return {"status": "enabled", "model_id": self._current_model_id}

def disable_lcm(self) -> dict:
    """Remove LCM-LoRA and restore original scheduler."""
    if not self._lcm_active:
        return {"status": "already_inactive"}

    from flopsy import backend_diffusers
    backend_diffusers.remove_lcm_mode(self._diff_state)
    self._lcm_active = False
    return {"status": "disabled", "model_id": self._current_model_id}
```

**Clear on unload:** `self._lcm_active = False` in `unload()`.

**Prevent stacking:** Don't allow LCM on models where `fast_gen=True` (Turbo/Lightning already have their own distillation).

**First-load latency:** The first `enable_lcm()` call downloads the LCM-LoRA adapter weights from HuggingFace (~67 MB for SD 1.5, ~393 MB for SDXL). Subsequent toggles use the cached weights and are near-instant. The frontend should show a loading spinner during the POST and the API should log download progress. Consider pre-downloading LCM-LoRA adapters during model download if the model is SD/SDXL.

**File: `server.py` — API endpoints:**

```python
@app.post("/api/model/lcm")
async def enable_lcm_mode():
    """Enable LCM-LoRA on the currently loaded model."""
    async with inference_lock:
        try:
            result = engine.enable_lcm()
            return result
        except Exception as e:
            raise HTTPException(400, str(e))

@app.delete("/api/model/lcm")
async def disable_lcm_mode():
    """Disable LCM-LoRA and restore normal generation."""
    async with inference_lock:
        result = engine.disable_lcm()
        return result

@app.get("/api/model/status")
async def get_model_status():
    """Return current model state including LCM and backend info."""
    return {
        "model_id": engine.current_model_id,
        "backend": engine.active_backend,
        "lcm_active": engine.lcm_active,
        "pipeline_type": engine.get_pipeline_type(),
        "optimizations": engine.get_active_optimizations(),
    }
```

### 2f. Engine Dispatch for Fast-Gen Models

**File: `engine.py`**

When loading a model flagged `fast_gen=True` or when LCM mode is active, the engine overrides generation parameters:

```python
def generate(self, request: GenerationRequest, step_callback=None) -> GenerationResult:
    # ... existing code ...

    # Fast-gen override: force guidance_scale=0, drop negative prompt
    model_meta = self._get_featured_model_meta(request.model_id)
    is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False

    if is_fast_gen or self._lcm_active:
        request.guidance_scale = 0.0
        request.negative_prompt = ""
        if request.steps > 8:
            logger.info(f"Fast-gen model: clamping steps from {request.steps} to 8")
            request.steps = 8

    # ... rest of generate ...
```

### 2g. Frontend: Fast-Gen UX Changes

When a fast-gen model is loaded or LCM mode is active:

- **Hide negative prompt field** (or grey it out with tooltip: "Not supported with this model")
- **Adjust step slider range** using `min_steps` / `max_steps` from API (not hardcoded)
- **Show badge** next to model name: "LCM" / "Turbo" / "Lightning"
- **Show estimated time** based on previous generation: "~2s at 4 steps"
- **LCM toggle** — when a normal SD/SDXL model is loaded, show an "⚡ LCM Fast Mode" switch in the generation panel

```tsx
// GenerateView.tsx — fast-gen badge
{(isFastGen || lcmActive) && (
  <div className="gen__fast-badge">
    ⚡ Fast generation — {fastGenType} mode ({defaultSteps} steps)
  </div>
)}

// GenerateView.tsx — LCM toggle (only for SD/SDXL, not fast-gen models)
// Needs loading + error state — LoRA download on first activation can take 5-15s
{!isFastGen && (pipelineType === "sd" || pipelineType === "sdxl") && (
  <label className="gen__lcm-toggle">
    <input
      type="checkbox"
      checked={lcmActive}
      disabled={lcmLoading || isGenerating}
      onChange={handleLCMToggle}
    />
    ⚡ LCM Fast Mode (4 steps)
    {lcmLoading && <span className="gen__lcm-spinner" />}
  </label>
)}
{lcmError && (
  <div className="gen__lcm-error">{lcmError}</div>
)}

// Handler — confirmed state, not optimistic update
async function handleLCMToggle(e: React.ChangeEvent<HTMLInputElement>) {
  setLcmLoading(true);
  setLcmError(null);
  try {
    if (e.target.checked) {
      await api.enableLCM();   // POST /api/model/lcm
    } else {
      await api.disableLCM();  // DELETE /api/model/lcm
    }
    setLcmActive(e.target.checked);
  } catch (err) {
    setLcmError(err instanceof Error ? err.message : "Failed to toggle LCM");
  } finally {
    setLcmLoading(false);
  }
}

// GenerateView.tsx — performance preset selector
// Positioned above the step slider. Hidden for fast-gen models (they have fixed params).
{!isFastGen && (
  <div className="gen__preset-selector">
    <label htmlFor="perf-preset">Performance</label>
    <select
      id="perf-preset"
      value={perfPreset}
      onChange={(e) => setPerfPreset(e.target.value)}
      disabled={isGenerating}
    >
      <option value="quality">Quality (no optimizations)</option>
      <option value="balanced">Balanced (recommended)</option>
      <option value="speed">Speed</option>
      <option value="maximum">Maximum {!lcmActive && "(enable LCM for best results)"}</option>
    </select>
  </div>
)}

// GenerateView.tsx — negative prompt hidden when fast-gen or LCM active
{!isFastGen && !lcmActive && (
  <textarea className="gen__negative-prompt" ... />
)}

// GenerateView.tsx — step slider uses API-provided range
<input
  type="range"
  min={model.min_steps ?? 1}
  max={model.max_steps ?? 150}
  value={steps}
  ...
/>
```

### 2h. RemoteModel Schema Changes

**File: `sources.py`**

Add to `RemoteModel` dataclass:

```python
@dataclass
class RemoteModel:
    # ... existing fields ...

    # Fast generation metadata
    fast_gen: bool = False
    default_guidance_scale: float = 7.5
    min_steps: int = 1                    # Frontend step slider min
    max_steps: int = 150                  # Frontend step slider max
    scheduler_class: str = ""             # Override scheduler on load
    scheduler_config: dict = field(default_factory=dict)
```

Set `min_steps=1, max_steps=4` for Turbo, `min_steps=4, max_steps=4` for Lightning (exactly 4 steps), `max_steps=8` for LCM usage.

**File: `server.py`**

Add to `RemoteModelResponse`:

```python
class RemoteModelResponse(BaseModel):
    # ... existing fields ...
    fast_gen: bool = False
    default_guidance_scale: float = 7.5
    min_steps: int = 1
    max_steps: int = 150
```

**File: `api.ts`**

Add to `RemoteModelInfo`:

```typescript
export interface RemoteModelInfo {
  // ... existing fields ...
  fast_gen: boolean;
  default_guidance_scale: number;
  min_steps: number;
  max_steps: number;
}

// Response from GET /api/model/status
export interface ModelStatus {
  model_id: string | null;
  backend: string | null;
  lcm_active: boolean;
  pipeline_type: "sd" | "sdxl" | "flux" | null;
  optimizations: string[];
}
```

**File: `api.ts` — add status client method:**

```typescript
export async function getModelStatus(): Promise<ModelStatus> {
  const res = await fetch(`${API_BASE}/api/model/status`);
  if (!res.ok) throw new Error(`Status check failed: ${res.status}`);
  return res.json();
}
```

The generation view should poll or fetch `getModelStatus()` after model load to populate `pipelineType`, `lcmActive`, and `optimizations` for conditional UI rendering.

---

## Stream 3: Core ML Backend

A third inference backend that uses Apple's Core ML framework instead of PyTorch MPS. Uses the GPU + optionally the Apple Neural Engine for ~26% speedup on SD 1.5/SDXL.

### 3a. Architecture

```
backend/flopsy/
├── backend_coreml.py      # NEW: Core ML inference wrapper
├── coreml_convert.py       # NEW: Diffusers → Core ML conversion utility
├── engine.py               # Updated dispatch: MLX → Core ML → Diffusers
├── backend_diffusers.py    # Existing
└── backend_mlx.py          # Existing
```

### 3b. Dispatch Logic Update

**File: `engine.py` — add to `__init__`:**

```python
self._coreml_state = None  # Must be declared alongside _mlx_state and _diff_state
```

**File: `engine.py`**

```python
# Updated dispatch for Apple Silicon:
#
# 1. FLUX model + mflux installed?         → MLX (fastest for FLUX)
# 2. SD/SDXL + Core ML conversion cached?  → Core ML (~26% faster than MPS)
# 3. Everything else                        → Diffusers (universal fallback)
#
# On CUDA: always Diffusers (Core ML is macOS-only)

def _use_coreml(self, model_id: str) -> bool:
    """Check if a cached Core ML conversion exists for this model."""
    if self._device != "mps":
        return False
    try:
        from flopsy.backend_coreml import is_available, has_cached_model
        return is_available() and has_cached_model(model_id)
    except ImportError:
        return False

def load_model(self, model_id: str, on_progress=None) -> dict:
    if self._current_model_id == model_id:
        return {"backend": self._active_backend, "status": "already_loaded"}

    self.unload()
    model_path = self._resolve_model_path(model_id)

    if not Path(model_path).exists():
        raise ValueError(f"Model {model_id} is not downloaded.")

    # Try MLX first (FLUX only)
    if self._use_mlx(model_id):
        # ... existing MLX path with fallback ...

    # Try Core ML second (SD/SDXL with cached conversion)
    elif self._use_coreml(model_id):
        try:
            from flopsy import backend_coreml
            if on_progress:
                on_progress({"stage": "loading",
                             "message": "Loading via Core ML (first load may take a few minutes)..."})
            self._coreml_state = backend_coreml.load_model(model_id, on_progress=on_progress)
            self._active_backend = "coreml"
        except Exception as e:
            logger.warning(f"Core ML failed for {model_id}, falling back to Diffusers: {e}")
            # Fall through to Diffusers

    # Diffusers fallback
    if self._active_backend is None:
        # ... existing Diffusers path ...
```

**Also update `unload()`** to handle Core ML state:

```python
elif self._active_backend == "coreml" and self._coreml_state:
    from flopsy import backend_coreml
    backend_coreml.unload(self._coreml_state)
    self._coreml_state = None
```

### 3c. Core ML Backend — `backend_coreml.py`

> **⚠️ API VALIDATION REQUIRED (Review F-01):** The `get_coreml_pipe` call below is based on summarized documentation and may not match the actual `python_coreml_stable_diffusion` API. Apple's library entry point is the CLI (`python -m python_coreml_stable_diffusion.pipeline`), and the internal `CoreMLStableDiffusionPipeline` class requires a specific directory layout. **Before implementing this file, run a proof-of-concept on Day 1 of Phase 4:** install `ml-stable-diffusion`, convert SD 1.5, and write a minimal script that loads and generates from the `.mlpackage` files. Capture the actual working API and update this section to match. Do NOT implement `backend_coreml.py` from this spec alone.

```python
"""
Core ML inference backend for SD 1.5 / SDXL on macOS.

Uses Apple's ml-stable-diffusion pipeline for GPU + ANE acceleration.
Models must be pre-converted to .mlpackage format (see coreml_convert.py).

Only available on macOS 14+. Falls back to Diffusers if unavailable.
"""

from __future__ import annotations

import gc
import logging
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

COREML_CACHE_DIR = Path.home() / ".flopsy" / "models" / "coreml"


def is_available() -> bool:
    """Check if Core ML inference is available on this system."""
    try:
        import platform
        if platform.system() != "Darwin":
            return False
        import coremltools  # noqa: F401
        return True
    except ImportError:
        return False


def has_cached_model(model_id: str) -> bool:
    """Check if a Core ML conversion exists in cache.

    Checks both the root model directory (local conversions) and the
    original/packages/ subdirectory (Apple's HuggingFace repo layout).
    """
    safe_name = model_id.replace("/", "--").replace(":", "--")
    model_dir = COREML_CACHE_DIR / safe_name
    if not model_dir.exists():
        return False
    required = ["Unet.mlpackage", "TextEncoder.mlpackage", "VAEDecoder.mlpackage"]
    # Check root (local conversion output) and Apple's repo structure
    for base in [model_dir, model_dir / "original" / "packages"]:
        if all((base / r).exists() for r in required):
            return True
    return False


def _resolve_mlpackage_dir(model_id: str) -> Path:
    """Find the actual directory containing .mlpackage files for a cached model.

    Returns the correct base path whether files came from local conversion
    (root dir) or pre-converted download (original/packages/ subdir).
    """
    safe_name = model_id.replace("/", "--").replace(":", "--")
    model_dir = COREML_CACHE_DIR / safe_name
    required = ["Unet.mlpackage", "TextEncoder.mlpackage", "VAEDecoder.mlpackage"]
    for base in [model_dir, model_dir / "original" / "packages"]:
        if all((base / r).exists() for r in required):
            return base
    raise ValueError(f"No .mlpackage files found for {model_id}")


@dataclass
class CoreMLState:
    pipeline: object     # python_coreml_stable_diffusion pipeline
    model_id: str
    pipeline_type: str   # "sd" or "sdxl"
    model_dir: Path


def load_model(model_id: str, compute_unit: str = "ALL", on_progress=None) -> CoreMLState:
    """Load a pre-converted Core ML model.

    Args:
        model_id: HuggingFace model ID (must have cached .mlpackage files)
        compute_unit: "ALL" (GPU+ANE), "CPU_AND_GPU", "CPU_AND_NE"
                      For Mac desktop, "CPU_AND_GPU" or "ALL" is usually fastest.
                      Benchmark on your specific hardware — ANE isn't always faster.
        on_progress: Optional callback for load progress reporting.
    """
    import coremltools as ct
    from python_coreml_stable_diffusion.pipeline import get_coreml_pipe

    if on_progress:
        on_progress({"stage": "loading", "message": "Initializing Core ML runtime..."})

    if not has_cached_model(model_id):
        raise ValueError(
            f"No Core ML conversion found for {model_id}. "
            f"Run: flopsy-convert-coreml {model_id}")

    model_dir = _resolve_mlpackage_dir(model_id)

    # Map string to coremltools enum
    cu_map = {
        "ALL": ct.ComputeUnit.ALL,
        "CPU_AND_GPU": ct.ComputeUnit.CPU_AND_GPU,
        "CPU_AND_NE": ct.ComputeUnit.CPU_AND_NE,
    }
    cu = cu_map.get(compute_unit, ct.ComputeUnit.ALL)

    logger.info(f"Loading Core ML model: {model_dir} (compute_unit={compute_unit})")

    pipe = get_coreml_pipe(
        pytorch_pipe=None,           # Not needed if loading from .mlpackage
        mlpackages_dir=str(model_dir),
        model_version=model_id,
        compute_unit=cu,
        delete_original_pipe=True,
    )

    if on_progress:
        on_progress({"stage": "loading", "message": "Core ML model loaded, preparing pipeline..."})

    # Detect pipeline type
    pipeline_type = "sd"
    if "xl" in model_id.lower() or "sdxl" in model_id.lower():
        pipeline_type = "sdxl"

    return CoreMLState(
        pipeline=pipe,
        model_id=model_id,
        pipeline_type=pipeline_type,
        model_dir=model_dir,
    )


def generate(
    state: CoreMLState,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    steps: int,
    guidance_scale: float,
    seed: int,
) -> tuple:
    """Generate image via Core ML pipeline. Returns (PIL.Image, BackendMetrics).

    NOTE: No step_callback support. Apple's python_coreml_stable_diffusion pipeline
    does not expose per-step callbacks like diffusers does. The engine should send
    a single "generating..." status message before calling this, and the frontend
    should show an indeterminate progress indicator (spinner) for Core ML generations
    rather than a step-based progress bar.
    """
    from flopsy.engine import BackendMetrics

    start = time.perf_counter()

    result = state.pipeline(
        prompt=prompt,
        negative_prompt=negative_prompt if negative_prompt else None,
        height=height,
        width=width,
        num_inference_steps=steps,
        guidance_scale=guidance_scale,
        seed=seed,
    )

    elapsed = time.perf_counter() - start
    image = result["images"][0]

    metrics = BackendMetrics(
        time_seconds=round(elapsed, 2),
        iterations_per_second=round(steps / elapsed, 2) if elapsed > 0 else 0,
        peak_memory_mb=0,  # Core ML doesn't expose peak memory easily
        backend_name="coreml",
    )
    return image, metrics


def unload(state: CoreMLState | None) -> None:
    if state is not None:
        del state.pipeline
    gc.collect()
    logger.info("Core ML model unloaded")
```

### 3d. Conversion Utility — `coreml_convert.py`

```python
"""
Convert a HuggingFace diffusers model to Core ML .mlpackage format.

Usage:
    python -m flopsy.coreml_convert runwayml/stable-diffusion-v1-5
    python -m flopsy.coreml_convert stabilityai/stable-diffusion-xl-base-1.0

Converted models are cached in ~/.flopsy/models/coreml/{safe_name}/
Subsequent loads use the cached version (no reconversion needed).
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

COREML_CACHE_DIR = Path.home() / ".flopsy" / "models" / "coreml"


def convert_model(
    model_id: str,
    attention: str = "ORIGINAL",
    compute_unit: str = "ALL",
    quantize_weights: bool = False,
) -> Path:
    """Convert a diffusers model to Core ML.

    Args:
        model_id: HuggingFace model ID or local path
        attention: "ORIGINAL" (Mac GPU, faster) or "SPLIT_EINSUM" (ANE, for iOS)
        compute_unit: Target compute unit for optimization
        quantize_weights: Apply 6-bit palettization (smaller but slower conversion)

    Returns:
        Path to the directory containing .mlpackage files

    NOTE: For Mac desktop, always use ORIGINAL attention.
    SPLIT_EINSUM is for iPhone/iPad where the ANE is relatively stronger
    vs the GPU. On Mac, the GPU is fast enough that ORIGINAL wins.
    """
    safe_name = model_id.replace("/", "--").replace(":", "--")
    output_dir = COREML_CACHE_DIR / safe_name
    output_dir.mkdir(parents=True, exist_ok=True)

    # Use Apple's conversion tool via subprocess
    # This avoids importing the heavy conversion dependencies at runtime
    cmd = [
        sys.executable, "-m",
        "python_coreml_stable_diffusion.torch2coreml",
        "--model-version", model_id,
        "--convert-unet",
        "--convert-text-encoder",
        "--convert-vae-decoder",
        "--attention-implementation", attention,
        "--compute-unit", compute_unit,
        "-o", str(output_dir),
    ]

    if quantize_weights:
        cmd.append("--quantize-weights")

    logger.info(f"Converting {model_id} to Core ML (this takes 15-20 minutes)...")
    logger.info(f"Output: {output_dir}")
    logger.info(f"Command: {' '.join(cmd)}")

    # Use Popen so the process can be cancelled externally (see server.py cancel endpoint).
    # The server stores the Popen object in _coreml_conversion_processes[model_id].
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    # Store process reference for cancellation (server.py imports this)
    _active_processes[model_id] = proc

    try:
        stdout, stderr = proc.communicate(timeout=3600)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise RuntimeError(
            f"Core ML conversion for {model_id} timed out after 1 hour. "
            "This model may be too large or the system may be under memory pressure.")
    finally:
        _active_processes.pop(model_id, None)

    if proc.returncode != 0:
        logger.error(f"Conversion failed:\n{stderr}")
        raise RuntimeError(f"Core ML conversion failed for {model_id}: {stderr}")

    logger.info(f"Conversion complete: {output_dir}")
    return output_dir


# Process registry for external cancellation
_active_processes: dict[str, subprocess.Popen] = {}


def main():
    parser = argparse.ArgumentParser(description="Convert diffusers model to Core ML")
    parser.add_argument("model_id", help="HuggingFace model ID")
    parser.add_argument("--attention", default="ORIGINAL",
                        choices=["ORIGINAL", "SPLIT_EINSUM"],
                        help="Attention implementation (default: ORIGINAL for Mac)")
    parser.add_argument("--quantize", action="store_true",
                        help="Apply weight quantization (smaller model, longer conversion)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    convert_model(args.model_id, attention=args.attention, quantize_weights=args.quantize)


if __name__ == "__main__":
    main()
```

### 3e. Background Conversion via API

Users shouldn't need the CLI. The app should offer conversion from the model browser.

**File: `server.py`**

```python
@app.post("/api/models/optimize-coreml")
async def optimize_for_coreml(model_id: str):
    """Optimize a downloaded model for Core ML. Unified entry point.

    1. Checks for pre-converted models on HuggingFace (instant download).
    2. Falls back to local conversion (~15-30 min) if none available.

    Returns immediately. Poll /api/models/convert-coreml/status for progress.
    """
    if not download_mgr.is_downloaded(model_id):
        raise HTTPException(400, "Model must be downloaded first")

    from flopsy.backend_coreml import has_cached_model
    if has_cached_model(model_id):
        return {"status": "already_optimized", "model_id": model_id}

    # Run optimization in background task (tries preconverted first, then converts)
    asyncio.create_task(_run_coreml_optimization(model_id))
    return {"status": "started", "model_id": model_id}


async def _run_coreml_optimization(model_id: str):
    """Try pre-converted download first, fall back to local conversion."""
    _coreml_conversion_status[model_id] = {
        "status": "checking",
        "progress": 0,
        "message": "Checking for pre-converted model...",
    }
    try:
        loop = asyncio.get_running_loop()
        from flopsy.backend_coreml import download_preconverted, has_cached_model

        # Try pre-converted download first (fast — just a download)
        result = await loop.run_in_executor(None, download_preconverted, model_id)
        if result and has_cached_model(model_id):
            _coreml_conversion_status[model_id] = {
                "status": "completed",
                "progress": 100,
                "message": "Pre-converted model downloaded",
            }
            return

        # No pre-converted model — fall back to local conversion
        await _run_coreml_conversion(model_id)

    except Exception as e:
        status = _coreml_conversion_status.get(model_id, {})
        if status.get("status") != "cancelled":
            _coreml_conversion_status[model_id] = {
                "status": "failed",
                "progress": 0,
                "message": str(e),
            }


_coreml_conversion_status: dict[str, dict] = {}
# Cancellation uses coreml_convert._active_processes — no duplicate process registry

async def _run_coreml_conversion(model_id: str):
    """Run local Core ML conversion. No error handling — caller is responsible."""
    _coreml_conversion_status[model_id] = {
        "status": "converting",
        "progress": 0,
        "message": "Starting Core ML conversion...",
    }
    loop = asyncio.get_running_loop()
    from flopsy.coreml_convert import convert_model
    await loop.run_in_executor(None, convert_model, model_id)
    _coreml_conversion_status[model_id] = {
        "status": "completed",
        "progress": 100,
        "message": "Conversion complete",
    }


@app.get("/api/models/convert-coreml/status")
async def get_coreml_conversion_status(model_id: str):
    return _coreml_conversion_status.get(model_id, {"status": "none"})


@app.delete("/api/models/convert-coreml")
async def cancel_coreml_conversion(model_id: str):
    """Cancel an in-progress Core ML conversion."""
    from flopsy.coreml_convert import _active_processes
    proc = _active_processes.get(model_id)
    if proc is None:
        raise HTTPException(404, f"No active conversion for {model_id}")
    proc.terminate()
    _coreml_conversion_status[model_id] = {
        "status": "cancelled",
        "progress": 0,
        "message": "Conversion cancelled by user",
    }
    return {"status": "cancelled", "model_id": model_id}
```

### 3f. Frontend: Core ML Conversion UI

In the model browser detail panel, when a model is downloaded but has no Core ML cache:

```tsx
{isAppleSilicon && model.is_local && !hasCoreMLCache && (
  <div className="mbrowser__coreml-convert">
    <button
      className="mbrowser__coreml-btn"
      onClick={() => handleOptimizeCoreML(model.id)}  // POST /api/models/optimize-coreml
      disabled={coremlConverting}
    >
      ⚡ Optimize for Apple Silicon
    </button>
    <span className="mbrowser__coreml-note">
      One-time conversion (~15 min). Runs ~26% faster after.
    </span>
  </div>
)}

{coremlConverting && (
  <div className="mbrowser__coreml-progress">
    Converting to Core ML... This runs in the background.
    <button
      className="mbrowser__coreml-cancel"
      onClick={() => handleCancelCoreMLConvert(model.id)}
    >
      Cancel
    </button>
  </div>
)}

{hasCoreMLCache && (
  <span className="mbrowser__badge mbrowser__badge--coreml">
    ⚡ Core ML Optimized
  </span>
)}

// Handlers — follow same confirmed-state pattern as handleLCMToggle
async function handleOptimizeCoreML(modelId: string) {
  setCoremlConverting(true);
  setConvertingModelId(modelId);  // Triggers useEffect polling
  setCoremlError(null);
  try {
    await api.optimizeCoreML(modelId);  // POST /api/models/optimize-coreml
  } catch (err) {
    setCoremlError(err instanceof Error ? err.message : "Failed to start optimization");
    setCoremlConverting(false);
  }
}

async function handleCancelCoreMLConvert(modelId: string) {
  try {
    await api.cancelCoreMLConversion(modelId);  // DELETE /api/models/convert-coreml
    setCoremlConverting(false);
  } catch (err) {
    // Conversion may have already finished
    setCoremlConverting(false);
  }
}

// Poll for conversion status — use useEffect for cleanup on unmount
useEffect(() => {
  if (!coremlConverting || !convertingModelId) return;

  const interval = setInterval(async () => {
    try {
      const status = await api.getCoreMLStatus(convertingModelId);
      if (status.status === "completed") {
        setCoremlConverting(false);
        setHasCoreMLCache(true);
      } else if (status.status === "failed" || status.status === "cancelled") {
        setCoremlConverting(false);
        if (status.status === "failed") setCoremlError(status.message);
      }
    } catch {
      // Network error — keep polling, don't crash
    }
  }, 5000);

  return () => clearInterval(interval);  // Cleanup on unmount or state change
}, [coremlConverting, convertingModelId]);
```

### 3g. Dependencies

```toml
[project.optional-dependencies]
coreml = [
    "coremltools>=8.0",
    "ml-stable-diffusion @ git+https://github.com/apple/ml-stable-diffusion.git",
]
```

Install: `pip install -e ".[coreml]"` (Apple Silicon only). Graceful fallback if not installed.

### 3h. Pre-converted Models on HuggingFace

Apple provides pre-converted Core ML models for base checkpoints:
- `apple/coreml-stable-diffusion-v1-5` (ORIGINAL + SPLIT_EINSUM variants)
- `apple/coreml-stable-diffusion-xl-base` (SDXL)

**For featured models:** Download pre-converted packages from Apple's Hub repos instead of converting locally. This skips the 15-minute conversion for common models. Only convert locally for custom fine-tunes.

**File: `backend_coreml.py` — add below `_resolve_mlpackage_dir`:**

```python
PRECONVERTED_COREML = {
    "runwayml/stable-diffusion-v1-5": "apple/coreml-stable-diffusion-v1-5",
    "stabilityai/stable-diffusion-xl-base-1.0": "apple/coreml-stable-diffusion-xl-base",
}

def download_preconverted(model_id: str) -> Path | None:
    """Download pre-converted Core ML model from Apple's Hub repos."""
    hub_id = PRECONVERTED_COREML.get(model_id)
    if not hub_id:
        return None

    from huggingface_hub import snapshot_download
    safe_name = model_id.replace("/", "--").replace(":", "--")
    output_dir = COREML_CACHE_DIR / safe_name

    snapshot_download(
        hub_id,
        allow_patterns="original/packages/*",  # ORIGINAL attention for Mac
        local_dir=output_dir,
        local_dir_use_symlinks=False,
    )
    return output_dir
```

---

## Stream 4: Benchmark Harness

You said full send — so we need numbers. A/B testing across backends with controlled variables.

### 4a. Benchmark Runner

**File: `backend/flopsy/benchmark.py`**

```python
"""
Benchmark harness for comparing inference backends and optimizations.

Usage:
    python -m flopsy.benchmark --model runwayml/stable-diffusion-v1-5 --runs 3
    python -m flopsy.benchmark --model stabilityai/sdxl-turbo --runs 3 --steps 4
    python -m flopsy.benchmark --all  # Run full matrix
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import dataclass, asdict
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class BenchmarkResult:
    model_id: str
    backend: str           # "diffusers-mps", "coreml", "mflux", etc.
    optimizations: str     # "none", "deepcache", "tome", "deepcache+tome", "lcm"
    resolution: str        # "512x512", "768x768", "1024x1024"
    steps: int
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    dispatch_overhead_ms: float  # Time spent outside engine.generate() — function call
                                 # dispatch, result creation, benchmark bookkeeping.
                                 # Measured by bracketing the pipeline call with
                                 # torch.mps.synchronize() and subtracting engine's
                                 # internal timer.
                                 # NOTE: Does NOT capture intra-generate Python overhead
                                 # (scheduler logic, tensor allocation between steps).
                                 # Use Instruments Metal System Trace to profile that.
                                 # If dispatch_overhead_ms is <10ms, the remaining
                                 # host-language overhead question is intra-generate only.
    seed: int
    prompt: str


BENCHMARK_PROMPTS = [
    "a photo of an astronaut riding a horse on mars, detailed, 8k",
    "a cute cat sitting in a garden, watercolor painting style",
    "cyberpunk cityscape at night, neon lights, rain reflections",
]

BENCHMARK_SEED = 42  # Fixed seed for reproducibility

BENCHMARK_CONFIGS = [
    # (model_id, resolution, steps, optimizations)
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "none"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "deepcache"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "tome"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "deepcache+tome"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 4, "lcm"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 4, "lcm+deepcache+tome"),
    # SDXL variants
    ("stabilityai/stable-diffusion-xl-base-1.0", "1024x1024", 25, "none"),
    ("stabilityai/stable-diffusion-xl-base-1.0", "1024x1024", 25, "deepcache+tome"),
    ("stabilityai/stable-diffusion-xl-base-1.0", "1024x1024", 4, "lcm"),
    # Turbo / Lightning
    ("stabilityai/sdxl-turbo", "512x512", 4, "none"),
    ("ByteDance/SDXL-Lightning", "1024x1024", 4, "none"),
]
```

**The benchmark harness must NOT reach into engine internals.** Instead, the engine exposes a public API for toggling optimizations.

**File: `engine.py` — add public optimization API:**

```python
def set_optimization_profile(self, opts: str) -> list[str]:
    """Toggle optimizations to match a named profile. Used by benchmark harness.

    Args:
        opts: Optimization string — "none", "deepcache", "tome", "deepcache+tome",
              "lcm", "lcm+deepcache+tome", or "current" (no changes).

    Returns:
        List of currently active optimizations after applying the profile.
    """
    if opts == "current":
        return self.get_active_optimizations()

    if self._active_backend != "diffusers" or self._diff_state is None:
        logger.warning("set_optimization_profile: no Diffusers model loaded, skipping")
        return []

    from flopsy import backend_diffusers
    state = self._diff_state

    # 1. Disable everything — clean slate
    backend_diffusers._disable_deepcache(state)
    backend_diffusers._remove_tome(state)
    if self._lcm_active:
        self.disable_lcm()

    # 2. Enable what the profile asks for
    if "deepcache" in opts:
        backend_diffusers._apply_deepcache(state, cache_interval=3)
    if "tome" in opts:
        backend_diffusers._apply_tome(state, ratio=0.4)
    if "lcm" in opts:
        self.enable_lcm()

    active = self.get_active_optimizations()
    logger.info(f"Optimization profile applied: requested='{opts}', active={active}")
    return active


@property
def current_model_id(self) -> str | None:
    """The currently loaded model ID, or None if no model is loaded."""
    return self._current_model_id

@property
def active_backend(self) -> str | None:
    """The active inference backend ('diffusers', 'coreml', 'mlx'), or None."""
    return self._active_backend

@property
def lcm_active(self) -> bool:
    """Whether LCM-LoRA mode is currently enabled."""
    return self._lcm_active


def get_pipeline_type(self) -> str | None:
    """Return the pipeline type of the loaded model ('sd', 'sdxl', 'flux', or None)."""
    if self._diff_state is not None:
        return self._diff_state.pipeline_type
    if self._coreml_state is not None:
        return self._coreml_state.pipeline_type
    # MLX state pipeline type detection would go here
    return None


def get_active_optimizations(self) -> list[str]:
    """Return list of currently active optimization names."""
    active = []
    if self._diff_state is not None:
        if self._diff_state.deepcache_helper is not None:
            active.append("deepcache")
        if self._diff_state.tome_applied:
            active.append("tome")
    if self._lcm_active:
        active.append("lcm")
    return active or ["none"]
```

**File: `benchmark.py` — uses the public API, no engine internals:**

```python
def _apply_benchmark_config(engine, opts: str) -> None:
    """Set up the engine's optimization state to match a benchmark config."""
    active = engine.set_optimization_profile(opts)
    logger.info(f"Benchmark config: requested='{opts}', active={active}")


def run_benchmark(
    engine,
    model_id: str,
    resolution: str = "512x512",
    steps: int = 20,
    optimizations: str = "none",
    runs: int = 3,
    warmup: int = 1,
    prompt: str | None = None,
) -> list[BenchmarkResult]:
    """Run a single benchmark config multiple times, return results.

    Args:
        warmup: Number of throwaway generations before timed runs.
                First generation includes one-time costs (scheduler init,
                tensor allocation, MPS graph capture) that inflate timing.
                Default 1 is sufficient for most cases.
    """
    from flopsy.engine import GenerationRequest

    w, h = map(int, resolution.split("x"))
    prompt = prompt or BENCHMARK_PROMPTS[0]

    # Load model if not already loaded
    if engine.current_model_id != model_id:
        engine.load_model(model_id)

    # CRITICAL: Actually toggle optimizations to match this config
    _apply_benchmark_config(engine, optimizations)

    # Warmup: discard first N runs (one-time costs inflate timing)
    for i in range(warmup):
        logger.info(f"  Warmup {i+1}/{warmup}...")
        req = GenerationRequest(
            model_id=model_id, prompt=prompt, width=w, height=h,
            steps=steps, seed=BENCHMARK_SEED,
        )
        engine.generate(req)

    # Timed runs
    results = []
    for i in range(runs):
        req = GenerationRequest(
            model_id=model_id,
            prompt=prompt,
            width=w,
            height=h,
            steps=steps,
            seed=BENCHMARK_SEED,
        )

        # Measure host overhead: total wall time minus GPU-only time
        import torch
        if torch.backends.mps.is_available():
            torch.mps.synchronize()
        wall_start = time.perf_counter()
        gen_result = engine.generate(req)
        if torch.backends.mps.is_available():
            torch.mps.synchronize()
        wall_end = time.perf_counter()
        wall_total_ms = (wall_end - wall_start) * 1000
        gpu_time_ms = gen_result.time_seconds * 1000
        dispatch_overhead = max(0, wall_total_ms - gpu_time_ms)

        results.append(BenchmarkResult(
            model_id=model_id,
            backend=gen_result.backend_name,
            optimizations=optimizations,
            resolution=resolution,
            steps=steps,
            time_seconds=gen_result.time_seconds,
            iterations_per_second=gen_result.iterations_per_second,
            peak_memory_mb=gen_result.peak_memory_mb,
            dispatch_overhead_ms=round(dispatch_overhead, 1),
            seed=BENCHMARK_SEED,
            prompt=prompt,
        ))

        logger.info(
            f"  Run {i+1}/{runs}: {gen_result.time_seconds}s "
            f"({gen_result.iterations_per_second:.1f} it/s) "
            f"[{gen_result.backend_name}]"
        )

    return results


def run_full_benchmark(engine, runs: int = 3, warmup: int = 1) -> list[BenchmarkResult]:
    """Run the complete benchmark matrix."""
    all_results = []

    for model_id, res, steps, opts in BENCHMARK_CONFIGS:
        logger.info(f"\n{'='*60}")
        logger.info(f"Benchmark: {model_id} @ {res}, {steps} steps, opts={opts}")
        logger.info(f"{'='*60}")

        try:
            results = run_benchmark(engine, model_id, res, steps, opts, runs, warmup=warmup)
            all_results.extend(results)
        except Exception as e:
            logger.error(f"Benchmark failed: {e}")

    return all_results


def save_results(results: list[BenchmarkResult], output_path: str = None):
    """Save benchmark results to JSON."""
    if output_path is None:
        output_path = Path.home() / ".flopsy" / "benchmarks" / f"bench_{int(time.time())}.json"

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    data = [asdict(r) for r in results]
    Path(output_path).write_text(json.dumps(data, indent=2))
    logger.info(f"Results saved: {output_path}")

    # Print summary table with statistics
    import statistics

    print(f"\n{'Model':<45} {'Backend':<15} {'Opts':<20} {'Res':<10} {'Steps':<6} {'Time':<8} {'it/s':<8} {'Disp OH':<8}")
    print("-" * 128)
    for r in results:
        print(f"{r.model_id:<45} {r.backend:<15} {r.optimizations:<20} {r.resolution:<10} {r.steps:<6} {r.time_seconds:<8.2f} {r.iterations_per_second:<8.2f} {r.dispatch_overhead_ms:<8.1f}ms")

    # Per-config aggregated stats (min, max, mean, stdev)
    from collections import defaultdict
    by_config = defaultdict(list)
    for r in results:
        key = (r.model_id, r.optimizations, r.resolution, r.steps)
        by_config[key].append(r.time_seconds)

    print(f"\n{'Config':<70} {'Min':<8} {'Max':<8} {'Mean':<8} {'Stdev':<8}")
    print("-" * 100)
    for (model, opts, res, steps), times in by_config.items():
        label = f"{model} | {opts} | {res} | {steps}s"
        mn, mx, avg = min(times), max(times), statistics.mean(times)
        sd = statistics.stdev(times) if len(times) > 1 else 0.0
        print(f"{label:<70} {mn:<8.2f} {mx:<8.2f} {avg:<8.2f} {sd:<8.3f}")


def main():
    parser = argparse.ArgumentParser(description="Flopsy inference benchmark")
    parser.add_argument("--model", help="Model ID to benchmark")
    parser.add_argument("--runs", type=int, default=3, help="Runs per config")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--resolution", default="512x512")
    parser.add_argument("--warmup", type=int, default=1,
                        help="Warmup runs before timed runs (default: 1)")
    parser.add_argument("--all", action="store_true", help="Run full benchmark matrix")
    parser.add_argument("--output", help="Output JSON path")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)

    from flopsy.engine import InferenceEngine
    engine = InferenceEngine()

    if args.all:
        results = run_full_benchmark(engine, args.runs, warmup=args.warmup)
    elif args.model:
        results = run_benchmark(engine, args.model, args.resolution, args.steps,
                                runs=args.runs, warmup=args.warmup)
    else:
        parser.error("Specify --model or --all")

    save_results(results, args.output)


if __name__ == "__main__":
    main()
```

### 4b. Benchmark API Endpoint

**File: `server.py`**

```python
@app.post("/api/benchmark/run")
async def run_benchmark_endpoint(model_id: str, runs: int = 3):
    """Run a quick benchmark on the currently loaded model.

    Returns timing results for the current backend + optimizations.
    Useful for A/B testing from the UI.
    """
    from flopsy.benchmark import run_benchmark

    async with inference_lock:
        loop = asyncio.get_running_loop()
        results = await loop.run_in_executor(
            None, run_benchmark, engine, model_id, "512x512", 20, "current", runs)

    return {
        "results": [
            {
                "backend": r.backend,
                "time_seconds": r.time_seconds,
                "iterations_per_second": r.iterations_per_second,
            }
            for r in results
        ],
        "average_time": sum(r.time_seconds for r in results) / len(results),
        "average_its": sum(r.iterations_per_second for r in results) / len(results),
    }
```

---

## Implementation Order

### Phase 1: Measure Baseline (Day 1)
1. Set up benchmark harness (`benchmark.py`)
2. Run baseline measurements: SD 1.5 + SDXL on MPS with current engine
3. Record numbers — these are the "before" for every optimization

### Phase 2: Quick Wins (Days 2-3)
4. Add DeepCache integration to `backend_diffusers.py`
5. Add ToMe integration to `backend_diffusers.py`
6. Benchmark: DeepCache alone, ToMe alone, DeepCache + ToMe combined
7. Tune default parameters based on quality/speed tradeoff

### Phase 3: Fast-Gen Models (Days 4-6)
8. Add LCM-LoRA support (`apply_lcm_mode` / `remove_lcm_mode`)
9. Add SDXL Turbo + SDXL Lightning to featured models
10. Add `fast_gen` / `scheduler_class` / `scheduler_config` to RemoteModel
11. Update engine dispatch to handle fast-gen overrides
12. Benchmark: LCM 4-step, LCM + DeepCache + ToMe, Turbo, Lightning
13. Frontend: fast-gen UX (hide negative prompt, adjust step slider, badges)

### Phase 4: Core ML Backend (Days 7-10)
14. Create `backend_coreml.py` with load/generate/unload
15. Create `coreml_convert.py` conversion utility
16. Add Core ML dispatch to engine (MLX → Core ML → Diffusers)
17. Add background conversion API endpoint
18. Test with pre-converted models from Apple's Hub
19. Test converting DreamShaper 8 (custom fine-tune)
20. Benchmark: Core ML vs Diffusers/MPS for same model
21. Frontend: "Optimize for Apple Silicon" button, Core ML badge

### Phase 5: Stack Everything (Day 11)
22. Test DeepCache + ToMe on Core ML pipeline (may not be compatible — Core ML uses its own UNet)
23. Test LCM-LoRA with Core ML (may need separate conversion)
24. Run full benchmark matrix across all combinations
25. Set optimal defaults based on results

---

## Testing Checklist

### Stream 1: DeepCache + ToMe
- [ ] DeepCache enables on SD 1.5 MPS without crash
- [ ] DeepCache enables on SDXL MPS without crash
- [ ] ToMe patches SD 1.5 pipeline on MPS
- [ ] ToMe patches SDXL pipeline on MPS
- [ ] Both stack without conflict
- [ ] Neither applied to FLUX models
- [ ] `_disable_deepcache()` and `_remove_tome()` called on unload
- [ ] ImportError handled gracefully (both optional)
- [ ] Benchmark shows measurable speedup on MPS

### Stream 2: Fast-Gen
- [ ] LCM-LoRA loads on SD 1.5 pipeline
- [ ] LCM-LoRA loads on SDXL pipeline
- [ ] LCMScheduler swaps in correctly
- [ ] `remove_lcm_mode` restores DPM++ scheduler
- [ ] SDXL Turbo generates at 4 steps with `guidance_scale=0`
- [ ] SDXL Lightning generates at 4 steps
- [ ] Fast-gen clamps steps to max 8
- [ ] Fast-gen forces `guidance_scale=0` and drops negative prompt
- [ ] Frontend hides negative prompt for fast-gen models
- [ ] Frontend adjusts step slider range
- [ ] `fast_gen` field propagates through API to frontend

### Stream 3: Core ML
- [ ] `is_available()` returns False on non-macOS
- [ ] `has_cached_model()` checks for required .mlpackage files
- [ ] SD 1.5 converts via `coreml_convert.py` (ORIGINAL attention)
- [ ] Converted model loads and generates an image
- [ ] Core ML dispatch fires when cache exists, skips when not
- [ ] Falls back to Diffusers on Core ML failure
- [ ] Background conversion endpoint starts without blocking
- [ ] Pre-converted models download from Apple's Hub
- [ ] Custom fine-tune converts successfully (DreamShaper 8)
- [ ] If DreamShaper conversion fails: document which ops caused failure, add to scope exclusions, mark model as "Core ML incompatible" in featured models

**DreamShaper conversion fallback:** DreamShaper 8 is a community fine-tune with potential non-standard UNet modifications. Apple's `torch2coreml` converter expects standard diffusers pipeline structure. If conversion fails with unsupported op errors, document the failure mode and add a `coreml_compatible: bool` field to `RemoteModel` so the UI can hide the "Optimize for Apple Silicon" button for incompatible models. Don't block the entire Core ML stream on one fine-tune — base SD 1.5 and SDXL are the priority targets.

### Stream 4: Benchmarks
- [ ] `python -m flopsy.benchmark --model runwayml/stable-diffusion-v1-5 --runs 3` completes
- [ ] `--all` flag runs full matrix
- [ ] Results saved to JSON in `~/.flopsy/benchmarks/`
- [ ] Summary table prints to stdout
- [ ] API endpoint returns timing results
- [ ] `dispatch_overhead_ms` is populated and <100ms for standard generations (validates Rust rewrite ceiling estimate)

### General
- [ ] `ruff check .` passes
- [ ] `npm run build` passes
- [ ] All new dependencies are optional (graceful ImportError)
- [ ] No regressions on CUDA path (optimizations are MPS/macOS only where applicable)

---

## Scope Exclusions

1. **No Core ML for FLUX** — mflux/MLX is the FLUX path on Apple Silicon
2. **No Core ML for SD3** — conversion tooling doesn't support it yet
3. **No channels_last on MPS** — confirmed CUDA-only, no benefit on Metal
4. **No torch.compile on MPS** — still broken, causes silent hangs
5. **No batch generation** — MPS doesn't support batch_size > 1 reliably
6. **No ANE-specific tuning** — ORIGINAL attention is faster than SPLIT_EINSUM on Mac
7. **No img2img / inpaint** — separate spec
8. **No quality metrics in benchmark** — CLIP score / perceptual hash deferred to v2
9. **No Rust rewrite of inference backend** — see "Rust Rewrite Assessment" below

---

## Rust Rewrite Assessment

**Question evaluated:** Should the Python backend be rewritten in Rust for additional performance?

**Verdict: No — the performance ceiling is too low and the ecosystem isn't ready.**

### Why Python stays (for now)

The four streams in this spec attack GPU-bound bottlenecks: redundant UNet passes (DeepCache), redundant attention tokens (ToMe), excessive denoising steps (LCM/Turbo/Lightning), and suboptimal GPU dispatch (Core ML). Python's role is orchestration — it calls into C++/Metal kernels. The host-language overhead is single-digit milliseconds per generation, while each UNet forward pass takes 50–200ms on MPS.

Key research findings:
- **Candle (HuggingFace's Rust ML framework) is measurably slower than PyTorch diffusers for Stable Diffusion** on Apple Silicon. Multiple users report this on HF forums and GitHub issues. The Candle Metal backend is less optimized for the specific attention and convolution patterns in diffusion models.
- **DeepCache, ToMe, and LCM-LoRA have no Rust equivalents.** These libraries work by patching PyTorch pipeline internals. The ~3–5x DeepCache+ToMe speedup and the 5x LCM step reduction are Python/diffusers-only.
- **Core ML SD pipeline is Python/Swift only.** Apple's `ml-stable-diffusion` library — the only production-tested Core ML path for Stable Diffusion — has no Rust bindings. A Rust reimplementation would be a multi-month effort.
- **The estimated Rust rewrite ceiling is ~2–5% of total generation time**, based on the ratio of host-language orchestration time (~10–50ms) to total generation time (~2–30s). Stream 4's `dispatch_overhead_ms` metric will validate this estimate with real data. The spec's existing optimizations stack to potentially 10–15x faster generation. Rust adds noise on top of that.

### What Rust *could* help with (not this sprint)

1. **Hybrid Rust server + PyO3 bridge:** Replace the Python FastAPI sidecar with a Rust HTTP server (axum/actix) that calls PyTorch via PyO3. This eliminates the sidecar process, simplifies Tauri integration (direct Rust commands instead of HTTP), reduces startup time by ~3–5s, and shrinks memory overhead by ~400–800MB. Inference stays in Python — only the server shell moves to Rust. This is an architecture improvement, not a performance one. **GIL caveat:** PyO3 requires holding the Python GIL for all Python calls. Long-running inference (2–30s) must release the GIL via `py.allow_threads()` to avoid blocking the Rust async runtime. Alternatively, spawn a dedicated Python thread pool for inference and communicate via channels. This is solvable but non-trivial — the current sidecar architecture gets process isolation for free.

2. **Metal 4 tensor-based inference engine (PoC late 2026, production 2027+):** Metal 4 (WWDC 2025, macOS 26+) introduces native tensor types in the Metal API. In theory, a Rust application could write Metal 4 compute shaders that operate on tensors directly via `objc2-metal`, bypassing all framework overhead. However: `objc2-metal` doesn't have Metal 4 bindings yet, the Burn framework has an open tracking issue (#3949) with no implementation, and nobody has shipped an SD pipeline on Metal 4 tensors in any language yet. Proof-of-concept exploration is feasible in late 2026 once macOS 26 ships and `objc2-metal` adds Metal 4 bindings. A production-quality Stable Diffusion pipeline on Metal 4 tensors is a 2027 effort.

3. **MLX-RS for FLUX (when 24GB support improves):** MLX-RS (v0.21.0, Dec 2025) provides Rust bindings to Apple's MLX. If FLUX quantization improves enough for 24GB Macs, MLX-RS could replace the Python mflux dependency. Not relevant to this sprint's SD/SDXL scope.

### Benchmark validation

To quantify the Python overhead ceiling and validate this decision with data, the benchmark harness (Stream 4) includes a `dispatch_overhead_ms` field (see Section 4a). Stream 4 benchmarks also include head-to-head Core ML vs Diffusers/MPS comparisons in `BENCHMARK_CONFIGS`, providing empirical validation that the current Python stack with Core ML dispatch is faster than any available alternative.

### Future spec

File a separate "Rust Architecture Evolution" spec covering: (1) Hybrid Rust server with PyO3 bridge, and (2) Metal 4 tensor exploration when the ecosystem matures.

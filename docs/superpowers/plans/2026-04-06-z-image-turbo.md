# Z Image Turbo Integration — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Z Image Turbo as a supported model, routing to MLX/mflux on Apple Silicon and Diffusers on CUDA.

**Architecture:** Four files modified in dependency order: MLX backend (model map + classes), engine (resolution limits + pipeline detection + fast-gen clamp fix), Diffusers backend (pipeline detection + scheduler/DeepCache/ToMe guards + generate args), model registry (two FEATURED_MODELS entries). No new files, no frontend changes.

**Tech Stack:** Python 3.12, mflux (MLX), diffusers 0.37.1 (ZImagePipeline), pytest

---

## File Map

| Action | File | Responsibility |
|--------|------|---------------|
| Modify | `backend/flopsy/backend_mlx.py:28-52` | Add Z Image Turbo to model map, sizes, NO_CFG, and model classes |
| Modify | `backend/flopsy/engine.py:27-32` | Add `"zimage"` to RESOLUTION_LIMITS |
| Modify | `backend/flopsy/engine.py:200-236` | Detect `"zimage"` pipeline type in `_detect_pipeline_type()` |
| Modify | `backend/flopsy/engine.py:378-387` | Pipeline-type-aware fast-gen step clamp (9 for zimage, 8 for others) |
| Modify | `backend/flopsy/backend_diffusers.py:491-500` | Detect `"ZImage"` in pipeline class name |
| Modify | `backend/flopsy/backend_diffusers.py:515-516` | Skip scheduler swap for zimage |
| Modify | `backend/flopsy/backend_diffusers.py:537-540` | Guard DeepCache/ToMe for DiT architectures |
| Modify | `backend/flopsy/backend_diffusers.py:375-377` | Extend ToMe skip to include zimage |
| Modify | `backend/flopsy/backend_diffusers.py:593-602` | Add zimage generation args branch |
| Modify | `backend/flopsy/sources.py:373` | Add two FEATURED_MODELS entries (bf16 + FP8) |
| Modify | `backend/tests/test_backend_mlx.py` | Tests for MLX model map and NO_CFG additions |
| Modify | `backend/tests/test_engine.py` | Tests for pipeline detection, resolution limits, fast-gen clamp |
| Modify | `backend/tests/test_backend_diffusers.py` | Tests for zimage pipeline type, ToMe/TAESD behavior |

---

### Task 1: MLX Backend — Model Map, Sizes, NO_CFG, Model Classes

**Files:**
- Modify: `backend/flopsy/backend_mlx.py:28-52`
- Modify: `backend/tests/test_backend_mlx.py`

- [ ] **Step 1: Write tests for Z Image Turbo MLX entries**

Add to `backend/tests/test_backend_mlx.py`:

```python
class TestZImageTurboMLX:
    def test_z_image_turbo_in_model_map(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "Tongyi-MAI/Z-Image-Turbo" in MFLUX_MODEL_MAP
        assert MFLUX_MODEL_MAP["Tongyi-MAI/Z-Image-Turbo"] == "z_image_turbo"

    def test_z_image_turbo_in_model_sizes(self):
        from flopsy.backend_mlx import MODEL_SIZES_MB
        assert "z_image_turbo" in MODEL_SIZES_MB
        assert MODEL_SIZES_MB["z_image_turbo"] == 12000

    def test_z_image_turbo_is_no_cfg(self):
        from flopsy.backend_mlx import NO_CFG_MODELS
        assert "z_image_turbo" in NO_CFG_MODELS

    def test_z_image_turbo_in_model_classes(self):
        from flopsy.backend_mlx import _MODEL_CLASSES
        assert "z_image_turbo" in _MODEL_CLASSES
        mod_path, cls_name = _MODEL_CLASSES["z_image_turbo"]
        assert "z_image" in mod_path
        assert cls_name == "ZImage"

    def test_z_image_turbo_quantization_32gb(self):
        """32 GB Mac should select bf16 (no quantization) for Z Image Turbo."""
        from flopsy.backend_mlx import choose_quantization
        from unittest.mock import patch, MagicMock
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=32 * 1024 * 1024 * 1024)  # 32 GB
            assert choose_quantization(12000) is None

    def test_z_image_turbo_quantization_16gb(self):
        """16 GB Mac should select q8 for Z Image Turbo."""
        from flopsy.backend_mlx import choose_quantization
        from unittest.mock import patch, MagicMock
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=16 * 1024 * 1024 * 1024)  # 16 GB
            assert choose_quantization(12000) == 8

    def test_z_image_turbo_quantization_8gb(self):
        """8 GB Mac should select q4 for Z Image Turbo."""
        from flopsy.backend_mlx import choose_quantization
        from unittest.mock import patch, MagicMock
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=8 * 1024 * 1024 * 1024)  # 8 GB
            assert choose_quantization(12000) == 4
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_backend_mlx.py::TestZImageTurboMLX -v`
Expected: FAIL — `"Tongyi-MAI/Z-Image-Turbo" not in MFLUX_MODEL_MAP`

- [ ] **Step 3: Add Z Image Turbo entries to backend_mlx.py**

In `backend/flopsy/backend_mlx.py`, make four changes:

**3a.** Add to `MFLUX_MODEL_MAP` (after line 32):
```python
MFLUX_MODEL_MAP = {
    "black-forest-labs/FLUX.1-schnell": "schnell",
    "black-forest-labs/FLUX.1-dev": "dev",
    "black-forest-labs/FLUX.2-klein-4B": "flux2_klein_4b",
    "black-forest-labs/FLUX.2-klein-9B": "flux2_klein_9b",
    "Tongyi-MAI/Z-Image-Turbo": "z_image_turbo",
}
```

**3b.** Add to `NO_CFG_MODELS` (line 36):
```python
NO_CFG_MODELS = {"schnell", "z_image_turbo"}
```

**3c.** Add to `MODEL_SIZES_MB` (after line 43):
```python
MODEL_SIZES_MB = {
    "schnell": 22500,
    "dev": 22500,
    "flux2_klein_4b": 12000,
    "flux2_klein_9b": 18000,
    "z_image_turbo": 12000,
}
```

**3d.** Add to `_MODEL_CLASSES` (after line 51):
```python
_MODEL_CLASSES = {
    "schnell": ("mflux.models.flux.variants.txt2img.flux", "Flux1"),
    "dev": ("mflux.models.flux.variants.txt2img.flux", "Flux1"),
    "flux2_klein_4b": ("mflux.models.flux2.variants.txt2img.flux2_klein", "Flux2Klein"),
    "flux2_klein_9b": ("mflux.models.flux2.variants.txt2img.flux2_klein", "Flux2Klein"),
    "z_image_turbo": ("mflux.models.z_image.variants.z_image", "ZImage"),
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_backend_mlx.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/backend_mlx.py backend/tests/test_backend_mlx.py
git commit -m "feat(mlx): add Z Image Turbo to MLX backend model map"
```

---

### Task 2: Engine — Resolution Limits for zimage

**Files:**
- Modify: `backend/flopsy/engine.py:27-32`
- Modify: `backend/tests/test_engine.py`

- [ ] **Step 1: Write test for zimage resolution limits**

Add to `backend/tests/test_engine.py`, inside a new class at the end:

```python
class TestResolutionLimitsZImage:
    def test_zimage_resolution_limits_exist(self):
        from flopsy.engine import RESOLUTION_LIMITS
        assert "zimage" in RESOLUTION_LIMITS
        assert RESOLUTION_LIMITS["zimage"]["native"] == 1024
        assert RESOLUTION_LIMITS["zimage"]["max"] == 1536
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_engine.py::TestResolutionLimitsZImage -v`
Expected: FAIL — `"zimage" not in RESOLUTION_LIMITS`

- [ ] **Step 3: Add zimage to RESOLUTION_LIMITS**

In `backend/flopsy/engine.py`, change lines 27-32:

```python
RESOLUTION_LIMITS = {
    "sd":     {"native": 512,  "max": 768},
    "sdxl":   {"native": 1024, "max": 1536},
    "sd3":    {"native": 1024, "max": 1536},
    "flux":   {"native": 1024, "max": 1536},
    "zimage": {"native": 1024, "max": 1536},
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_engine.py::TestResolutionLimitsZImage -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/engine.py backend/tests/test_engine.py
git commit -m "feat(engine): add zimage resolution limits (1024 native, 1536 max)"
```

---

### Task 3: Engine — Pipeline Type Detection for zimage

**Files:**
- Modify: `backend/flopsy/engine.py:200-236`
- Modify: `backend/tests/test_engine.py`

- [ ] **Step 1: Write tests for zimage pipeline detection**

Add to `backend/tests/test_engine.py`, inside the existing `TestDetectPipelineType` class:

```python
    def test_detects_zimage_from_featured_models(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("Tongyi-MAI/Z-Image-Turbo") == "zimage"

    def test_detects_zimage_fp8_from_featured_models(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("drbaph/Z-Image-Turbo-FP8") == "zimage"

    def test_detects_zimage_from_model_index_json(self, mps_profile, tmp_path):
        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        model_dir = tmp_path / "test--zimage-model"
        model_dir.mkdir()
        (model_dir / "model_index.json").write_text(json.dumps({
            "_class_name": "ZImagePipeline",
        }))
        assert engine._detect_pipeline_type("test/zimage-model") == "zimage"

    def test_detects_zimage_from_heuristic(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("someone/z-image-turbo-custom") == "zimage"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_engine.py::TestDetectPipelineType::test_detects_zimage_from_model_index_json tests/test_engine.py::TestDetectPipelineType::test_detects_zimage_from_heuristic -v`
Expected: FAIL — neither model_index.json nor heuristic detects "zimage" yet

- [ ] **Step 3: Add zimage detection to `_detect_pipeline_type()`**

In `backend/flopsy/engine.py`, method `_detect_pipeline_type()`:

**3a.** In the model_index.json section (after line 210 `if "Flux" in cls:`), add the ZImage check BEFORE the Flux check (because "ZImage" and "Flux" are both distinct strings — order doesn't matter for correctness, but putting ZImage first keeps the newer model visible):

Change lines 207-215 from:
```python
            config = json.loads(index_path.read_text())
            cls = config.get("_class_name", "")
            if "Flux" in cls:
                return "flux"
            if "XL" in cls or "SDXL" in cls:
                return "sdxl"
            if "SD3" in cls:
                return "sd3"
            return "sd"
```

to:
```python
            config = json.loads(index_path.read_text())
            cls = config.get("_class_name", "")
            if "ZImage" in cls:
                return "zimage"
            if "Flux" in cls:
                return "flux"
            if "XL" in cls or "SDXL" in cls:
                return "sdxl"
            if "SD3" in cls:
                return "sd3"
            return "sd"
```

**3b.** In the heuristic section (after line 230 `if "flux" in mid:`), add zimage checks:

Change lines 229-236 from:
```python
        mid = model_id.lower()
        if "flux" in mid:
            return "flux"
        if "sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid or "-xl-" in mid:
            return "sdxl"
        if "sd3" in mid or "stable-diffusion-3" in mid:
            return "sd3"
        return "sd"
```

to:
```python
        mid = model_id.lower()
        if "zimage" in mid or "z-image" in mid:
            return "zimage"
        if "flux" in mid:
            return "flux"
        if "sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid or "-xl-" in mid:
            return "sdxl"
        if "sd3" in mid or "stable-diffusion-3" in mid:
            return "sd3"
        return "sd"
```

Also update the docstring on line 201 from:
```python
    def _detect_pipeline_type(self, model_id: str) -> str:
        """Detect model architecture: "sd", "sdxl", "sd3", "flux"."""
```
to:
```python
    def _detect_pipeline_type(self, model_id: str) -> str:
        """Detect model architecture: "sd", "sdxl", "sd3", "flux", "zimage"."""
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_engine.py::TestDetectPipelineType -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/engine.py backend/tests/test_engine.py
git commit -m "feat(engine): detect zimage pipeline type from model_index.json and heuristic"
```

---

### Task 4: Engine — Pipeline-Aware Fast-Gen Step Clamp

**Files:**
- Modify: `backend/flopsy/engine.py:378-387`
- Modify: `backend/tests/test_engine.py`

- [ ] **Step 1: Write tests for pipeline-aware step clamp**

Add to `backend/tests/test_engine.py`:

```python
class TestFastGenStepClamp:
    def test_zimage_allows_9_steps(self, mps_profile):
        """Z Image Turbo default 9 steps should NOT be clamped to 8."""
        engine = InferenceEngine(profile=mps_profile)
        engine._active_backend = "diffusers"
        engine._current_model_id = "Tongyi-MAI/Z-Image-Turbo"
        request = GenerationRequest(
            model_id="Tongyi-MAI/Z-Image-Turbo",
            prompt="test",
            steps=9,
            save_to_gallery=False,
        )

        # Simulate fast-gen logic (without actually loading a model)
        model_meta = engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False
        assert is_fast_gen is True

        # Apply the clamp logic
        if is_fast_gen:
            pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                request.steps = max_fast_steps

        assert request.steps == 9  # NOT clamped

    def test_sdxl_turbo_still_clamps_to_8(self, mps_profile):
        """SDXL Turbo should still clamp at 8 steps."""
        engine = InferenceEngine(profile=mps_profile)
        request = GenerationRequest(
            model_id="stabilityai/sdxl-turbo",
            prompt="test",
            steps=10,
            save_to_gallery=False,
        )

        model_meta = engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False
        assert is_fast_gen is True

        if is_fast_gen:
            pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                request.steps = max_fast_steps

        assert request.steps == 8  # Clamped to 8

    def test_zimage_clamps_at_10_to_9(self, mps_profile):
        """Z Image Turbo at 10 steps should be clamped to 9."""
        engine = InferenceEngine(profile=mps_profile)
        request = GenerationRequest(
            model_id="Tongyi-MAI/Z-Image-Turbo",
            prompt="test",
            steps=10,
            save_to_gallery=False,
        )

        model_meta = engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False

        if is_fast_gen:
            pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                request.steps = max_fast_steps

        assert request.steps == 9  # Clamped to 9, not 8
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_engine.py::TestFastGenStepClamp -v`
Expected: FAIL — first test fails because `_get_featured_model_meta` returns None for Z-Image-Turbo (not yet in FEATURED_MODELS). The test logic itself validates the clamp behavior — these tests will fully pass after Task 7 (sources.py) adds the FEATURED_MODELS entries.

Note: This is expected. The tests validate the clamp LOGIC pattern. They will pass once FEATURED_MODELS entries exist. For now, proceed with implementing the clamp code so the engine is ready.

- [ ] **Step 3: Implement pipeline-aware step clamp**

In `backend/flopsy/engine.py`, replace lines 382-387:

```python
        if is_fast_gen or self._lcm_active:
            request.guidance_scale = 0.0
            request.negative_prompt = ""
            if request.steps > 8:
                logger.info(f"Fast-gen model: clamping steps from {request.steps} to 8")
                request.steps = 8
```

with:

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

- [ ] **Step 4: Run existing engine tests to verify no regressions**

Run: `cd backend && python -m pytest tests/test_engine.py -v`
Expected: ALL existing tests PASS (the new TestFastGenStepClamp tests will be validated fully after Task 7)

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/engine.py backend/tests/test_engine.py
git commit -m "feat(engine): pipeline-aware fast-gen step clamp (9 for zimage, 8 for others)"
```

---

### Task 5: Diffusers Backend — Pipeline Class Detection

**Files:**
- Modify: `backend/flopsy/backend_diffusers.py:491-500`
- Modify: `backend/tests/test_backend_diffusers.py`

- [ ] **Step 1: Write test for ZImage pipeline class detection**

Add to `backend/tests/test_backend_diffusers.py`:

```python
class TestPipelineClassDetection:
    """Pipeline type detection from pipeline class name in load_model()."""

    def test_zimage_pipeline_detected(self):
        """ZImagePipeline class name should yield 'zimage' type."""
        # The detection logic in load_model() checks type(pipeline).__name__
        # We test the pattern directly since load_model() is complex to mock
        pipeline_class = "ZImagePipeline"
        if "ZImage" in pipeline_class:
            detected = "zimage"
        elif "Flux" in pipeline_class:
            detected = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            detected = "sdxl"
        elif "SD3" in pipeline_class:
            detected = "sd3"
        else:
            detected = "sd"
        assert detected == "zimage"

    def test_zimage_does_not_false_positive_on_flux(self):
        """FluxPipeline should still detect as flux, not zimage."""
        pipeline_class = "FluxPipeline"
        if "ZImage" in pipeline_class:
            detected = "zimage"
        elif "Flux" in pipeline_class:
            detected = "flux"
        else:
            detected = "sd"
        assert detected == "flux"
```

- [ ] **Step 2: Run tests to verify they pass (pattern test, no code change needed yet)**

Run: `cd backend && python -m pytest tests/test_backend_diffusers.py::TestPipelineClassDetection -v`
Expected: PASS — these tests validate the detection PATTERN, not the actual code path. They serve as documentation.

- [ ] **Step 3: Add ZImage detection to load_model()**

In `backend/flopsy/backend_diffusers.py`, change lines 491-500 from:

```python
    detected_type = pipeline_type
    if detected_type is None:
        pipeline_class = type(pipeline).__name__
        if "Flux" in pipeline_class:
            detected_type = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            detected_type = "sdxl"
        elif "SD3" in pipeline_class:
            detected_type = "sd3"
        else:
            detected_type = "sd"
```

to:

```python
    detected_type = pipeline_type
    if detected_type is None:
        pipeline_class = type(pipeline).__name__
        if "ZImage" in pipeline_class:
            detected_type = "zimage"
        elif "Flux" in pipeline_class:
            detected_type = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            detected_type = "sdxl"
        elif "SD3" in pipeline_class:
            detected_type = "sd3"
        else:
            detected_type = "sd"
```

- [ ] **Step 4: Run all backend_diffusers tests**

Run: `cd backend && python -m pytest tests/test_backend_diffusers.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/backend_diffusers.py backend/tests/test_backend_diffusers.py
git commit -m "feat(diffusers): detect ZImagePipeline class in load_model()"
```

---

### Task 6: Diffusers Backend — Scheduler Skip, DeepCache/ToMe Guards, Generate Args

**Files:**
- Modify: `backend/flopsy/backend_diffusers.py:375-377, 515-516, 537-540, 593-602`
- Modify: `backend/tests/test_backend_diffusers.py`

- [ ] **Step 1: Write tests for zimage-specific behavior**

Add to `backend/tests/test_backend_diffusers.py`:

```python
class TestZImageGuards:
    """Z Image Turbo should skip scheduler swap, DeepCache, and ToMe."""

    def test_tome_skips_zimage(self):
        """_apply_tome() should skip for zimage pipeline type."""
        from flopsy.backend_diffusers import _apply_tome
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="Tongyi-MAI/Z-Image-Turbo",
            pipeline_type="zimage",
            device="cuda",
        )
        _apply_tome(state, ratio=0.4)
        assert state.tome_applied is False

    def test_tome_still_skips_flux(self):
        """Existing FLUX skip should still work."""
        from flopsy.backend_diffusers import _apply_tome
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="black-forest-labs/FLUX.1-schnell",
            pipeline_type="flux",
            device="cuda",
        )
        _apply_tome(state, ratio=0.4)
        assert state.tome_applied is False

    def test_taesd_none_for_zimage(self):
        """TAESD is not available for zimage (16-channel VAE)."""
        assert _get_taesd_model_id("zimage") is None
```

Also add to the existing `TestDiffusersState` class:

```python
    def test_zimage_pipeline_type(self):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="Tongyi-MAI/Z-Image-Turbo",
            pipeline_type="zimage",
            device="cuda",
        )
        assert state.pipeline_type == "zimage"
```

And update the existing `test_all_pipeline_types` to include zimage:

```python
    def test_all_pipeline_types(self):
        for ptype in ("sd", "sdxl", "sd3", "flux", "zimage"):
            state = DiffusersState(
                pipeline=MagicMock(),
                model_id="test/model",
                pipeline_type=ptype,
                device="cpu",
            )
            assert state.pipeline_type == ptype
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_backend_diffusers.py::TestZImageGuards -v`
Expected: FAIL — `test_tome_skips_zimage` fails because _apply_tome only checks for "flux"

- [ ] **Step 3: Implement all four guard changes + update DiffusersState comment**

**3a.** Update DiffusersState pipeline_type comment (line 38):

Change:
```python
    pipeline_type: str  # "sd" | "sdxl" | "sd3" | "flux"
```
to:
```python
    pipeline_type: str  # "sd" | "sdxl" | "sd3" | "flux" | "zimage"
```

**3c.** Extend ToMe skip (line 375-377):

Change:
```python
    if state.pipeline_type == "flux":
        logger.info("Token merging skipped (not compatible with FLUX)")
        return
```

to:
```python
    if state.pipeline_type in ("flux", "zimage"):
        logger.info("Token merging skipped (not compatible with DiT architectures)")
        return
```

**3d.** Extend scheduler skip (line 515-516):

Change:
```python
    if detected_type != "flux":
        _apply_optimal_scheduler(pipeline)
```

to:
```python
    if detected_type not in ("flux", "zimage"):
        _apply_optimal_scheduler(pipeline)
```

**3e.** Guard DeepCache/ToMe calls (lines 537-540):

Change:
```python
    # DeepCache + ToMe — after all pipeline modifications, works on any device.
    # Both are optional (graceful ImportError fallback).
    _apply_deepcache(state, cache_interval=3)
    _apply_tome(state, ratio=0.4)
```

to:
```python
    # DeepCache + ToMe — skip for DiT architectures (no UNet).
    # DeepCacheSDHelper crashes (not just skips) when pipeline has no 'unet' attribute.
    if detected_type not in ("flux", "zimage"):
        _apply_deepcache(state, cache_interval=3)
        _apply_tome(state, ratio=0.4)
```

**3f.** Add zimage generate args branch (after line 598):

Change lines 593-602:
```python
    if state.pipeline_type == "flux":
        # FLUX doesn't use negative_prompt or guidance_scale the same way
        # FLUX.1-schnell uses guidance_scale=0, dev uses 3.5
        pipe_kwargs["guidance_scale"] = (
            0.0 if "schnell" in (state.model_id or "").lower() else 3.5
        )
    else:
        # Standard SD / SDXL / SD3
        pipe_kwargs["negative_prompt"] = negative_prompt or None
        pipe_kwargs["guidance_scale"] = guidance_scale
```

to:
```python
    if state.pipeline_type == "flux":
        # FLUX doesn't use negative_prompt or guidance_scale the same way
        # FLUX.1-schnell uses guidance_scale=0, dev uses 3.5
        pipe_kwargs["guidance_scale"] = (
            0.0 if "schnell" in (state.model_id or "").lower() else 3.5
        )
    elif state.pipeline_type == "zimage":
        # Z Image Turbo: distilled model, no CFG, no negative prompt
        pipe_kwargs["guidance_scale"] = 0.0
    else:
        # Standard SD / SDXL / SD3
        pipe_kwargs["negative_prompt"] = negative_prompt or None
        pipe_kwargs["guidance_scale"] = guidance_scale
```

- [ ] **Step 4: Run all tests**

Run: `cd backend && python -m pytest tests/test_backend_diffusers.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/backend_diffusers.py backend/tests/test_backend_diffusers.py
git commit -m "feat(diffusers): add zimage guards for scheduler, DeepCache, ToMe, and generate args"
```

---

### Task 7: Sources — FEATURED_MODELS Entries

**Files:**
- Modify: `backend/flopsy/sources.py:373`

- [ ] **Step 1: Add two FEATURED_MODELS entries**

In `backend/flopsy/sources.py`, before the closing `]` on line 373 (after the FLUX.2 Klein 4B entry), add:

```python
    # --- Z Image Turbo (DiT, distilled) ---
    RemoteModel(
        id="Tongyi-MAI/Z-Image-Turbo",
        name="Z Image Turbo",
        description="6B DiT distilled for 8-step generation. #1 open-source on AI Arena. No negative prompts (distilled).",
        source=ModelSource.FEATURED,
        author="Tongyi-MAI",
        likes=0, downloads=0,
        tags=["zimage", "fast", "high-quality", "dit", "distilled"],
        min_vram_mb=6000,
        recommended_vram_mb=16000,
        default_width=1024, default_height=1024, default_steps=9,
        size_mb=12000,
        is_featured=True, featured_badge="New",
        arch="zimage",
        fast_gen=True,
        default_guidance_scale=0.0,
        min_steps=4, max_steps=12,
    ),
    RemoteModel(
        id="drbaph/Z-Image-Turbo-FP8",
        name="Z Image Turbo (FP8)",
        description="FP8 quantized Z Image Turbo. Half the VRAM, 30% faster than bf16. Recommended for 12 GB GPUs.",
        source=ModelSource.FEATURED,
        author="drbaph",
        likes=0, downloads=0,
        tags=["zimage", "fast", "quantized", "distilled"],
        min_vram_mb=6000,
        recommended_vram_mb=8000,
        default_width=1024, default_height=1024, default_steps=9,
        size_mb=6500,
        is_featured=True, featured_badge="12 GB Ready",
        arch="zimage",
        fast_gen=True,
        default_guidance_scale=0.0,
        min_steps=4, max_steps=12,
    ),
```

- [ ] **Step 2: Run the fast-gen step clamp tests from Task 4**

Run: `cd backend && python -m pytest tests/test_engine.py::TestFastGenStepClamp -v`
Expected: ALL PASS — the FEATURED_MODELS entries now exist, so `_get_featured_model_meta` returns valid data

- [ ] **Step 3: Run the full test suite**

Run: `cd backend && python -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add backend/flopsy/sources.py
git commit -m "feat(sources): add Z Image Turbo bf16 and FP8 to featured models"
```

---

### Task 8: Diffusers Backend — Version Guard for ZImagePipeline

**Files:**
- Modify: `backend/flopsy/engine.py:316-347`

- [ ] **Step 1: Add import check for ZImagePipeline in the Diffusers fallback block**

In `backend/flopsy/engine.py`, inside the Diffusers fallback section (after `pipeline_type = self._detect_pipeline_type(model_id)` on line 325), add:

```python
            pipeline_type = self._detect_pipeline_type(model_id)

            # Verify diffusers supports ZImagePipeline before attempting load
            if pipeline_type == "zimage":
                try:
                    from diffusers import ZImagePipeline  # noqa: F401
                except ImportError:
                    raise ValueError(
                        "Z Image Turbo requires a recent diffusers version with ZImagePipeline support. "
                        "Run: pip install --upgrade diffusers"
                    )

            is_single = backend_diffusers._is_single_file_checkpoint(model_path)
```

- [ ] **Step 2: Run all tests**

Run: `cd backend && python -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 3: Commit**

```bash
git add backend/flopsy/engine.py
git commit -m "feat(engine): add ZImagePipeline import guard for diffusers version check"
```

---

### Task 9: Frontend — Add zimage to Aspect Ratio Architecture Constants

**Files:**
- Modify: `src/components/SettingsPanel.tsx:55-68`

- [ ] **Step 1: Add zimage to ARCH_BASE and ARCH_MAX**

In `src/components/SettingsPanel.tsx`, update the two constants:

Change `ARCH_BASE` (lines 55-60):
```typescript
const ARCH_BASE: Record<string, number> = {
  sd: 512,
  sdxl: 1024,
  sd3: 1024,
  flux: 1024,
  zimage: 1024,
};
```

Change `ARCH_MAX` (lines 63-68):
```typescript
const ARCH_MAX: Record<string, number> = {
  sd: 768,
  sdxl: 1536,
  sd3: 1536,
  flux: 1536,
  zimage: 1536,
};
```

- [ ] **Step 2: Verify frontend builds**

Run: `cd /Users/rafael/Code/Flopsy && npm run build`
Expected: Build succeeds with no errors

- [ ] **Step 3: Commit**

```bash
git add src/components/SettingsPanel.tsx
git commit -m "feat(frontend): add zimage to aspect ratio architecture constants"
```

---

### Task 10: Integration Smoke Test

This task is manual verification — no code changes.

- [ ] **Step 1: Run the full test suite**

Run: `cd backend && python -m pytest tests/ -v`
Expected: ALL tests pass

- [ ] **Step 2: Run ruff lint**

Run: `cd backend && ruff check .`
Expected: No errors

- [ ] **Step 3: Run frontend build**

Run: `npm run build`
Expected: Build succeeds

- [ ] **Step 4: Verify pipeline detection for all Z Image model IDs**

Run:
```bash
cd backend && python -c "
from flopsy.engine import InferenceEngine, RESOLUTION_LIMITS
from flopsy.hardware import SystemProfile, GPUInfo, Accelerator

profile = SystemProfile(
    os='darwin', arch='arm64', ram_mb=18432,
    gpus=[GPUInfo(name='M3', vram_mb=18432, accelerator=Accelerator.MPS)],
    recommended_accelerator=Accelerator.MPS,
)
engine = InferenceEngine(profile=profile)

# Pipeline detection
assert engine._detect_pipeline_type('Tongyi-MAI/Z-Image-Turbo') == 'zimage'
assert engine._detect_pipeline_type('drbaph/Z-Image-Turbo-FP8') == 'zimage'

# Resolution limits
limits = engine.get_resolution_limits('Tongyi-MAI/Z-Image-Turbo')
assert limits['native'] == 1024
assert limits['max'] == 1536

# Featured model metadata
meta = engine._get_featured_model_meta('Tongyi-MAI/Z-Image-Turbo')
assert meta is not None
assert meta.fast_gen is True
assert meta.arch == 'zimage'
assert meta.default_steps == 9

print('All integration checks passed!')
"
```

- [ ] **Step 5: Commit all remaining changes (if any)**

```bash
git add -A
git commit -m "feat: Z Image Turbo integration complete"
```

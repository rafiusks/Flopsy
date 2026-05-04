"""
MLX-native inference backend for FLUX/DiT models on Apple Silicon.
Uses mflux library. Only imported on macOS when mflux is installed.
"""

from __future__ import annotations
import gc
import logging
import os
import platform
import time
import types
from dataclasses import dataclass

import psutil

# Defer Metal kernel compilation to first use — reduces library load time.
# The first invocation of each kernel has a one-time compilation cost (100ms–few seconds),
# but subsequent runs are instant. Net positive for repeated generation sessions.
os.environ.setdefault("MLX_METAL_JIT", "1")

logger = logging.getLogger(__name__)


def is_available() -> bool:
    """Check if mflux is installed and we're on macOS."""
    try:
        import mflux  # noqa: F401
        return platform.system() == "Darwin"
    except ImportError:
        return False


# HuggingFace model ID → (mflux config name, model class path, approx size MB)
MFLUX_MODEL_MAP = {
    "black-forest-labs/FLUX.1-schnell": "schnell",
    "black-forest-labs/FLUX.1-dev": "dev",
    "black-forest-labs/FLUX.2-klein-4B": "flux2_klein_4b",
    "black-forest-labs/FLUX.2-klein-9B": "flux2_klein_9b",
    "Tongyi-MAI/Z-Image-Turbo": "z_image_turbo",
    "filipstrand/Z-Image-Turbo-mflux-4bit": "z_image_turbo",
}

# Pre-quantized model paths — load with quantize=None, weights already quantized.
# Maps model_id → (mflux HF repo path, effective quantize level for display).
PREQUANTIZED_MODELS = {
    "filipstrand/Z-Image-Turbo-mflux-4bit": ("filipstrand/Z-Image-Turbo-mflux-4bit", 4),
}

# Models where guidance should be 0 or omitted (distilled, no CFG)
NO_CFG_MODELS = {"schnell", "z_image_turbo"}

# Approximate fp16 model sizes in MB for quantization decisions
MODEL_SIZES_MB = {
    "schnell": 22500,
    "dev": 22500,
    "flux2_klein_4b": 12000,
    "flux2_klein_9b": 18000,
    "z_image_turbo": 12000,
}

# Config name → (class import path, class name)
_MODEL_CLASSES = {
    "schnell": ("mflux.models.flux.variants.txt2img.flux", "Flux1"),
    "dev": ("mflux.models.flux.variants.txt2img.flux", "Flux1"),
    "flux2_klein_4b": ("mflux.models.flux2.variants.txt2img.flux2_klein", "Flux2Klein"),
    "flux2_klein_9b": ("mflux.models.flux2.variants.txt2img.flux2_klein", "Flux2Klein"),
    "z_image_turbo": ("mflux.models.z_image.variants.z_image", "ZImage"),
}


@dataclass
class MLXState:
    model: object          # Flux1 instance
    model_id: str
    mflux_name: str
    quantize: int | None   # None, 4, or 8
    prompt_cache_hits: int = 0
    prompt_cache_misses: int = 0


def choose_quantization(model_size_mb: int) -> int | None:
    """Pick quantization level based on currently available memory.

    Uses live psutil reading (available, not total) so it accounts for
    Chrome, Slack, etc. eating memory at decision time.

    Inference needs ~2x model weight size (weights + activations + KV cache).
    Being too aggressive with precision causes memory pressure → swap → slow.
    """
    available_mb = psutil.virtual_memory().available // (1024 * 1024)
    usable = available_mb - 4000  # Reserve 4 GB for OS + other apps during inference

    # Estimate runtime memory need as ~2x weight size
    runtime_fp16 = model_size_mb * 2
    runtime_q8 = model_size_mb * 1.0  # q8 weights ~50% smaller, plus activations

    if usable >= runtime_fp16:
        return None
    elif usable >= runtime_q8:
        return 8
    else:
        return 4


def load_model(model_id: str, quantize: int | None = None) -> MLXState:
    """Load a FLUX model via mflux.

    mflux manages its own weight downloads via HuggingFace Hub cache.
    Do NOT pass local Diffusers-format weights — mflux needs its own format.
    """
    mflux_name = MFLUX_MODEL_MAP.get(model_id)
    if not mflux_name:
        raise ValueError(f"Model {model_id} not supported by MLX backend. "
                         f"Supported: {list(MFLUX_MODEL_MAP.keys())}")

    # Pre-quantized models: skip quantization, pass model_path instead
    prequant = PREQUANTIZED_MODELS.get(model_id)
    if prequant:
        model_path, display_quant = prequant
        quantize = None  # Weights already quantized
        logger.info(f"Loading {model_id} via mflux as '{mflux_name}' (pre-quantized q{display_quant})")
    else:
        model_path = None
        display_quant = quantize
        q_label = f" (q{quantize})" if quantize else ""
        logger.info(f"Loading {model_id} via mflux as '{mflux_name}'{q_label}")

    import importlib
    from mflux.models.flux.variants.txt2img.flux import ModelConfig

    # Resolve model class dynamically
    class_info = _MODEL_CLASSES.get(mflux_name)
    if not class_info:
        raise ValueError(f"No model class mapping for '{mflux_name}'")
    module = importlib.import_module(class_info[0])
    model_cls = getattr(module, class_info[1])

    # Get the config for this model
    config_fn = getattr(ModelConfig, mflux_name, None)
    if config_fn is None:
        raise ValueError(f"ModelConfig has no config for '{mflux_name}'")

    load_kwargs = {
        "model_config": config_fn(),
        "quantize": quantize,
    }
    if model_path:
        load_kwargs["model_path"] = model_path

    model = model_cls(**load_kwargs)

    _compile_vae_decode(model)
    _compile_scheduler_step(model)

    state = MLXState(model=model, model_id=model_id,
                     mflux_name=mflux_name, quantize=display_quant)
    _install_prompt_cache(model, state)
    return state


def _compile_vae_decode(model) -> None:
    """Compile the VAE decoder forward pass with mx.compile().

    The VAE decoder is a pure feed-forward conv network (16ch→3ch RGB via
    four UpDecoderBlocks). Unlike the DiT transformer, mflux doesn't compile
    this — but it's a fixed graph with no Python control flow, making it an
    ideal mx.compile target.

    Follows the same pattern as mflux's _predict(): wrap the nn.Module call
    in a plain function, compile it, then monkey-patch VAE.decode to use it.
    Skips M1/M2 where compilation overhead exceeds the benefit.
    """
    try:
        from mflux.utils.apple_silicon import AppleSiliconUtil
        import mlx.core as mx

        if AppleSiliconUtil.is_m1_or_m2():
            logger.debug("Skipping VAE decode compile on M1/M2 (compilation overhead)")
            return

        vae = model.vae
        decoder = vae.decoder

        # Wrap decoder __call__ in a plain function, then compile —
        # same pattern mflux uses for the transformer predict function.
        def _decode_fn(scaled_latents: mx.array) -> mx.array:
            return decoder(scaled_latents)

        compiled_decode = mx.compile(_decode_fn)

        # Stash the compiled function on the VAE instance
        vae._compiled_decoder = compiled_decode

        # Monkey-patch VAE.decode to route through the compiled decoder.
        # Reproduces the original VAE.decode logic (dim fixup + scaling)
        # but calls _compiled_decoder instead of self.decoder().
        def fast_decode(self, latents: mx.array) -> mx.array:
            if latents.ndim == 5:
                latents = latents[:, :, 0, :, :]
            scaled_latents = (latents / self.scaling_factor) + self.shift_factor
            decoded = self._compiled_decoder(scaled_latents)
            return decoded[:, :, None, :, :]

        vae.decode = types.MethodType(fast_decode, vae)
        logger.info("VAE decoder compiled with mx.compile()")

    except Exception as e:
        logger.warning(f"Failed to compile VAE decoder, falling back to eager: {e}")


def _compile_scheduler_step(model) -> None:
    """Compile the LinearScheduler.step with mx.compile(shapeless=True).

    FLUX's FlowMatchEulerDiscreteScheduler already has a compiled _step()
    function, but Z-Image's LinearScheduler doesn't. The math is identical
    (latents + noise * dt), so the same compilation approach applies.

    Uses shapeless=True since the latent shape varies with resolution but
    the computation graph is always the same. This lets MLX fuse the dtype
    cast + multiply + add into a single kernel instead of materializing
    intermediates.
    """
    try:
        from functools import partial
        from mflux.models.common.schedulers.linear_scheduler import LinearScheduler
        import mlx.core as mx

        # Check if the model will use LinearScheduler (Z-Image does)
        # We patch the class method so any future scheduler instance gets it too.
        if hasattr(LinearScheduler.step, '_flopsy_compiled'):
            logger.debug("LinearScheduler.step already compiled")
            return

        @partial(mx.compile, shapeless=True)
        def _compiled_step(noise, latents, sigma_next, sigma_curr):
            dt = (sigma_next - sigma_curr).astype(latents.dtype)
            return latents + noise.astype(latents.dtype) * dt

        def fast_step(self, noise, timestep, latents, **kwargs):
            return _compiled_step(noise, latents,
                                  self._sigmas[timestep + 1],
                                  self._sigmas[timestep])

        fast_step._flopsy_compiled = True
        LinearScheduler.step = fast_step
        logger.info("LinearScheduler.step compiled with mx.compile(shapeless=True)")

    except Exception as e:
        logger.warning(f"Failed to compile scheduler step: {e}")


# Maximum number of cached prompt embeddings before eviction.
# Each entry is ~100-250 KB (tokens × 2560 × bf16). 16 entries ≈ 4 MB worst case.
_PROMPT_CACHE_MAX = 16


def _install_prompt_cache(model, state: MLXState) -> None:
    """Cache text encoder outputs so repeated prompts skip the Qwen3 forward pass.

    The Z-Image text encoder is a 36-layer, 2560-dim Qwen3 transformer (~7 GB).
    For the common "same prompt, vary seeds" workflow, re-encoding the identical
    prompt every generation is pure waste. This patches _encode_prompts on the
    model instance to return cached embeddings when the prompt matches.

    Cache key is (prompt, negative_prompt, guidance) — covers both CFG and
    non-CFG paths. Embeddings are small (~100-250 KB each) so we keep up to
    _PROMPT_CACHE_MAX entries before clearing the oldest.
    """
    try:
        # Grab the original unbound method from the class so we can call it
        # with self explicitly — avoids infinite recursion from instance lookup.
        original_fn = type(model)._encode_prompts

        # Stash the cache dict on the model so it's accessible from the patch
        # and gets freed automatically when the model is unloaded.
        model._prompt_cache = {}

        def cached_encode_prompts(self, *, prompt, negative_prompt, guidance):
            cache_key = (prompt, negative_prompt or "", guidance)
            cached = self._prompt_cache.get(cache_key)
            if cached is not None:
                state.prompt_cache_hits += 1
                logger.debug("Prompt cache hit (%d hits, %d misses)",
                             state.prompt_cache_hits, state.prompt_cache_misses)
                return cached

            # Cache miss — run the full text encoder
            state.prompt_cache_misses += 1
            result = original_fn(
                self, prompt=prompt, negative_prompt=negative_prompt, guidance=guidance,
            )

            # Evict all if we've hit the max (simple strategy, tiny entries)
            if len(self._prompt_cache) >= _PROMPT_CACHE_MAX:
                self._prompt_cache.clear()
                logger.debug("Prompt cache evicted (hit max %d entries)", _PROMPT_CACHE_MAX)

            self._prompt_cache[cache_key] = result
            logger.debug("Prompt cached (%d entries)", len(self._prompt_cache))
            return result

        model._encode_prompts = types.MethodType(cached_encode_prompts, model)
        logger.info("Prompt embedding cache installed (max %d entries)", _PROMPT_CACHE_MAX)

    except Exception as e:
        logger.warning(f"Failed to install prompt cache: {e}")


def generate(
    state: MLXState,
    prompt: str,
    width: int,
    height: int,
    steps: int,
    seed: int,
    guidance_scale: float = 3.5,
    step_callback=None,
):
    """Generate image. Returns (PIL.Image, BackendMetrics)."""
    from flopsy.engine import BackendMetrics

    generate_kwargs = {
        "seed": seed,
        "prompt": prompt,
        "num_inference_steps": steps,
        "height": height,
        "width": width,
    }

    # Wire guidance for non-distilled models (dev benefits from ~3.5)
    if state.mflux_name not in NO_CFG_MODELS:
        generate_kwargs["guidance"] = guidance_scale

    # Snapshot and restore in_loop callbacks so our reporter doesn't accumulate
    original_in_loop = list(state.model.callbacks.in_loop)

    # Register step progress callback via mflux's CallbackRegistry.
    # The model holds a CallbackRegistry at .callbacks — we register an
    # object with call_in_loop() to get called each denoising step.
    if step_callback:
        class _StepReporter:
            def call_in_loop(self, t, seed, prompt, latents, config, time_steps):
                step_callback(t + 1, steps, None)
        state.model.callbacks.register(_StepReporter())

    # Clear MLX cache before generation to prevent memory pressure buildup
    try:
        import mlx.core as mx
        mx.metal.clear_cache()
    except (AttributeError, ImportError):
        pass

    start = time.perf_counter()
    try:
        result = state.model.generate_image(**generate_kwargs)
    finally:
        state.model.callbacks.in_loop = original_in_loop
    elapsed = time.perf_counter() - start

    # mflux returns GeneratedImage — extract PIL image
    image = result.image if hasattr(result, 'image') else result

    # Peak memory + clear cache after generation
    peak_mem = 0
    try:
        import mlx.core as mx
        peak_mem = mx.metal.get_peak_memory() // (1024 * 1024)
        mx.metal.clear_cache()
    except (AttributeError, ImportError):
        pass

    q_suffix = f"-q{state.quantize}" if state.quantize else ""
    metrics = BackendMetrics(
        time_seconds=round(elapsed, 2),
        iterations_per_second=round(steps / elapsed, 2) if elapsed > 0 else 0,
        peak_memory_mb=peak_mem,
        backend_name=f"mflux{q_suffix}",
    )

    # Log prompt cache stats when active
    total_cache = state.prompt_cache_hits + state.prompt_cache_misses
    if total_cache > 0:
        logger.info("Prompt cache: %d/%d hits (%.0f%%)",
                     state.prompt_cache_hits, total_cache,
                     100 * state.prompt_cache_hits / total_cache)

    return image, metrics


def unload(state: MLXState | None) -> None:
    """Free MLX memory aggressively.

    MLX uses Metal memory pools that aren't returned to the OS immediately.
    When switching to Diffusers/MPS, PyTorch needs that Metal memory.
    We must force MLX to release everything.
    """
    if state is not None:
        # Clear prompt cache before dropping model references
        if state.model is not None and hasattr(state.model, '_prompt_cache'):
            state.model._prompt_cache.clear()
        # Clear all references to model internals
        state.model = None
        del state
    # Multiple GC passes to catch reference cycles
    gc.collect()
    gc.collect()
    try:
        import mlx.core as mx
        # clear_cache releases the MLX memory pool back to the system
        if hasattr(mx, 'clear_cache'):
            mx.clear_cache()
        elif hasattr(mx.metal, 'clear_cache'):
            mx.metal.clear_cache()
        # Set cache limit to 0 temporarily to force release, then reset
        if hasattr(mx.metal, 'set_cache_limit'):
            mx.metal.set_cache_limit(0)
            mx.metal.set_cache_limit(0)  # Keep at 0 — let MLX re-expand on next use
    except (AttributeError, ImportError):
        pass
    gc.collect()
    logger.info("MLX model unloaded")

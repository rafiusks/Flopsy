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

# Process registry for external cancellation
_active_processes: dict[str, subprocess.Popen] = {}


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
    SPLIT_EINSUM is for iPhone/iPad where the ANE is relatively stronger.
    """
    safe_name = model_id.replace("/", "--").replace(":", "--")
    output_dir = COREML_CACHE_DIR / safe_name
    output_dir.mkdir(parents=True, exist_ok=True)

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

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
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

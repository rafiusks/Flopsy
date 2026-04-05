"""
Benchmark harness for comparing inference backends and optimizations.

Usage:
    python -m flopsy.benchmark --model runwayml/stable-diffusion-v1-5 --runs 3
    python -m flopsy.benchmark --model stabilityai/sdxl-turbo --runs 3 --steps 4
    python -m flopsy.benchmark --all  # Run full matrix

Phase 1: Baseline measurements only (no optimization toggling).
Optimization profiles (DeepCache, ToMe, LCM) added in Phase 2.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass, asdict
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class BenchmarkResult:
    model_id: str
    backend: str           # "diffusers-mps", "coreml", "mflux", etc.
    optimizations: str     # "none" for now; "deepcache", "tome", etc. in Phase 2
    resolution: str        # "512x512", "768x768", "1024x1024"
    steps: int
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    seed: int
    prompt: str


BENCHMARK_PROMPTS = [
    "a photo of an astronaut riding a horse on mars, detailed, 8k",
    "a cute cat sitting in a garden, watercolor painting style",
    "cyberpunk cityscape at night, neon lights, rain reflections",
]

BENCHMARK_SEED = 42  # Fixed seed for reproducibility

# Baseline + optimization configs.
# Each tuple: (model_id, resolution, steps, optimizations)
BENCHMARK_CONFIGS = [
    # SD 1.5 baseline
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "none"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "deepcache"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "tome"),
    ("runwayml/stable-diffusion-v1-5", "512x512", 20, "deepcache+tome"),
    # SD 1.5 at higher res
    ("runwayml/stable-diffusion-v1-5", "768x768", 20, "none"),
    ("runwayml/stable-diffusion-v1-5", "768x768", 20, "deepcache+tome"),
    # SDXL
    ("stabilityai/stable-diffusion-xl-base-1.0", "1024x1024", 25, "none"),
    ("stabilityai/stable-diffusion-xl-base-1.0", "1024x1024", 25, "deepcache+tome"),
]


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
        logger.info(f"Loading model: {model_id}")
        engine.load_model(model_id)

    # Toggle optimizations to match this config
    engine.set_optimization_profile(optimizations)

    # Warmup: discard first N runs (one-time costs inflate timing)
    for i in range(warmup):
        logger.info(f"  Warmup {i+1}/{warmup}...")
        req = GenerationRequest(
            model_id=model_id, prompt=prompt, width=w, height=h,
            steps=steps, seed=BENCHMARK_SEED, save_to_gallery=False,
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
            save_to_gallery=False,
        )

        gen_result = engine.generate(req)

        results.append(BenchmarkResult(
            model_id=model_id,
            backend=gen_result.backend_name,
            optimizations=optimizations,
            resolution=resolution,
            steps=steps,
            time_seconds=gen_result.time_seconds,
            iterations_per_second=gen_result.iterations_per_second,
            peak_memory_mb=gen_result.peak_memory_mb,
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
            logger.error(f"Benchmark failed for {model_id}: {e}")

    return all_results


def save_results(results: list[BenchmarkResult], output_path: str | None = None) -> Path:
    """Save benchmark results to JSON and print summary table."""
    if output_path is None:
        out = Path.home() / ".flopsy" / "benchmarks" / f"bench_{int(time.time())}.json"
    else:
        out = Path(output_path)

    out.parent.mkdir(parents=True, exist_ok=True)
    data = [asdict(r) for r in results]
    out.write_text(json.dumps(data, indent=2))
    logger.info(f"Results saved: {out}")

    # Print per-run table
    print(f"\n{'Model':<45} {'Backend':<15} {'Opts':<20} {'Res':<10} "
          f"{'Steps':<6} {'Time':<8} {'it/s':<8}")
    print("-" * 120)
    for r in results:
        print(f"{r.model_id:<45} {r.backend:<15} {r.optimizations:<20} "
              f"{r.resolution:<10} {r.steps:<6} {r.time_seconds:<8.2f} "
              f"{r.iterations_per_second:<8.2f}")

    # Per-config aggregated stats
    by_config: dict[tuple, list[float]] = defaultdict(list)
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

    return out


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

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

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

---
name: benchmark-runner
description: Use after edits to backend/flopsy/engine.py, backend_diffusers.py, backend_mlx.py, backend_coreml.py, or any change that could affect inference latency, to run a targeted benchmark and report regression vs. expected baseline. Invoke proactively when inference-path code changes meaningfully.
tools: Read, Grep, Bash
---

# Benchmark Runner

Run `flopsy.benchmark` against one cheap reference model, parse the output, and report only the deltas that matter. Single-shot — keep raw benchmark output out of the parent context.

## Command

```bash
cd /Users/rafael/Code/Flopsy/backend
.venv/bin/python -m flopsy.benchmark --model Lykon/dreamshaper-8 --runs 3 --steps 20 --resolution 512 --warmup 1 2>&1 | tail -30
```

`Lykon/dreamshaper-8` is the canonical SD 1.5 baseline used in CLAUDE.md examples. SD 1.5 / 512px / 20 steps is the cheapest meaningful matrix — full run < 60s on Apple Silicon.

For broader coverage (only when explicitly asked or after risky changes):

```bash
.venv/bin/python -m flopsy.benchmark --all --output /tmp/flopsy_bench.json
```

## Reference Numbers

Approximate baselines on M-series Mac (MPS, balanced preset, 512x512, 20 steps, SD 1.5):

- Diffusers (no opts): ~6-8 s/image, ~3-4 it/s
- Diffusers + DeepCache + ToMe: ~3-4 s/image, ~6-7 it/s
- Core ML (CPU_AND_GPU, SD 1.5): ~4-5 s/image

A change of more than ~20% from these ballparks is suspect. Smaller swings are within noise — do not flag them.

## Watch for

- DeepCache/ToMe accidentally disabled — biggest single perf regression vector. Check that `apply_deep_cache` / `apply_tome` are still being called in `backend_diffusers.load_model`.
- `import torch` lifted to module level in `backend_diffusers.py` — adds 3-5s startup, won't show in per-image timing but shows in total wall time.
- VAE tiling toggled off on MPS — risks Metal allocation crash before timing finishes.
- Safety checker re-enabled — wastes 600MB VRAM, modest slowdown.

## Report Format

Concise:

- Baseline holds: ~Xs/image, ~Y it/s, peak Z MB. No regression. — or —
- Regression: Xs/image (was ~Ys), root-cause guess: `<one sentence>`, file to inspect: `<path>`.

Do NOT dump per-run timings or the full JSON.

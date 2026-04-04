# Flopsy

Desktop app for local AI image generation. Tauri 2.0 (Rust) shell + React/TypeScript frontend + Python FastAPI backend.

## Commands

### Frontend
```bash
npm install              # Install frontend deps
npm run dev              # Vite dev server on :1420
npm run build            # TypeScript check + Vite build
npm run tauri dev        # Full Tauri dev (launches backend sidecar + frontend)
```

### Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"  # Install with dev deps (pytest, ruff)
flopsy-backend           # Start FastAPI server on :18423
```

### Testing & Linting
```bash
cd backend && ruff check .       # Python lint
cd backend && pytest             # Python tests
```

## Architecture

Three-process stack communicating over HTTP:
- **src-tauri/** — Rust/Tauri 2.0 shell. Window management, Python sidecar lifecycle. Entry: `src/lib.rs`
- **src/** — React 19 + TypeScript frontend. Path alias `@/` → `src/`. Vite build.
- **backend/flopsy/** — Python FastAPI server. Hardware detection, model registry, dual-backend inference engine (MLX + Diffusers).

Backend API base: `http://localhost:18423`
WebSocket generation: `ws://localhost:18423/ws/generate`

## Key Files

- `src/lib/api.ts` — Frontend API client (all backend communication)
- `src/hooks/useBackend.ts` — React hook wrapping API calls
- `src/components/ModelBrowser.tsx` — Model discovery, download variants, progress tracking
- `src/components/Gallery.tsx` — Past generations grid with metadata
- `backend/flopsy/hardware.py` — GPU/VRAM detection logic
- `backend/flopsy/engine.py` — Dispatch orchestrator: picks backend, resolution clamping, gallery saving
- `backend/flopsy/backend_mlx.py` — MLX/mflux backend for FLUX models on Apple Silicon
- `backend/flopsy/backend_diffusers.py` — Diffusers backend with MPS/CUDA optimizations
- `backend/flopsy/server.py` — FastAPI routes + WebSocket handler, entry point (`flopsy-backend` CLI)
- `backend/flopsy/sources.py` — Model sources (HF/Civitai), download manager, featured models registry
- `src/hooks/useGenerate.ts` — WebSocket generation hook (progress, preview, cancel)
- `src/components/GenerateView.tsx` — Generation UI with progress and metrics
- `src/components/SettingsPanel.tsx` — Generation settings with arch-aware resolution presets
- `src-tauri/tauri.conf.json` — Tauri config, sidecar setup

## Backend Management

```bash
# Kill and restart backend (most common operation during dev)
lsof -ti:18423 | xargs kill -9; sleep 1; backend/.venv/bin/flopsy-backend
```

## API Contract

TypeScript interfaces in `api.ts` must match Pydantic models in `server.py` exactly.
Common mismatch: adding a field to the Python response but forgetting the TS interface.
The `api-contract-checker` agent can verify this.

## Code Style

- TypeScript strict mode: `noUnusedLocals`, `noUnusedParameters`, `noFallthroughCasesInSwitch`
- Python: ruff for linting
- Frontend uses `@/` import alias for `src/`

## Gotchas

### General
- Backend must be running for most UI features to work — start it first or use `npm run tauri dev` which manages the sidecar
- PyTorch install varies by GPU: CUDA index URL for NVIDIA, standard pip for Apple Silicon MPS
- Python venv lives at `backend/.venv` — always activate before running backend commands
- Tauri sidecar config in `tauri.conf.json` under `plugins.shell.sidecar`

### Inference
- `generate()` and `load_model()` run in `run_in_executor` — never call blocking PyTorch code directly in async routes
- All inference is guarded by `inference_lock` (asyncio.Lock) — one generation at a time
- Safety checker is disabled (`safety_checker=None`) — many fine-tunes don't include it and it wastes 600MB VRAM
- FLUX models need different generation args (no negative_prompt, guidance_scale=0 for schnell)

### Dual Backend (MLX vs Diffusers)
- engine.py dispatches: FLUX models → MLX (via mflux), everything else → Diffusers
- MLX models use HF Hub cache (`~/.cache/huggingface/`), NOT flopsy's `~/.flopsy/models/`
- `import torch` is lazy in backend_diffusers.py — don't move to module level (adds 3-5s startup)
- Resolution limits enforced per pipeline type in engine.py `RESOLUTION_LIMITS` — SD max 768, SDXL/FLUX max 1536

### MPS (Apple Silicon) Memory
- Do NOT use SDPA (`AttnProcessor2_0`) on MPS — replaces attention slicing, causes 16GB Metal buffer crash at 1024x1024
- Attention upcasting to fp32 required to avoid black images (NaN in fp16 softmax on MPS)
- VAE tiling always enabled on MPS — prevents Metal allocation crash during VAE decode
- `PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.0` must NOT be set — causes 16GB Metal pre-allocation crash on <32GB Macs
- Memory decisions use live `psutil.virtual_memory().available`, not boot-time profile

### Downloads & Models
- Downloaded models live at `~/.flopsy/models/`, gallery at `~/.flopsy/gallery/`, preview cache at `~/.flopsy/cache/previews/`
- `is_downloaded()` checks for actual model files (model_index.json, *.safetensors), not just directory existence
- When downloading HF models, must pass `variant="fp16"` to `from_pretrained` if fp16 weight files were downloaded
- File download filter must not exclude `.txt` files (tokenizer needs `merges.txt`)
- Featured models with non-standard repo layouts need `precomputed_variants` in sources.py

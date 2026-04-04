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
- **backend/flopsy/** — Python FastAPI server. Hardware detection, model registry, diffusers inference engine.

Backend API base: `http://localhost:18423`

## Key Files

- `src/lib/api.ts` — Frontend API client (all backend communication)
- `src/hooks/useBackend.ts` — React hook wrapping API calls
- `backend/flopsy/hardware.py` — GPU/VRAM detection logic
- `backend/flopsy/models.py` — Model registry + hardware compatibility checks
- `backend/flopsy/engine.py` — Diffusers inference with auto memory optimization
- `backend/flopsy/server.py` — FastAPI routes, entry point (`flopsy-backend` CLI)
- `backend/flopsy/sources.py` — Model source configuration
- `src-tauri/tauri.conf.json` — Tauri config, sidecar setup

## Code Style

- TypeScript strict mode: `noUnusedLocals`, `noUnusedParameters`, `noFallthroughCasesInSwitch`
- Python: ruff for linting
- Frontend uses `@/` import alias for `src/`

## Gotchas

- Backend must be running for most UI features to work — start it first or use `npm run tauri dev` which manages the sidecar
- PyTorch install varies by GPU: CUDA index URL for NVIDIA, standard pip for Apple Silicon MPS
- Python venv lives at `backend/.venv` — always activate before running backend commands
- Tauri sidecar config in `tauri.conf.json` under `plugins.shell.sidecar`

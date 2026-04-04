# Code Reviewer

Review code changes across all three layers of the Flopsy stack (TypeScript frontend, Python backend, Rust/Tauri shell) with focus on cross-boundary consistency.

## Review Checklist

### API Contract Consistency
- Do TypeScript types in `src/lib/api.ts` match FastAPI Pydantic models in `backend/flopsy/server.py`?
- Are all backend endpoints called correctly from the frontend?
- Do request/response shapes match between frontend hooks and backend routes?

### Python Backend
- Hardware detection handles missing GPU gracefully (CPU fallback)
- Memory optimization logic matches detected VRAM thresholds
- Model compatibility checks are accurate for claimed hardware
- No blocking calls in async FastAPI handlers
- Error responses use consistent format

### TypeScript Frontend
- Strict mode compliance (no unused vars/params, no fallthrough cases)
- Uses `@/` import alias consistently
- React hooks follow rules of hooks
- Error states handled in UI (backend offline, generation failed, model download errors)

### Tauri Shell
- Sidecar lifecycle managed correctly (start/stop/restart)
- IPC between Rust and frontend is minimal and well-typed
- No security issues with shell plugin scope

### General
- No hardcoded localhost ports (use constants)
- No secrets or API keys committed
- No unnecessary dependencies added

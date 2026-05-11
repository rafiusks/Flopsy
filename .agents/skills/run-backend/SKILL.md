---
name: "run-backend"
description: "Start or restart the Flopsy Python backend with correct venv activation and GPU-specific setup"
---

# Run Backend

Start or restart the Flopsy Python inference backend.

## Steps

### 1. Check venv exists

```bash
cd /Users/rafael/Code/Flopsy/backend
PYTHON_BIN="/opt/homebrew/opt/python@3.12/libexec/bin/python3"
if [ ! -d .venv ]; then
  "$PYTHON_BIN" -m venv .venv
  source .venv/bin/activate
  pip install -e ".[dev,perf]"
else
  source .venv/bin/activate
fi
```

### 2. Check for port conflict

```bash
lsof -i :18423 2>/dev/null
```

If something is already on port 18423, kill it or inform the user.

### 3. Start the backend

```bash
cd /Users/rafael/Code/Flopsy/backend
source .venv/bin/activate
flopsy-backend
```

The server runs on `http://localhost:18423`.

## Common Issues

- **ModuleNotFoundError for torch**: PyTorch not installed. Run:
  - Apple Silicon: `pip install torch torchvision`
  - NVIDIA: `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121`
- **Port already in use**: Another instance is running. Kill it with `kill $(lsof -t -i :18423)`
- **Import errors after pull**: Re-install with `pip install -e ".[dev,perf]"`

## Codex Notes

The source skill disabled model invocation in Claude. Codex has no skill-level model-invocation switch, so use this only for the backend startup workflow and related checks.

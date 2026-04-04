---
name: run-backend
description: Start or restart the Flopsy Python backend with correct venv activation and GPU-specific setup
disable-model-invocation: true
---

# Run Backend

Start or restart the Flopsy Python inference backend.

## Steps

### 1. Check venv exists

```bash
cd /Users/rafael/Code/Flopsy/backend
if [ ! -d .venv ]; then
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -e ".[dev]"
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
- **Import errors after pull**: Re-install with `pip install -e ".[dev]"`

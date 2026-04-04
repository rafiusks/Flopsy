---
name: gen-test
description: Generate pytest tests for Flopsy backend modules (FastAPI routes, hardware detection, model registry, engine)
disable-model-invocation: true
---

# Generate Tests

Generate pytest tests for Flopsy backend modules.

## Before writing tests

1. Read the target module in `backend/flopsy/`
2. Identify public functions and FastAPI endpoints
3. Check existing tests in `backend/tests/` to avoid duplication

## Test structure

Place tests in `backend/tests/`. Mirror the module structure:

```
backend/tests/
├── conftest.py          # Shared fixtures (FastAPI test client, mock hardware)
├── test_server.py       # FastAPI route tests
├── test_hardware.py     # Hardware detection tests
├── test_models.py       # Model registry tests
├── test_engine.py       # Inference engine tests
└── test_sources.py      # Model source tests
```

## Conventions

- Use `pytest` with `httpx.AsyncClient` for FastAPI route tests
- Mock GPU/hardware detection — tests must pass on CI without a GPU
- Mock HuggingFace Hub calls — no network in tests
- Use `pytest.mark.parametrize` for multiple input variations
- Test both success paths and error cases (missing models, OOM simulation, unsupported hardware)

## conftest.py template

```python
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch

from flopsy.server import app

@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

@pytest.fixture
def mock_hardware():
    """Mock hardware detection to return consistent test values."""
    with patch("flopsy.hardware.detect_gpu") as mock:
        mock.return_value = {
            "name": "Test GPU",
            "vram_gb": 8.0,
            "backend": "cuda",
        }
        yield mock
```

## Running tests

```bash
cd backend
source .venv/bin/activate
pytest -v
pytest -v -k "test_server"  # Run specific module
```

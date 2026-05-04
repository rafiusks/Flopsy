#!/usr/bin/env python3
"""Export the FastAPI OpenAPI schema without starting backend services."""

from __future__ import annotations

import json
from pathlib import Path

from flopsy.server import create_app


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "lib" / "generated" / "openapi.json"


def main() -> None:
    app = create_app(enable_lifespan=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

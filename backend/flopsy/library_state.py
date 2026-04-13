"""Tracks per-model last-used timestamps in a small JSON file.

Backed by ~/.flopsy/library_state.json (path is injectable for tests). Tolerant
of missing or corrupt files — both are treated as empty state, with a warning
log on corruption. Writes go through library.atomic_write_json so the file is
never half-written across crashes.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from flopsy.library import atomic_write_json

logger = logging.getLogger("flopsy.library_state")

DEFAULT_PATH = Path.home() / ".flopsy" / "library_state.json"


def read_last_used(path: Path | None = None) -> dict[str, float]:
    """Return the {model_id: unix_ts} map. Empty dict on any failure."""
    # Resolve at call time so monkeypatching DEFAULT_PATH actually works.
    if path is None:
        path = DEFAULT_PATH
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(
            "Could not read library_state at %s (%s); treating as empty", path, e
        )
        return {}
    if not isinstance(raw, dict):
        logger.warning("library_state at %s is not a dict; treating as empty", path)
        return {}
    # Filter to numeric values only — defensive against schema drift
    return {k: float(v) for k, v in raw.items() if isinstance(v, (int, float))}


def touch(model_id: str, path: Path | None = None) -> None:
    """Record that `model_id` was used at the current wall-clock time."""
    # Resolve at call time so monkeypatching DEFAULT_PATH actually works.
    if path is None:
        path = DEFAULT_PATH
    data = read_last_used(path)
    data[model_id] = time.time()
    atomic_write_json(path, data)

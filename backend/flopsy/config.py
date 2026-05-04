"""Runtime configuration for the Flopsy backend."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    """Filesystem paths and runtime knobs for one backend process."""

    base_dir: Path = Path.home() / ".flopsy"
    host: str = "127.0.0.1"
    port: int = 18423

    @property
    def models_dir(self) -> Path:
        return self.base_dir / "models"

    @property
    def gallery_dir(self) -> Path:
        return self.base_dir / "gallery"

    @property
    def library_path(self) -> Path:
        return self.base_dir / "library.json"

    @property
    def queue_db_path(self) -> Path:
        return self.base_dir / "queue.db"

    @property
    def gguf_dir(self) -> Path:
        return self.models_dir / "gguf"

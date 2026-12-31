"""Application settings. Everything is local; no value refers to a remote service."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    #: Root of the data folders. Override with ``CARDIOSIGNAL_HOME``.
    home: Path = REPOSITORY
    documentation: Path = REPOSITORY / "documentation"
    #: Built interface (``npm run build``). Served by the backend if it exists.
    interface: Path = REPOSITORY / "frontend" / "dist"
    max_upload_bytes: int = 200 * 1024 * 1024
    #: Origins from which a browser may change data. Other sites must not be able to.
    origins: tuple[str, ...] = field(
        default=("http://localhost:5183", "http://127.0.0.1:5183",
                 "http://localhost:8765", "http://127.0.0.1:8765")
    )

    @property
    def raw(self) -> Path:
        return self.home / "datasets" / "raw"

    @property
    def processed(self) -> Path:
        return self.home / "datasets" / "processed"

    @property
    def metadata(self) -> Path:
        return self.home / "datasets" / "metadata"

    @property
    def results(self) -> Path:
        return self.home / "experiments" / "results"

    @property
    def logs(self) -> Path:
        return self.home / "experiments" / "logs"

    @property
    def database(self) -> Path:
        return self.home / "experiments" / "cardiosignal.sqlite3"

    def create_directories(self) -> None:
        for path in (self.raw, self.processed, self.metadata, self.results, self.logs):
            path.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    home = os.environ.get("CARDIOSIGNAL_HOME")
    return Settings(home=Path(home).expanduser().resolve()) if home else Settings()

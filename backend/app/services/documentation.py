"""Read-only access to the Markdown files in ``documentation/``."""

from __future__ import annotations

from pathlib import Path

from ..errors import NotFoundError

#: Reading order. Files that are not listed follow alphabetically.
_ORDER = ("getting_started", "example_workflows", "scientific_assumptions", "architecture",
          "signal_representation", "mathematical_foundations",
          "noise_models", "algorithms", "adaptive_algorithms", "signal_quality",
          "quality_aware_strategy", "evaluation_metrics", "evaluation_protocol",
          "example_experiment", "datasets", "reproducibility", "research_readiness",
          "research_roadmap")


def _title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem.replace("_", " ").capitalize()


def list_documents(folder: Path) -> list[dict[str, str]]:
    def position(path: Path) -> tuple[int, str]:
        return (_ORDER.index(path.stem) if path.stem in _ORDER else len(_ORDER), path.stem)

    return [{"slug": path.stem, "title": _title(path)}
            for path in sorted(folder.glob("*.md"), key=position)]


def read_document(folder: Path, slug: str) -> dict[str, str]:
    # Look the name up in the listing instead of building a path from user input.
    for path in folder.glob("*.md"):
        if path.stem == slug:
            return {"slug": slug, "title": _title(path),
                    "content": path.read_text(encoding="utf-8")}
    raise NotFoundError(f"There is no document '{slug}'.")
